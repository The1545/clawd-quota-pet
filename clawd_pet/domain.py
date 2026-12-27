"""Normalize measured quota values without inventing missing limits."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import math
import time


def percent(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return number if math.isfinite(number) and 0 <= number <= 100 else None


def timestamp(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (float, int)):
            return float(value) if math.isfinite(value) and value > 0 else None
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def countdown(reset_at, now=None):
    if reset_at is None:
        return "Sıfırlanma zamanı paylaşılmıyor"
    seconds = reset_at - (time.time() if now is None else now)
    if seconds <= 0:
        return "Yenilenme doğrulanıyor…"
    minutes = math.ceil(seconds / 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} gün {hours} sa sonra"
    if hours:
        return f"{hours} sa {minutes} dk sonra"
    return f"{minutes} dk sonra"


@dataclass
class Quota:
    key: str
    label: str
    used: float | None
    resets_at: float | None = None
    disabled: bool = False

    @property
    def remaining(self):
        return None if self.used is None or self.disabled else max(0.0, 100.0 - self.used)

    def expired(self, now=None):
        return self.resets_at is not None and self.resets_at <= (time.time() if now is None else now)


@dataclass
class Snapshot:
    provider: str
    status: str = "loading"
    plan: str = ""
    quotas: list[Quota] = field(default_factory=list)
    fetched_at: float = 0
    message: str = "Bağlantı kontrol ediliyor…"
    source: str = ""
    retry_at: float = 0

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        quotas = [Quota(str(q["key"]), str(q["label"]), percent(q.get("used")),
                        timestamp(q.get("resets_at")), q.get("disabled") is True)
                  for q in data.get("quotas", []) if isinstance(q, dict)]
        return cls(str(data["provider"]), plan=str(data.get("plan", "")), quotas=quotas,
                   fetched_at=timestamp(data.get("fetched_at")) or 0,
                   source=str(data.get("source", "")))

    def stale(self, now=None):
        return self.status != "ok" or (time.time() if now is None else now) - self.fetched_at > 600


def window_label(minutes, fallback):
    if minutes == 10080:
        return "Haftalık"
    if minutes == 300:
        return "5 saatlik"
    if isinstance(minutes, (int, float)) and minutes > 0:
        return f"{minutes / 60:g} saatlik" if minutes % 60 == 0 else f"{minutes:g} dakikalık"
    return fallback


def parse_codex(payload, plan=""):
    quotas = []
    groups = payload.get("rateLimitsByLimitId")
    if not isinstance(groups, dict) or not groups:
        groups = {"codex": payload.get("rateLimits") or {}}
    for key, group in groups.items():
        if not isinstance(group, dict):
            continue
        plan = group.get("planType") or plan
        for kind, fallback in [("primary", "Oturum"), ("secondary", "Haftalık")]:
            window = group.get(kind)
            if not isinstance(window, dict):
                continue
            label = window_label(window.get("windowDurationMins"), fallback)
            if len(groups) > 1:
                label = f"{group.get('limitName') or key} · {label}"
            quotas.append(Quota(f"{key}:{kind}", label, percent(window.get("usedPercent")), timestamp(window.get("resetsAt"))))
    if not any(q.used is not None for q in quotas):
        quotas.clear()
    return Snapshot("codex", "ok" if quotas else "unavailable", str(plan or ""), quotas, time.time(),
                    "" if quotas else "Hesap şu an kota bilgisi paylaşmıyor.", "Codex app-server")


CLAUDE_LABELS = {"five_hour": "5 saatlik", "seven_day": "Haftalık", "seven_day_opus": "Opus · haftalık",
                 "seven_day_sonnet": "Sonnet · haftalık", "seven_day_oauth_apps": "Uygulamalar · haftalık"}


def parse_claude(payload, plan=""):
    quotas = []
    for key, window in payload.items():
        if not isinstance(window, dict) or key == "extra_usage":
            continue
        if "utilization" not in window:
            continue
        quotas.append(Quota(key, CLAUDE_LABELS.get(key, key.replace("_", " ").capitalize()),
                            percent(window.get("utilization")), timestamp(window.get("resets_at"))))
    if not any(q.used is not None for q in quotas):
        quotas.clear()
    return Snapshot("claude", "ok" if quotas else "unavailable", str(plan or ""), quotas, time.time(),
                    "" if quotas else "Hesap şu an kota bilgisi paylaşmıyor.", "Claude OAuth usage")


def parse_antigravity(payload, plan=""):
    """Accept measured buckets only. Model availability is not quota."""
    quotas = []
    payload = payload.get("response", payload)
    groups = payload.get("groups")
    if isinstance(groups, list):
        for group in groups:
            if not isinstance(group, dict):
                continue
            title = (group.get("displayName") or group.get("name") or "Model grubu").replace(" Models", "").replace(" models", "")
            for bucket in group.get("buckets") or []:
                if not isinstance(bucket, dict):
                    continue
                fraction = bucket.get("remainingFraction", bucket.get("remaining_fraction"))
                remaining = percent(fraction * 100) if isinstance(fraction, (int, float)) and not isinstance(fraction, bool) else None
                if remaining is None and not bucket.get("disabled"):
                    continue
                period = {"weekly": "haftalık", "5h": "5 saat"}.get(bucket.get("window"), bucket.get("displayName", "Kota"))
                quotas.append(Quota(str(bucket.get("bucketId") or bucket.get("id") or title + period), f"{title} · {period}",
                                    None if remaining is None else 100 - remaining,
                                    timestamp(bucket.get("resetTime", bucket.get("reset_time"))), bool(bucket.get("disabled", False))))
    buckets = payload.get("buckets") or []
    if isinstance(buckets, dict):
        buckets = [{"modelId": key, **value} for key, value in buckets.items() if isinstance(value, dict)]
    for index, bucket in enumerate(buckets):
        if not isinstance(bucket, dict):
            continue
        fraction = bucket.get("remainingFraction", bucket.get("remaining_fraction"))
        remaining = percent(float(fraction) * 100) if isinstance(fraction, (float, int)) and not isinstance(fraction, bool) else None
        label = bucket.get("modelId") or bucket.get("displayName") or bucket.get("quotaId") or f"Kota {index + 1}"
        resets = timestamp(bucket.get("resetTime", bucket.get("reset_time")))
        if remaining is not None:
            quotas.append(Quota(str(label), str(label), 100 - remaining, resets))
    return Snapshot("antigravity", "ok" if quotas else "unavailable", str(plan or ""), quotas, time.time(),
                    "" if quotas else "Oturum bulundu; hizmet kota yüzdesini paylaşmadı.", "Antigravity quota")
