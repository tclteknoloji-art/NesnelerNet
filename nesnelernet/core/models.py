"""NesnelerNet çekirdek veri modelleri (Pydantic v2)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DeviceCategory(str, Enum):
    ROUTER = "router"
    SMART_PLUG = "smart_plug"
    SMART_LIGHT = "smart_light"
    SMART_TV = "smart_tv"
    CAMERA = "camera"
    IOT_MCU = "iot_mcu"
    SMART_APPLIANCE = "smart_appliance"
    COMPUTER = "computer"
    MOBILE = "mobile"
    MEDIA = "media"
    UNKNOWN = "unknown"


class DeviceStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


class DiscoveredService(BaseModel):
    protocol: str  # mdns, ssdp, tcp
    service_type: str
    port: int | None = None
    name: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Device(BaseModel):
    """Ağda tespit edilen ve yönetilebilen her cihazın birleşik modeli."""

    id: str  # MAC varsa normalize MAC (aa:bb:cc:dd:ee:ff), yoksa ip:<ip>
    ip: str
    mac: str | None = None
    hostname: str | None = None
    custom_name: str | None = None
    room: str | None = None
    vendor: str | None = None
    category: DeviceCategory = DeviceCategory.UNKNOWN
    status: DeviceStatus = DeviceStatus.ONLINE
    is_gateway: bool = False
    open_ports: list[int] = Field(default_factory=list)
    services: list[DiscoveredService] = Field(default_factory=list)
    suggested_adapter: str | None = None
    adapter: str | None = None
    adapter_config: dict[str, Any] = Field(default_factory=dict)
    capabilities: list[str] = Field(default_factory=list)
    state: dict[str, Any] = Field(default_factory=dict)
    first_seen: datetime = Field(default_factory=utc_now)
    last_seen: datetime = Field(default_factory=utc_now)

    @property
    def display_name(self) -> str:
        return self.custom_name or self.hostname or self.vendor or self.ip


class DeviceUpdateRequest(BaseModel):
    custom_name: str | None = None
    room: str | None = None
    category: DeviceCategory | None = None
    adapter: str | None = None
    adapter_config: dict[str, Any] | None = None


class NetworkInfo(BaseModel):
    local_ip: str
    gateway_ip: str | None = None
    subnet_cidr: str
    interface: str | None = None
    hostname: str
    platform: str


class ScanSummary(BaseModel):
    scan_id: str
    started_at: datetime
    finished_at: datetime
    subnet_cidr: str
    device_count: int
    online_count: int
    demo_mode: bool = False


class CommandRequest(BaseModel):
    command: str
    params: dict[str, Any] = Field(default_factory=dict)
    adapter: str | None = None


class CommandResult(BaseModel):
    success: bool
    device_id: str
    adapter: str
    command: str
    message: str
    data: dict[str, Any] = Field(default_factory=dict)
    executed_at: datetime = Field(default_factory=utc_now)
