"""Read-only subscription adapters. Credentials stay with their native clients."""

import json
from email.utils import parsedate_to_datetime
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

from . import __version__
from .domain import Snapshot, parse_antigravity, parse_claude, parse_codex, timestamp

CLI_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class ProviderError(Exception):
    def __init__(self, status, message, retry_at=0):
        self.status, self.message = status, message
        self.retry_at = retry_at
        super().__init__(message)


def retry_after(value, now=None):
    now = time.time() if now is None else now
    if not value:
        return 0
    try:
        if str(value).strip().isdigit():
            return now + int(value)
        return max(now, parsedate_to_datetime(value).timestamp())
    except (ValueError, TypeError, OverflowError):
        return 0


def executable(name):
    if os.name == "nt":
        # Do not look for executables in the current project directory.
        paths = [p for p in os.get_exec_path() if os.path.isabs(p)]
        paths.append(str(Path.home() / ".local/bin"))
        if os.environ.get("APPDATA"):
            paths.append(str(Path(os.environ["APPDATA"]) / "npm"))
        candidates = [str(Path(folder) / (name + ext)) for folder in paths
                      for ext in (".exe", ".cmd", ".bat")]
    else:
        candidates = [shutil.which(name), str(Path.home() / ".local/bin" / name)]
    if name == "codex" and os.name != "nt":
        candidates.append("/usr/lib/chatgpt/resources/codex")
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    raise ProviderError("unavailable", f"{name} istemcisi bulunamadı.")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward a bearer token to a redirect destination.


