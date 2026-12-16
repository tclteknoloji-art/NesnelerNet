"""MQTT tabanlı IoT sürücüsü (ESP32, Tasmota, Zigbee2MQTT vb.)."""

from __future__ import annotations

from typing import Any

from nesnelernet.adapters.base import DeviceAdapter
from nesnelernet.core.models import CommandResult, Device


class MqttAdapter(DeviceAdapter):
    name = "mqtt"
    description = "MQTT broker üzerinden ESP32, Tasmota ve Zigbee2MQTT cihaz kontrolü"
    supported_commands = ["publish", "power_toggle", "power_on", "power_off"]

    async def execute(
        self,
        device: Device,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        params = params or {}
        try:
            import aiomqtt
        except ImportError:
            return CommandResult(
                success=False,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message="MQTT sürücüsü için 'pip install nesnelernet[mqtt]' kurulumu gereklidir.",
            )

        broker = str(params.get("broker") or device.adapter_config.get("broker") or device.ip)
        port = int(params.get("port") or device.adapter_config.get("port") or 1883)
        base_topic = str(
            params.get("topic")
            or device.adapter_config.get("topic")
            or f"nesnelernet/{device.id.replace(':', '')}"
        )

        if command in ("power_toggle", "power_on", "power_off"):
            topic = f"{base_topic}/power/set"
            payload = {"power_toggle": "TOGGLE", "power_on": "ON", "power_off": "OFF"}[command]
        elif command == "publish":
            topic = str(params.get("topic", base_topic))
            payload = str(params.get("payload", ""))
        else:
            return CommandResult(
                success=False,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=f"Desteklenmeyen MQTT komutu: {command}",
            )

        try:
            async with aiomqtt.Client(hostname=broker, port=port, timeout=4.0) as client:
                await client.publish(topic, payload)
            return CommandResult(
                success=True,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=f"MQTT yayınlandı -> {broker}:{port} [{topic}] = {payload}",
                data={"broker": broker, "port": port, "topic": topic, "payload": payload},
            )
        except Exception as exc:
            return CommandResult(
                success=False,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=f"MQTT bağlantı hatası ({broker}:{port}): {exc}",
            )
