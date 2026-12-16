"""Ping ve Wake-on-LAN (WoL) sürücüsü (PC, Smart TV, NAS, Raspberry Pi)."""

from __future__ import annotations

import asyncio
import platform
import socket
import time
from typing import Any

from nesnelernet.adapters.base import DeviceAdapter
from nesnelernet.core.models import CommandResult, Device
from nesnelernet.discovery.oui import normalize_mac


async def ping_device(ip: str, timeout_s: float = 1.5) -> tuple[bool, float | None]:
    """Cihaza ping atar; (erişilebilir_mi, gecikme_ms) döndürür."""
    system = platform.system().lower()
    if system == "windows":
        cmd = ["ping", "-n", "1", "-w", str(int(timeout_s * 1000)), ip]
    elif system == "darwin":
        cmd = ["ping", "-c", "1", "-W", str(int(timeout_s * 1000)), ip]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", ip]

    start = time.perf_counter()
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=timeout_s + 0.5)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        return proc.returncode == 0, elapsed_ms
    except (OSError, asyncio.TimeoutError):
        return False, None


def send_wol_packet(mac: str, broadcast_ip: str = "255.255.255.255", port: int = 9) -> None:
    """MAC adresine Wake-on-LAN sihirli paketi (6x0xFF + 16xMAC) gönderir."""
    norm = normalize_mac(mac)
    if not norm:
        raise ValueError(f"Geçersiz MAC adresi: {mac}")
    mac_bytes = bytes.fromhex(norm.replace(":", ""))
    magic_packet = b"\xff" * 6 + mac_bytes * 16

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(magic_packet, (broadcast_ip, port))


class WolAdapter(DeviceAdapter):
    name = "wol"
    description = "Ping durum kontrolü ve Wake-on-LAN (ağ üzerinden uyandırma)"
    supported_commands = ["ping", "wake_on_lan"]

    async def execute(
        self,
        device: Device,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        params = params or {}

        if command == "ping":
            ok, latency_ms = await ping_device(device.ip)
            return CommandResult(
                success=ok,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=(
                    f"{device.ip} yanıt verdi ({latency_ms} ms)"
                    if ok
                    else f"{device.ip} ping yanıtı vermedi"
                ),
                data={"reachable": ok, "latency_ms": latency_ms},
            )

        if command == "wake_on_lan":
            if not device.mac:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message="Wake-on-LAN için cihazın MAC adresi bilinmiyor.",
                )
            broadcast_ip = str(params.get("broadcast_ip", "255.255.255.255"))
            port = int(params.get("port", 9))
            try:
                send_wol_packet(device.mac, broadcast_ip=broadcast_ip, port=port)
                return CommandResult(
                    success=True,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"{device.mac} adresine Wake-on-LAN paketi gönderildi.",
                    data={"mac": device.mac, "broadcast_ip": broadcast_ip, "port": port},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"Wake-on-LAN hatası: {exc}",
                )

        return CommandResult(
            success=False,
            device_id=device.id,
            adapter=self.name,
            command=command,
            message=f"Desteklenmeyen komut: {command}",
        )
