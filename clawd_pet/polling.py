"""Persistent deadlines: opening a panel or restarting never cancels backoff."""
import time

from .domain import timestamp
from .storage import read_json, write_json


class PollSchedule:
    def __init__(self, root, cached):
        self.path = root / "polling.json"
        raw = read_json(self.path, {})
        self.state = {}
        for provider in ("claude", "codex", "antigravity"):
            saved = raw.get(provider, {}) if isinstance(raw, dict) else {}
            if not isinstance(saved, dict):
                saved = {}
            previous = cached.get(provider)
            measured = previous.fetched_at if previous else 0
            failures = saved.get("failures", 0)
            self.state[provider] = {
                "next_at": timestamp(saved.get("next_at")) or (measured + self.interval(provider) if measured else 0),
                "not_before": timestamp(saved.get("not_before")) or (measured + self.minimum(provider) if measured else 0),
                "failures": min(10, max(0, failures)) if type(failures) is int else 0,
                "status": saved.get("status", "ok"),
            }

    @staticmethod
    def interval(provider):
        return 600 if provider == "claude" else 300

    @staticmethod
    def minimum(provider):
        return 300 if provider == "claude" else 60

    def ready(self, provider, force=False, now=None):
        now = time.time() if now is None else now
        state = self.state[provider]
        deadline = state["not_before"] if force else state["next_at"]
        return now >= deadline

    def reserve(self, provider, now=None):
        now = time.time() if now is None else now
        state = self.state[provider]
        # Persist before the request so a crash/restart cannot immediately retry.
        state["next_at"] = state["not_before"] = now + self.minimum(provider)
        self.save()

    def record(self, snapshot, now=None):
        now = time.time() if now is None else now
        provider = snapshot.provider
        state = self.state[provider]
        status = snapshot.status
        previous = state["failures"] if status == state["status"] else 0
        failures = 0 if status == "ok" else min(10, previous + 1)
        if status == "ok":
            minimum = self.minimum(provider)
            delay = self.interval(provider)
            for quota in snapshot.quotas:
                if not quota.disabled and quota.resets_at and quota.resets_at > now:
                    delay = min(delay, max(minimum, quota.resets_at - now + 2))
        elif status == "rate_limited":
            fallback = min(3600, 900 * 2 ** (failures - 1))
            delay = minimum = max(5, snapshot.retry_at - now) if snapshot.retry_at else fallback
        elif status in {"auth", "renewing", "unavailable"}:
            delay = 300 if status == "auth" else 120
            minimum = 30
        else:
            delay = min(300, 10 * 2 ** (failures - 1))
            minimum = 10
        if status != "ok":
            delay = max(delay, snapshot.retry_at - now)
            minimum = max(minimum, snapshot.retry_at - now)
            snapshot.retry_at = now + delay
        state.update(next_at=now + delay, not_before=now + minimum, failures=failures, status=status)
        self.save()
        return delay

    def signed_in(self, provider, delay=0):
        if self.state[provider]["status"] in {"auth", "renewing"}:
            due = time.time() + delay
            self.state[provider].update(next_at=due, not_before=due)
            self.save()

    def save(self):
        try:
            write_json(self.path, self.state)
        except OSError:
            pass  # Keep enforcing the in-memory schedule on disk errors.
