"""Outbound notifications: sending an alert to a chat room or a mailbox when nobody is looking at the console.

Modelled on ARTEX's `notify` package. This module knows nothing of the database or of the console: a channel's settings come in as a
dict (the JSON column of `notification_channels`) and what to send comes in as a `Message`. That keeps the parts that are easy to get
wrong (what a filter lets through, which values are secrets, where a message may be sent, which failures are worth retrying) testable
without a server. The engine that queues, retries and rate-limits is `notifier.py`.

Rules carried over from ARTEX, and why:
  - A filter that cannot be read lets everything through. A channel that looks set up but sends nothing is the worst way to fail
    for something that exists to tell people about a rule violation. A value that can only be a typo is refused when it is saved instead.
  - Secrets are never served back. The API shows `__masked__:…last6` and a save that sends it back unchanged keeps the stored value.
    Changing where a channel sends to without entering its secrets again is refused: otherwise the stored secret could be sent to a
    server of the editor's choosing.
  - Nothing is sent to this machine or to a link-local address (cloud metadata) unless `TEMPERA_NOTIFY_ALLOW_LOCAL=1`. Private
    networks are allowed: a self-hosted Mattermost or SMTP relay is an ordinary setup.
  - A refusal that retrying cannot fix (bad token, rejected body) is permanent; a timeout, a 429 or a 5xx is worth another try.
"""

import ipaddress
import json
import os
import smtplib
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from email.message import EmailMessage

from ..security.alerts import RULE_BY_ID

ALLOW_LOCAL_ENV = "TEMPERA_NOTIFY_ALLOW_LOCAL"
MASKED_PREFIX = "__masked__"
SEND_TIMEOUT = 15

SEVERITY_RANK = {"info": 1, "low": 2, "high": 3, "critical": 4}
SEVERITY_LABEL = {"critical": "🔴 심각", "high": "🟠 높음", "low": "🔵 낮음", "info": "⚪ 정보"}
MODES = ("realtime", "digest")


class PermanentError(Exception):
    """A delivery that retrying cannot fix."""


# ---- what a channel takes

@dataclass(frozen=True)
class Filter:
    """Which alerts a channel is told about. Everything is optional; nothing set means everything."""

    min_severity: str = ""
    rule_ids: tuple[str, ...] = ()
    exclude_rule_ids: tuple[str, ...] = ()
    scenarios: tuple[str, ...] = ()

    @classmethod
    def parse(cls, raw) -> "Filter":
        """Never fails: a filter that cannot be read means no filter (see the module note)."""
        try:
            data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            if not isinstance(data, dict):
                return cls()
            texts = lambda key: tuple(str(item).strip() for item in (data.get(key) or []) if str(item).strip())  # noqa: E731
            severity = str(data.get("min_severity") or "")
            return cls(severity if severity in SEVERITY_RANK else "", texts("rule_ids"), texts("exclude_rule_ids"), texts("scenarios"))
        except (TypeError, ValueError):
            return cls()

    def as_dict(self) -> dict:
        return {"min_severity": self.min_severity, "rule_ids": list(self.rule_ids), "exclude_rule_ids": list(self.exclude_rule_ids), "scenarios": list(self.scenarios)}


def validate_filter(raw) -> Filter:
    """For a save: the values that would silently turn the filter into 'everything' are refused here instead."""
    data = raw if isinstance(raw, dict) else {}
    severity = str(data.get("min_severity") or "")
    if severity and severity not in SEVERITY_RANK:
        raise ValueError(f"올바르지 않은 최소 심각도입니다: {severity!r}. critical / high / low / info 중에서 선택하거나, 비워 두면 제한하지 않습니다")
    parsed = Filter.parse(data)
    unknown = [rule for rule in (*parsed.rule_ids, *parsed.exclude_rule_ids) if rule not in RULE_BY_ID]
    if unknown:
        raise ValueError(f"알 수 없는 규칙입니다: {', '.join(unknown)}")
    return parsed


def matches(flt: Filter, alert: dict) -> bool:
    severity = str(alert.get("severity") or "")
    if flt.min_severity and SEVERITY_RANK.get(severity, 0) < SEVERITY_RANK[flt.min_severity]:
        return False
    rule = str(alert.get("rule_id") or "")
    if rule in flt.exclude_rule_ids:
        return False
    if flt.rule_ids and rule not in flt.rule_ids:
        return False
    return not flt.scenarios or str(alert.get("scenario") or "") in flt.scenarios


# ---- what is sent

@dataclass
class Item:
    """One group of alerts: one rule in one Run, as many alerts as it raised."""

    rule_id: str
    severity: str
    run_id: str
    scenario: str
    count: int = 1
    at: str = ""
    environment: str = ""
    detail_url: str = ""


@dataclass
class Message:
    items: list[Item]
    batch: bool = False
    window_minutes: int = 0
    home_url: str = ""
    test: bool = False
    title: str = field(init=False)

    def __post_init__(self):
        if self.test:
            self.title = "Tempera 알림 채널 테스트"
        elif self.batch:
            total = sum(item.count for item in self.items)
            self.title = f"Tempera 알림 요약 · 최근 {self.window_minutes}분 · {total}건"
        else:
            self.title = f"Tempera · {SEVERITY_LABEL.get(self.items[0].severity, self.items[0].severity)} · {self.items[0].rule_id}"


