"""NesnelerNet FastAPI REST API, WebSocket ve Web Kontrol Paneli sunucusu."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from nesnelernet import __version__
from nesnelernet.adapters.registry import AdapterRegistry
from nesnelernet.core.event_bus import EventBus
from nesnelernet.core.models import (
    CommandRequest,
    CommandResult,
    Device,
    DeviceUpdateRequest,
    NetworkInfo,
)
from nesnelernet.core.storage import DeviceStorage
from nesnelernet.discovery.coordinator import DiscoveryCoordinator
from nesnelernet.discovery.network_info import get_network_info

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class ScanRequest(BaseModel):
    subnet: str | None = None
    active_sweep: bool = True
    probe_ports: bool = True
    demo: bool = False


def create_app(db_path: str | Path = "nesnelernet.db") -> FastAPI:
    app = FastAPI(
        title="NesnelerNet IoT Hub",
        version=__version__,
        description="Modüler yerel ağ keşif ve akıllı cihaz yönetim API'si",
    )

    storage = DeviceStorage(db_path=db_path)
    event_bus = EventBus()
    coordinator = DiscoveryCoordinator(storage=storage, event_bus=event_bus)
    adapters = AdapterRegistry()

    app.state.storage = storage
    app.state.event_bus = event_bus
    app.state.coordinator = coordinator
    app.state.adapters = adapters

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_path = WEB_DIR / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/manifest.json")
    async def manifest() -> FileResponse:
        return FileResponse(WEB_DIR / "manifest.json", media_type="application/manifest+json")

    @app.get("/icon.svg")
    async def icon() -> FileResponse:
        return FileResponse(WEB_DIR / "icon.svg", media_type="image/svg+xml")

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/network", response_model=NetworkInfo)
    async def network_info(subnet: str | None = Query(default=None)) -> NetworkInfo:
        return get_network_info(subnet_override=subnet)

    @app.get("/api/devices", response_model=list[Device])
    async def list_devices() -> list[Device]:
        return storage.list_devices()

    @app.get("/api/devices/{device_id}")
    async def get_device(device_id: str) -> dict[str, Any]:
        device = storage.get_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Cihaz bulunamadı")
        logs = storage.list_command_logs(device_id=device_id, limit=15)
        return {"device": device.model_dump(mode="json"), "logs": logs}

    @app.patch("/api/devices/{device_id}", response_model=Device)
    async def update_device(device_id: str, payload: DeviceUpdateRequest) -> Device:
        device = storage.get_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Cihaz bulunamadı")
        updates = payload.model_dump(exclude_none=True)
        updated = device.model_copy(update=updates)
        saved = storage.upsert_device(updated, preserve_user_fields=False)
        await event_bus.publish("device.updated", saved.model_dump(mode="json"))
        return saved

    @app.delete("/api/devices/{device_id}")
    async def delete_device(device_id: str) -> dict[str, bool]:
        ok = storage.delete_device(device_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Cihaz bulunamadı")
        await event_bus.publish("device.deleted", {"device_id": device_id})
        return {"deleted": True}

    @app.post("/api/scan")
    async def run_scan(req: ScanRequest) -> dict[str, Any]:
        devices, summary = await coordinator.scan(
            subnet=req.subnet,
            active_sweep=req.active_sweep,
            probe_ports=req.probe_ports,
            demo=req.demo,
        )
        return {
            "summary": summary.model_dump(mode="json"),
            "devices": [d.model_dump(mode="json") for d in devices],
        }

    @app.get("/api/scans")
    async def list_scans() -> list[dict[str, Any]]:
        return [s.model_dump(mode="json") for s in storage.list_scans(limit=20)]

    @app.get("/api/adapters")
    async def list_adapters() -> list[dict[str, object]]:
        return adapters.list_metadata()

    @app.post("/api/devices/{device_id}/command", response_model=CommandResult)
    async def execute_command(device_id: str, req: CommandRequest) -> CommandResult:
        device = storage.get_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Cihaz bulunamadı")

        adapter_name = req.adapter or device.adapter or device.suggested_adapter or "http_generic"
        adapter = adapters.get(adapter_name)
        if not adapter:
            raise HTTPException(status_code=400, detail=f"Bilinmeyen sürücü: {adapter_name}")

        result = await adapter.execute(device, req.command, req.params)
        storage.record_command(result)
        await event_bus.publish("device.command", result.model_dump(mode="json"))
        return result

    @app.websocket("/ws")
    async def websocket_events(ws: WebSocket) -> None:
        await ws.accept()
        queue = event_bus.subscribe()
        try:
            while True:
                event = await queue.get()
                await ws.send_json(event)
        except WebSocketDisconnect:
            pass
        finally:
            event_bus.unsubscribe(queue)

    return app


app = create_app()
