"""mDNS / Bonjour (Zeroconf) akıllı cihaz keşif motoru."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

from nesnelernet.core.models import DiscoveredService

SMART_MDNS_SERVICES: list[str] = [
    "_http._tcp.local.",
    "_hap._tcp.local.",
    "_googlecast._tcp.local.",
    "_androidtvremote2._tcp.local.",
    "_androidtvremote._tcp.local.",
    "_airplay._tcp.local.",
    "_esphomelib._tcp.local.",
    "_mqtt._tcp.local.",
    "_hue._tcp.local.",
    "_matter._tcp.local.",
    "_matterc._udp.local.",
    "_miio._udp.local.",
    "_shelly._tcp.local.",
    "_wled._tcp.local.",
    "_spotify-connect._tcp.local.",
    "_home-assistant._tcp.local.",
]


async def scan_mdns(timeout_s: float = 2.5) -> dict[str, list[DiscoveredService]]:
    """Yerel ağda mDNS yayını yapan akıllı cihazları tespit eder.

    Dönen sözlük: {ip_adresi: [DiscoveredService, ...]}
    """
    try:
        from zeroconf import ServiceStateChange
        from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf
    except ImportError:
        return {}

    discovered: dict[str, list[DiscoveredService]] = {}
    found_pairs: set[tuple[str, str]] = set()
    loop = asyncio.get_running_loop()

    async def _resolve(aiozc: AsyncZeroconf, service_type: str, name: str) -> None:
        info = AsyncServiceInfo(service_type, name)
        try:
            ok = await info.async_request(aiozc.zeroconf, 1200)
        except Exception:
            return
        if not ok:
            return

        props: dict[str, Any] = {}
        for k, v in (info.properties or {}).items():
            key = k.decode("utf-8", errors="ignore") if isinstance(k, bytes) else str(k)
            val = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
            props[key] = val

        for addr_bytes in info.addresses:
            try:
                ip = socket.inet_ntoa(addr_bytes)
            except OSError:
                continue
            svc = DiscoveredService(
                protocol="mdns",
                service_type=service_type,
                port=info.port,
                name=name.replace(f".{service_type}", ""),
                metadata={
                    "server": info.server,
                    **props,
                },
            )
            discovered.setdefault(ip, []).append(svc)

    aiozc = AsyncZeroconf()
    tasks: list[asyncio.Task[None]] = []

    def _on_state_change(
        zeroconf: Any,
        service_type: str,
        name: str,
        state_change: ServiceStateChange,
    ) -> None:
        if state_change in (ServiceStateChange.Added, ServiceStateChange.Updated):
            pair = (service_type, name)
            if pair not in found_pairs:
                found_pairs.add(pair)
                tasks.append(loop.create_task(_resolve(aiozc, service_type, name)))

    browser = AsyncServiceBrowser(
        aiozc.zeroconf, SMART_MDNS_SERVICES, handlers=[_on_state_change]
    )
    try:
        await asyncio.sleep(timeout_s)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        await browser.async_cancel()
        await aiozc.async_close()

    return discovered
