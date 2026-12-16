"""Cihaz sürücü (adapter) kayıt ve çözümleme merkezi."""

from __future__ import annotations

from nesnelernet.adapters.base import DeviceAdapter
from nesnelernet.adapters.http_generic import HttpGenericAdapter
from nesnelernet.adapters.mqtt import MqttAdapter
from nesnelernet.adapters.tapo_camera import TapoCameraAdapter
from nesnelernet.adapters.tcl_tv import TclTvAdapter
from nesnelernet.adapters.wol import WolAdapter


class AdapterRegistry:
    """Yeni IoT sürücülerini dinamik olarak kaydedip yönetir."""

    def __init__(self) -> None:
        self._adapters: dict[str, DeviceAdapter] = {}
        self.register(TapoCameraAdapter())
        self.register(TclTvAdapter())
        self.register(HttpGenericAdapter())
        self.register(WolAdapter())
        self.register(MqttAdapter())

    def register(self, adapter: DeviceAdapter) -> None:
        self._adapters[adapter.name] = adapter

    def get(self, name: str) -> DeviceAdapter | None:
        return self._adapters.get(name)

    def list_metadata(self) -> list[dict[str, object]]:
        return [
            {
                "name": adapter.name,
                "description": adapter.description,
                "supported_commands": adapter.supported_commands,
            }
            for adapter in self._adapters.values()
        ]