def item_line(item: Item) -> str:
    head = " · ".join(part for part in (SEVERITY_LABEL.get(item.severity, item.severity), item.rule_id, item.scenario, f"{item.count}건" if item.count > 1 else "") if part)
    where = " · ".join(part for part in (item.run_id, item.environment) if part)
    return chr(10).join(line for line in (head, f"   {where}" if where else "", f"   {item.detail_url}" if item.detail_url else "") if line)


def render_text(message: Message, limit: int = 3500) -> tuple[str, int]:
    """The message as plain text and how many of its items fit. What does not fit is reported, not dropped (see `Channel.send`)."""
    if message.test:
        return f"{message.title}\n이 메시지가 보이면 채널이 올바르게 설정된 것입니다.", len(message.items)
    head = message.title
    lines, used = [], len(head)
    for item in message.items:
        line = item_line(item)
        if used + len(line) + 1 > limit and lines:
            break
        lines.append(line)
        used += len(line) + 1
    foot = f"\n{message.home_url}" if message.home_url else ""
    return head + "\n" + "\n".join(lines) + foot, len(lines)


# ---- where it may be sent

def _blocked_ip(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast


def allow_local() -> bool:
    return os.environ.get(ALLOW_LOCAL_ENV, "").strip().lower() in ("1", "true")


def check_destination(host: str, port: int) -> None:
    """Refuses a host that resolves to this machine or a link-local address. Checked when sending, so a name that changes its mind is caught."""
    if allow_local():
        return
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ConnectionError(f"주소를 찾을 수 없습니다: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if _blocked_ip(ip):
            raise PermanentError(f"로컬 또는 링크 로컬 주소 {ip} 로는 전송하지 않습니다 (로컬 서비스로 보내야 하면 {ALLOW_LOCAL_ENV}=1 로 설정하세요)")


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """The token is in the URL of most of these services: a redirect to another host would hand it over."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            raise PermanentError(f"다른 호스트로의 리다이렉트는 허용하지 않습니다 ({urllib.parse.urlsplit(req.full_url).netloc} → {urllib.parse.urlsplit(newurl).netloc})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SameHostRedirect)


def post_json(url: str, body: dict, headers: dict | None = None) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise PermanentError("http:// 또는 https:// 주소가 필요합니다")
    check_destination(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    request = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8", **(headers or {})})
    try:
        with _opener.open(request, timeout=SEND_TIMEOUT) as response:
            response.read(1024)
    except urllib.error.HTTPError as exc:
        text = exc.read(200).decode("utf-8", "replace").strip()
        error = f"HTTP {exc.code}" + (f": {text}" if text else "")
        # Retrying helps against a busy or restarting server, not against a refusal.
        if exc.code in (408, 429) or exc.code >= 500:
            raise ConnectionError(error) from exc
        raise PermanentError(error) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, PermanentError):
            raise exc.reason from exc
        raise ConnectionError(str(exc.reason)) from exc
    except (TimeoutError, OSError) as exc:
        raise ConnectionError(str(exc)) from exc


# ---- channels

def _text(cfg: dict, key: str) -> str:
    value = cfg.get(key)
    return value.strip() if isinstance(value, str) else ""


def _need(cfg: dict, *keys: str) -> None:
    missing = [key for key in keys if not _text(cfg, key)]
    if missing:
        raise ValueError(f"필수 항목이 비어 있습니다: {', '.join(missing)}")


def _check_url(cfg: dict, key: str) -> None:
    _need(cfg, key)
    parts = urllib.parse.urlsplit(_text(cfg, key))
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"{key}: http:// 또는 https:// 로 시작하는 주소여야 합니다")


class Channel:
    """A kind of destination. Stateless: everything it needs is in `cfg`, because one instance serves every channel of its kind at once."""

    kind = ""
    # Keys whose values are credentials, and keys that decide where a message goes.
    secret_keys: tuple[str, ...] = ()
    destination_keys: tuple[str, ...] = ()
    # What the service itself allows per minute; the default for a new channel. 0 is no known limit.
    default_rate_per_min = 0

    def validate(self, cfg: dict) -> None:
        raise NotImplementedError

    def send(self, cfg: dict, message: Message) -> int:
        """Delivers the message and returns how many of its items were in it. Fewer than all means the service's length limit cut it: the caller keeps the rest."""
        raise NotImplementedError


class Webhook(Channel):
    kind = "webhook"
    secret_keys = ("url", "headers")
    destination_keys = ("url",)

    def validate(self, cfg):
        _check_url(cfg, "url")
        headers = cfg.get("headers")
        if headers is not None and not (isinstance(headers, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in headers.items())):
            raise ValueError("headers: 이름과 값이 모두 문자열인 객체여야 합니다")

    def send(self, cfg, message):
        text, kept = render_text(message)
        body = {"title": message.title, "batch": message.batch, "test": message.test, "text": text,
                "items": [item.__dict__ for item in message.items[:kept]]}
        post_json(_text(cfg, "url"), body, cfg.get("headers") if isinstance(cfg.get("headers"), dict) else None)
        return kept


class Slack(Channel):
    kind = "slack"
    secret_keys = ("url",)
    destination_keys = ("url",)
    default_rate_per_min = 60

    def validate(self, cfg):
        _check_url(cfg, "url")

    def send(self, cfg, message):
        text, kept = render_text(message, 3000)
        post_json(_text(cfg, "url"), {"text": text})
        return kept


class Discord(Channel):
    kind = "discord"
    secret_keys = ("url",)
    destination_keys = ("url",)
    default_rate_per_min = 30

    def validate(self, cfg):
        _check_url(cfg, "url")

    def send(self, cfg, message):
        text, kept = render_text(message, 1900)
        post_json(_text(cfg, "url"), {"content": text})
        return kept


class Telegram(Channel):
    kind = "telegram"
    secret_keys = ("bot_token",)
    destination_keys = ("chat_id",)
    default_rate_per_min = 20

    def validate(self, cfg):
        _need(cfg, "bot_token", "chat_id")

    def send(self, cfg, message):
        text, kept = render_text(message, 3800)
        post_json(f"https://api.telegram.org/bot{_text(cfg, 'bot_token')}/sendMessage", {"chat_id": _text(cfg, "chat_id"), "text": text, "disable_web_page_preview": True})
        return kept


class Email(Channel):
    kind = "email"
    secret_keys = ("password",)
    destination_keys = ("host", "port", "to")
    default_rate_per_min = 10

    def validate(self, cfg):
        _need(cfg, "host", "sender", "to")
        port = cfg.get("port")
        if port not in (None, "") and not (str(port).isdigit() and 0 < int(port) < 65536):
            raise ValueError("port: 1~65535 사이의 숫자여야 합니다")
        if cfg.get("security") not in (None, "", "starttls", "ssl", "none"):
            raise ValueError("security: starttls / ssl / none 중 하나여야 합니다")

    def send(self, cfg, message):
        text, kept = render_text(message, 20000)
        mail = EmailMessage()
        mail["Subject"], mail["From"] = message.title, _text(cfg, "sender")
        mail["To"] = ", ".join(part.strip() for part in _text(cfg, "to").replace(";", ",").split(",") if part.strip())
        mail.set_content(text)
        security = _text(cfg, "security") or "starttls"
        port = int(cfg.get("port") or (465 if security == "ssl" else 587 if security == "starttls" else 25))
        check_destination(_text(cfg, "host"), port)
        try:
            smtp = smtplib.SMTP_SSL(_text(cfg, "host"), port, timeout=SEND_TIMEOUT, context=ssl.create_default_context()) if security == "ssl" else smtplib.SMTP(_text(cfg, "host"), port, timeout=SEND_TIMEOUT)
            with smtp:
                if security == "starttls":
                    smtp.starttls(context=ssl.create_default_context())
                if _text(cfg, "username"):
                    smtp.login(_text(cfg, "username"), _text(cfg, "password"))
                smtp.send_message(mail)
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as exc:
            raise PermanentError(str(exc)) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise ConnectionError(str(exc)) from exc
        return kept


CHANNELS: dict[str, Channel] = {channel.kind: channel for channel in (Slack(), Discord(), Telegram(), Email(), Webhook())}


# ---- secrets in what the API serves

def masked(secret: str) -> str:
    return MASKED_PREFIX if len(secret) <= 6 else f"{MASKED_PREFIX}:…{secret[-6:]}"


def is_masked(value) -> bool:
    return isinstance(value, str) and value.startswith(MASKED_PREFIX)


def mask_config(kind: str, cfg: dict) -> dict:
    """The settings as the API serves them. A kind that is not known serves nothing rather than what might be a credential."""
    channel = CHANNELS.get(kind)
    if channel is None:
        return {}
    return {key: (masked(value) if isinstance(value, str) else MASKED_PREFIX) if key in channel.secret_keys and value not in (None, "", {}) else value for key, value in cfg.items()}


def merge_config(kind: str, stored: dict, incoming: dict) -> dict:
    """The settings of an edit: a masked value keeps the stored one. Changing where it sends without re-entering the secrets is refused."""
    channel = CHANNELS[kind]
    merged = dict(incoming)
    kept = [key for key in channel.secret_keys if is_masked(incoming.get(key))]
    for key in kept:
        merged[key] = stored.get(key, "")
    moved = [key for key in channel.destination_keys if key in incoming and not is_masked(incoming[key]) and incoming[key] != stored.get(key)]
    if moved and kept:
        raise ValueError(f"{', '.join(moved)} 을(를) 바꾸려면 {', '.join(kept)} 도 다시 입력해야 합니다. 저장된 값을 다른 곳으로 보낼 수 없게 하기 위한 제한입니다")
    return merged
