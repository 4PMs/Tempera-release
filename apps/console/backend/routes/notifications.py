from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from ..notifications import notifier, notify
from ..security.alerts import RULES as ALERT_RULES

class NotifySettingsBody(BaseModel):
    enabled: bool | None = None
    public_base_url: str | None = Field(None, max_length=300)
    digest_minutes: int | None = Field(None, ge=1, le=1440)

class ChannelBody(BaseModel):
    name: str | None = Field(None, max_length=80)
    kind: str | None = Field(None, max_length=20)
    enabled: bool | None = None
    config: dict | None = None
    mode: str | None = Field(None, max_length=10)
    filter: dict | None = None
    rate_per_min: int | None = Field(None, ge=0, le=600)


def create_router(store):
    router = APIRouter()

    def _channel_view(channel: dict, counts: dict | None = None) -> dict:
        """A channel as the API serves it: its credentials masked, with how its deliveries stand."""
        zero = {"pending": 0, "sending": 0, "sent": 0, "failed": 0, "last_sent_at": None}
        return {**channel, "config": notify.mask_config(channel["kind"], channel["config"]), "deliveries": counts or zero}

    def _channel_or_404(channel_id: int) -> dict:
        channel = store.get_channel(channel_id)
        if channel is None:
            raise HTTPException(404, "channel not found")
        return channel

    def _checked_channel(kind: str, name: str, mode: str, config: dict, flt: dict | None) -> dict:
        """The parts of a channel that must be right before it is saved, or a 422 that says which."""
        if not name.strip():
            raise HTTPException(422, "이름이 비어 있습니다")
        if mode not in notify.MODES:
            raise HTTPException(422, f"mode: {' / '.join(notify.MODES)} 중 하나여야 합니다")
        try:
            notify.CHANNELS[kind].validate(config)
            return notify.validate_filter(flt or {}).as_dict()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def _name_free(name: str, own_id: int | None = None) -> None:
        if any(item["name"] == name and item["channel_id"] != own_id for item in store.list_channels()):
            raise HTTPException(409, "같은 이름의 채널이 이미 있습니다")




    @router.get("/api/notifications")
    def notifications():
        """The outbound notification setup: the settings, the kinds of channel that can be added, and the channels with how their deliveries stand."""
        counts = store.delivery_counts()
        return {
            "settings": notifier.settings_of(store),
            "kinds": [
                {
                    "kind": kind,
                    "secret_keys": list(channel.secret_keys),
                    "destination_keys": list(channel.destination_keys),
                    "default_rate_per_min": channel.default_rate_per_min,
                }
                for kind, channel in notify.CHANNELS.items()
            ],
            "severities": list(notify.SEVERITY_RANK),
            "rules": [{"id": rule.id, "severity": rule.severity} for rule in ALERT_RULES],
            "channels": [
                _channel_view(channel, counts.get(channel["channel_id"]))
                for channel in store.list_channels()
            ],
        }


    @router.put("/api/notifications/settings")
    def update_notification_settings(body: NotifySettingsBody):
        before = notifier.settings_of(store)
        if body.public_base_url is not None:
            url = body.public_base_url.strip()
            if url and not url.startswith(("http://", "https://")):
                raise HTTPException(
                    422, "public_base_url: http:// 또는 https:// 로 시작하는 주소여야 합니다"
                )
            store.set_setting(notifier.SETTING_BASE_URL, url.rstrip("/"))
        if body.enabled is not None:
            store.set_setting(notifier.SETTING_ENABLED, "1" if body.enabled else "0")
        if body.digest_minutes is not None:
            store.set_setting(notifier.SETTING_DIGEST_MINUTES, str(body.digest_minutes))
        after = notifier.settings_of(store)
        changed = [key for key in after if after[key] != before[key]]
        if changed:
            store.add_audit(
                "local-console",
                "notify.settings",
                "notification_settings",
                "settings",
                [],
                {"fields": changed},
            )
        return after


    @router.post("/api/notifications/channels", status_code=201)
    def create_notification_channel(body: ChannelBody):
        kind = body.kind or ""
        if kind not in notify.CHANNELS:
            raise HTTPException(422, f"kind: {' / '.join(notify.CHANNELS)} 중 하나여야 합니다")
        name = (body.name or "").strip()
        config, mode = body.config or {}, body.mode or "realtime"
        flt = _checked_channel(kind, name, mode, config, body.filter)
        _name_free(name)
        rate = (
            body.rate_per_min
            if body.rate_per_min is not None
            else notify.CHANNELS[kind].default_rate_per_min
        )
        channel = store.create_channel(
            name, kind, True if body.enabled is None else body.enabled, config, mode, flt, rate
        )
        store.add_audit(
            "local-console",
            "notify.channel.create",
            "notification_channel",
            name,
            [],
            {"kind": kind, "mode": mode},
        )
        return _channel_view(channel)


    @router.patch("/api/notifications/channels/{channel_id}")
    def update_notification_channel(channel_id: int, body: ChannelBody):
        channel = _channel_or_404(channel_id)
        if body.kind is not None and body.kind != channel["kind"]:
            raise HTTPException(422, "채널 유형은 바꿀 수 없습니다. 새 채널을 만드세요")
        name = (body.name if body.name is not None else channel["name"]).strip()
        mode = body.mode if body.mode is not None else channel["mode"]
        try:
            config = (
                notify.merge_config(channel["kind"], channel["config"], body.config)
                if body.config is not None
                else channel["config"]
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        flt = _checked_channel(
            channel["kind"],
            name,
            mode,
            config,
            body.filter if body.filter is not None else channel["filter"],
        )
        _name_free(name, channel_id)
        enabled = channel["enabled"] if body.enabled is None else body.enabled
        rate = channel["rate_per_min"] if body.rate_per_min is None else body.rate_per_min
        updated = store.update_channel(channel_id, name, enabled, config, mode, flt, rate)
        fields = [
            field
            for field, was, now in (
                ("name", channel["name"], name),
                ("enabled", channel["enabled"], enabled),
                ("mode", channel["mode"], mode),
                ("rate_per_min", channel["rate_per_min"], rate),
                ("filter", channel["filter"], flt),
                ("config", channel["config"], config),
            )
            if was != now
        ]
        if fields:
            store.add_audit(
                "local-console",
                "notify.channel.update",
                "notification_channel",
                name,
                [],
                {
                    "kind": channel["kind"],
                    "fields": fields,
                    **({"was": channel["name"]} if name != channel["name"] else {}),
                },
            )
        return _channel_view(updated, store.delivery_counts().get(channel_id))


    @router.delete("/api/notifications/channels/{channel_id}", status_code=204)
    def delete_notification_channel(channel_id: int):
        channel = _channel_or_404(channel_id)
        store.delete_channel(channel_id)
        store.add_audit(
            "local-console",
            "notify.channel.delete",
            "notification_channel",
            channel["name"],
            [],
            {"kind": channel["kind"]},
        )


    @router.post("/api/notifications/channels/{channel_id}/test")
    def test_notification_channel(channel_id: int):
        """Sends a test message now, whether or not the channel is on, and says what the service answered."""
        channel = _channel_or_404(channel_id)
        message = notify.Message(
            [notify.Item("roe.violation", "critical", "test", "Tempera test")],
            test=True,
            home_url=notifier.settings_of(store)["public_base_url"],
        )
        try:
            notify.CHANNELS[channel["kind"]].send(channel["config"], message)
        except Exception as exc:  # noqa: BLE001 - whatever the service or the network says is the answer
            store.add_audit(
                "local-console",
                "notify.channel.test",
                "notification_channel",
                channel["name"],
                [],
                {"kind": channel["kind"], "ok": False},
            )
            raise HTTPException(502, f"전송 실패 ({type(exc).__name__})") from exc
        store.add_audit(
            "local-console",
            "notify.channel.test",
            "notification_channel",
            channel["name"],
            [],
            {"kind": channel["kind"], "ok": True},
        )
        return {"ok": True}


    @router.get("/api/notifications/deliveries")
    def notification_deliveries(
        channel_id: int | None = None,
        state: str | None = Query(None, pattern="^(pending|sending|sent|failed)$"),
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=200),
    ):
        """What was sent (or is waiting, or failed) to which channel, newest first."""
        rows, total = store.list_deliveries(channel_id, state, page_size, (page - 1) * page_size)
        return {"total": total, "page": page, "page_size": page_size, "deliveries": rows}


    @router.post("/api/notifications/deliveries/{delivery_id}/retry")
    def retry_notification_delivery(delivery_id: int):
        if not store.retry_delivery(delivery_id):
            raise HTTPException(409, "only a failed delivery can be retried")
        return {"ok": True}

    return router
