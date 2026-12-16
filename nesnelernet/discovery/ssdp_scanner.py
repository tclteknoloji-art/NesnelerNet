"""SSDP / UPnP keşif motoru (Modemler, Smart TV'ler, Hue Bridge, Kameralar)."""

from __future__ import annotations

import asyncio
import socket
from typing import Any

from nesnelernet.core.models import DiscoveredService

SSDP_ADDR = ("239.255.255.250", 1900)
SSDP_MSEARCH = (
    "M-SEARCH * HTTP/1.1\r\n"
    "HOST: 239.255.255.250:1900\r\n"
    'MAN: "ssdp:discover"\r\n'
    "MX: 2\r\n"
    "ST: ssdp:all\r\n\r\n"
).encode("utf-8")


def _parse_ssdp_headers(raw: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in raw.splitlines()[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return headers


class _SSDPProtocol(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.results: dict[str, dict[str, DiscoveredService]] = {}

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        ip = addr[0]
        text = data.decode("utf-8", errors="ignore")
        headers = _parse_ssdp_headers(text)
        st = headers.get("st") or headers.get("nt") or "ssdp:device"
        server = headers.get("server", "")
        location = headers.get("location", "")
        key = f"{st}|{location}"
        svc = DiscoveredService(
            protocol="ssdp",
            service_type=st,
            name=server or st,
            metadata={k: v for k, v in headers.items() if k in ("server", "location", "usn")},
        )
        self.results.setdefault(ip, {})[key] = svc


async def scan_ssdp(timeout_s: float = 2.2) -> dict[str, list[DiscoveredService]]:
    """UDP multicast M-SEARCH göndererek UPnP/SSDP cihazlarını toplar."""
    loop = asyncio.get_running_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setblocking(False)

    try:
        sock.bind(("", 0))
        transport, protocol = await loop.create_datagram_endpoint(
            _SSDPProtocol, sock=sock
        )
    except OSError:
        sock.close()
        return {}

    try:
        transport.sendto(SSDP_MSEARCH, SSDP_ADDR)
        await asyncio.sleep(timeout_s)
    finally:
        transport.close()

    return {
        ip: list(svc_map.values())
        for ip, svc_map in protocol.results.items()
    }