def request_json(url, token, body=None, headers=None):
    merged = {"Authorization": f"Bearer {token}", "Accept": "application/json", **(headers or {})}
    data = None
    if body is not None:
        merged["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=merged)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=18) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 401:
            raise ProviderError("auth", "Oturumun yenilenmesi gerekiyor.") from None
        if exc.code == 403:
            raise ProviderError("unavailable", "Hizmet bu oturum için kota erişimine izin vermedi.") from None
        if exc.code == 503:
            raise ProviderError("offline", "Hizmet geçici olarak kullanılamıyor.",
                                retry_after(exc.headers.get("Retry-After"))) from None
        if exc.code == 429:
            raise ProviderError("rate_limited", "Hizmetin istek sınırı nedeniyle güncelleme bekliyor.",
                                retry_after(exc.headers.get("Retry-After"))) from None
        raise ProviderError("error", f"Hizmet yanıt veremedi (HTTP {exc.code}).") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderError("offline", "Bağlantı kurulamadı. Son bilgi korunuyor.") from None
    except (ValueError, TypeError):
        raise ProviderError("unavailable", "Hizmetin yanıt biçimi değişmiş olabilir.") from None


def client_error(error):
    """Classify native errors without surfacing account details or raw output."""
    data = error.get("data") if isinstance(error, dict) else None
    data = data if isinstance(data, dict) else {}
    if isinstance(error, dict):
        code = data.get("httpStatusCode") or data.get("statusCode") or data.get("status") or error.get("code")
        detail = f"{code} {error.get('message', '')}".lower()
    else:
        detail = str(error).lower()
    if re.search(r"\b429\b|too many requests|rate.limit.exceeded", detail):
        return ProviderError("rate_limited", "Hizmet istekleri sınırladı.",
                             retry_after(data.get("retryAfter") or data.get("retry_after")))
    if re.search(r"\b401\b|unauthenticated|unauthorized|not (?:logged|signed) in|login required|sign in again|invalid_grant|token.expired", detail):
        return ProviderError("auth", "Hesap oturumu yenilenemedi.")
    if re.search(r"timed? ?out|network|connection|dns|offline", detail):
        return ProviderError("offline", "Bağlantı kurulamadı.")
    return ProviderError("error", "Hizmet şu an yanıt vermiyor.")


class CodexClient:
    def __init__(self):
        self.process = subprocess.Popen([executable("codex"), "app-server"], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                                        creationflags=CLI_FLAGS, bufsize=1)
        self.messages = queue.Queue()
        self.seq = 0
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        try:
            self.request("initialize", {"clientInfo": {"name": "clawd_quota_pet", "version": __version__}})
            self.send({"method": "initialized"})
        except Exception:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.process.stdout:
                try:
                    self.messages.put(json.loads(line))
                except ValueError:
                    continue
        finally:
            self.messages.put(None)

    def send(self, data):
        try:
            self.process.stdin.write(json.dumps(data) + "\n")
            self.process.stdin.flush()
        except (OSError, BrokenPipeError):
            raise ProviderError("error", "Codex bağlantısı kapandı.") from None

    def next_message(self, timeout=20):
        try:
            message = self.messages.get(timeout=timeout)
        except queue.Empty:
            raise ProviderError("offline", "Codex yanıtı zaman aşımına uğradı.") from None
        if message is None:
            raise ProviderError("error", "Codex istemcisi başlatılamadı.")
        return message

    def request(self, method, params=None):
        self.seq += 1
        message = {"id": self.seq, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            response = self.next_message(max(.1, deadline - time.monotonic()))
            if response.get("id") != self.seq:
                continue
            if "error" in response:
                # Keep arbitrary server output and potential credential material out of UI/logs.
                raise client_error(response["error"])
            return response.get("result", {})
        raise ProviderError("offline", "Codex yanıtı zaman aşımına uğradı.")

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        for stream in (self.process.stdin, self.process.stdout):
            if stream:
                stream.close()


def fetch_codex():
    client = CodexClient()
    try:
        for renew in (False, True):
            try:
                info = client.request("account/read", {"refreshToken": renew})
                if "account" not in info:
                    raise ProviderError("error", "Codex hesap bilgisi alınamadı.")
                if info["account"] is None:
                    break
                result = client.request("account/rateLimits/read")
                return parse_codex(result, info["account"].get("planType", ""))
            except ProviderError as exc:
                if exc.status != "auth":
                    raise
        raise ProviderError("auth", "Codex hesabına giriş gerekiyor.")
    finally:
        client.close()


def claude_path():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / ".credentials.json"


def session_stamp(provider):
    # Observe native sign-ins without reading credential contents on every tick.
    paths = {
        "claude": [claude_path()],
        "codex": [Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "auth.json"],
        "antigravity": [Path.home() / ".gemini" / path for path in (
            "antigravity/daemon", "antigravity/antigravity-oauth-token", "antigravity-cli/antigravity-oauth-token")],
    }
    result = []
    for path in paths[provider]:
        try:
            result.append(path.stat().st_mtime_ns)
        except OSError:
            result.append(None)
    return tuple(result)


def claude_session():
    try:
        data = json.loads(claude_path().read_text(encoding="utf-8-sig")).get("claudeAiOauth") or {}
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError, AttributeError):
        raise ProviderError("error", "Claude oturumu şu an okunamıyor.") from None
    if not data.get("accessToken"):
        raise ProviderError("auth", "Claude hesabına giriş gerekiyor.")
    return data


def fetch_claude():
    data = claude_session()
    for attempt in range(2):
        token = data["accessToken"]
        expires = data.get("expiresAt")
        if not isinstance(expires, (float, int)) or expires > time.time() * 1000:
            try:
                payload = request_json("https://api.anthropic.com/api/oauth/usage", token,
                                       headers={"anthropic-beta": "oauth-2025-04-20", "User-Agent": f"clawd-quota-pet/{__version__}"})
                return parse_claude(payload, data.get("subscriptionType", ""))
            except ProviderError as exc:
                if exc.status != "auth":
                    raise
        if attempt or not data.get("refreshToken"):
            break
        # Only Claude Code owns token rotation. Never write to its credential file.
        try:
            status = subprocess.run([executable("claude"), "auth", "status", "--json"],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=15, creationflags=CLI_FLAGS)
            if json.loads(status.stdout).get("loggedIn") is False:
                break
        except (ProviderError, OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            pass
        data = claude_session()
        if data["accessToken"] == token:
            raise ProviderError("renewing", "Claude Code oturumunun yenilenmesi bekleniyor.")
    raise ProviderError("auth", "Claude hesabına giriş gerekiyor.")


def antigravity_session():
    candidates = []
    for path in [Path.home() / ".gemini/antigravity/antigravity-oauth-token",
                 Path.home() / ".gemini/antigravity-cli/antigravity-oauth-token"]:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            token = data.get("token") or {}
            if isinstance(token, dict) and token.get("access_token"):
                candidates.append((timestamp(token.get("expiry")) or 0, path.stat().st_mtime, token))
        except (OSError, ValueError):
            continue
    if not candidates:
        raise ProviderError("auth", "Antigravity hesabını bağlamak için giriş yap.")
    return max(candidates, key=lambda value: value[:2])[2]


def antigravity_daemons():
    if os.name == "nt":
        # Linux daemon ownership checks rely on /proc. Use the CLI on Windows.
        return
    root = Path.home() / ".gemini/antigravity/daemon"
    try:
        paths = sorted(root.glob("hub_*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    except OSError:
        return
    for path in paths[:20]:
        try:
            if path.is_symlink() or path.stat().st_uid != os.getuid():
                continue
            data = json.loads(path.read_text())
            port, pid = data.get("httpPort"), data.get("pid")
            if type(port) is not int or not 1 <= port <= 65535 or type(pid) is not int or pid <= 1:
                continue
            os.kill(pid, 0)
            if (Path("/proc") / str(pid)).stat().st_uid != os.getuid():
                continue
            if not isinstance(data.get("csrfToken"), str) or not data["csrfToken"]:
                continue
            with socket.create_connection(("127.0.0.1", port), timeout=.4):
                pass
            yield data
        except (OSError, ValueError, TypeError):
            continue


def antigravity_local_request(daemon, method):
    # This is the HTTP endpoint explicitly advertised by the native app, not
    # an HTTPS connection with verification disabled. Never follow redirects.
    url = f"http://127.0.0.1:{daemon['httpPort']}/exa.language_server_pb.LanguageServerService/{method}"
    request = urllib.request.Request(url, data=b"{}", headers={
        "Content-Type": "application/json", "Connect-Protocol-Version": "1",
        "X-Codeium-Csrf-Token": daemon["csrfToken"],
    })
    # Local traffic must not go to a proxy, even when the environment has one.
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(request, timeout=12) as response:
        return json.load(response)


def antigravity_cli():
    # Run the built-in, non-interactive quota command outside any user project.
    with tempfile.TemporaryDirectory(prefix="clawd-usage-") as cwd:
        try:
            result = subprocess.run([executable("agy"), "usage", "--json"], cwd=cwd,
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=25,
                                    creationflags=CLI_FLAGS)
        except subprocess.TimeoutExpired:
            raise ProviderError("offline", "Antigravity yanıtı gecikti.") from None
    if result.returncode:
        raise client_error((result.stderr + result.stdout).decode(errors="replace"))
    try:
        payload = json.loads(result.stdout)
        if payload.get("status") in {"error", "failed"}:
            raise client_error(payload.get("response", ""))
        snap = parse_antigravity(payload["command"]["data"])
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ProviderError("error", "Antigravity ölçümü okunamadı.") from None
    snap.source = "Antigravity CLI"
    return snap


def fetch_antigravity():
    for daemon in antigravity_daemons():
        try:
            payload = antigravity_local_request(daemon, "RetrieveUserQuotaSummary")
            plan = ""
            try:
                status = antigravity_local_request(daemon, "GetUserStatus").get("userStatus", {})
                plan = (status.get("planStatus") or {}).get("planInfo", {}).get("planName", "")
            except (OSError, ValueError):
                pass  # Quotas remain useful even when optional plan metadata fails.
            result = parse_antigravity(payload, plan)
            result.source = "Antigravity native app"
            if result.status == "ok":
                return result
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code == 429:
                raise ProviderError("rate_limited", "Antigravity istekleri sınırladı.",
                                    retry_after(exc.headers.get("Retry-After"))) from None
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    try:
        return antigravity_cli()
    except ProviderError as exc:
        if os.name == "nt" or exc.status != "unavailable":
            raise
    # Compatibility for installations without the native CLI.
    token = antigravity_session()
    expiry = timestamp(token.get("expiry"))
    if expiry and expiry <= time.time():
        raise ProviderError("renewing", "Antigravity oturumunun yenilenmesi bekleniyor.")
    body = {}
    if token.get("project_id"):
        body["project"] = token["project_id"]
    payload = request_json("https://cloudcode-pa.googleapis.com/v1internal:retrieveUserQuota", token["access_token"], body)
    return parse_antigravity(payload)


def start_antigravity():
    """Open the native sign-in surface once, without trusting any project."""
    if os.name == "nt":
        from .windows import start_antigravity as start_windows
        return start_windows()
    if next(antigravity_daemons(), None) is not None:
        return None
    path = Path.home() / ".local/bin/Antigravity/antigravity"
    if path.is_file() and os.access(path, os.X_OK):
        return subprocess.Popen([str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return subprocess.Popen(["gtk-launch", "antigravity"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


FETCHERS = {"claude": fetch_claude, "codex": fetch_codex, "antigravity": fetch_antigravity}


def fetch(provider):
    try:
        return FETCHERS[provider]()
    except ProviderError as exc:
        return Snapshot(provider, status=exc.status, message=exc.message, retry_at=exc.retry_at)
    except Exception:
        return Snapshot(provider, status="error", message="Bağlantı okunamadı. Otomatik denenecek.")
