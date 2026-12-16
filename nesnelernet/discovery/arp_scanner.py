"""ARP tablosu okuyucu ve asenkron ping tarayıcı (kök yetkisi gerektirmez)."""

from __future__ import annotations

import asyncio
import ipaddress
import platform
import re
import socket
from dataclasses import dataclass

from nesnelernet.discovery.oui import normalize_mac


@dataclass
class ArpEntry:
    ip: str
    mac: str | None = None
    hostname: str | None = None


async def _ping_host(ip: str, semaphore: asyncio.Semaphore, timeout_s: float = 0.8) -> bool:
    """Tek bir IP adresine hızlı ping atarak ARP tablosunu günceller."""
    system = platform.system().lower()
    if system == "windows":
        cmd = ["ping", "-n", "1", "-w", str(int(timeout_s * 1000)), ip]
    elif system == "darwin":
        cmd = ["ping", "-c", "1", "-W", str(int(timeout_s * 1000)), ip]
    else:
        cmd = ["ping", "-c", "1", "-W", "1", ip]

    async with semaphore:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.wait(), timeout=timeout_s + 0.6)
            return proc.returncode == 0
        except (OSError, asyncio.TimeoutError):
            return False


async def read_arp_table() -> dict[str, str]:
    """İşletim sisteminin ARP/komşu tablosunu okuyup {ip: mac} sözlüğü döndürür."""
    system = platform.system().lower()
    commands = (
        [["ip", "neigh", "show"], ["arp", "-an"]]
        if system == "linux"
        else [["arp", "-a"]]
    )

    output = ""
    for cmd in commands:
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=4)
            text = stdout.decode("utf-8", errors="ignore")
            if text.strip():
                output = text
                break
        except (OSError, asyncio.TimeoutError):
            continue

    entries: dict[str, str] = {}
    if not output:
        return entries

    # Linux `ip neigh`: 192.168.1.1 dev eth0 lladdr aa:bb:cc:dd:ee:ff REACHABLE
    # macOS/Linux `arp -an`: ? (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0 ...
    # Windows `arp -a`:   192.168.1.1           aa-bb-cc-dd-ee-ff     dynamic
    ip_mac_pattern = re.compile(
        r"(\d{1,3}(?:\.\d{1,3}){3})[^\n]*?((?:[0-9a-fA-F]{1,2}[:-]){5}[0-9a-fA-F]{1,2})"
    )
    for line in output.splitlines():
        if "FAILED" in line or "INCOMPLETE" in line or "incomplete" in line:
            continue
        match = ip_mac_pattern.search(line)
        if not match:
            continue
        ip_str, raw_mac = match.group(1), match.group(2)
        mac = normalize_mac(raw_mac)
        if not mac or mac in {"ff:ff:ff:ff:ff:ff", "00:00:00:00:00:00"}:
            continue
        # Multicast / broadcast IP'leri atla
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if ip_obj.is_multicast or ip_obj.is_loopback or ip_str.endswith(".255"):
                continue
        except ValueError:
            continue
        entries[ip_str] = mac

    return entries


async def _reverse_dns(ip: str) -> str | None:
    loop = asyncio.get_running_loop()
    try:
        host, _, _ = await asyncio.wait_for(
            loop.run_in_executor(None, socket.gethostbyaddr, ip),
            timeout=0.5,
        )
        return host
    except (OSError, asyncio.TimeoutError):
        return None


async def scan_subnet_arp(
    subnet_cidr: str,
    active_sweep: bool = True,
    max_concurrency: int = 64,
) -> list[ArpEntry]:
    """Alt ağı tarar (ping sweep + ARP tablosu + ters DNS)."""
    network = ipaddress.ip_network(subnet_cidr, strict=False)
    hosts = [str(ip) for ip in network.hosts()]
    # Çok büyük alt ağlarda (ör. /16) ilk 254 adresi tara
    if len(hosts) > 256:
        hosts = hosts[:254]

    responding_ips: set[str] = set()
    if active_sweep and hosts:
        sem = asyncio.Semaphore(max_concurrency)
        results = await asyncio.gather(
            *(_ping_host(ip, sem) for ip in hosts),
            return_exceptions=True,
        )
        for ip, ok in zip(hosts, results):
            if ok is True:
                responding_ips.add(ip)

    arp_map = await read_arp_table()

    # Sadece hedef alt ağdaki IP'leri birleştir
    discovered_ips: set[str] = set(responding_ips)
    for ip_str in arp_map:
        try:
            if ipaddress.ip_address(ip_str) in network:
                discovered_ips.add(ip_str)
        except ValueError:
            continue

    sorted_ips = sorted(discovered_ips, key=lambda x: ipaddress.ip_address(x))
    hostnames = await asyncio.gather(
        *(_reverse_dns(ip) for ip in sorted_ips),
        return_exceptions=True,
    )

    entries: list[ArpEntry] = []
    for ip_str, host in zip(sorted_ips, hostnames):
        entries.append(
            ArpEntry(
                ip=ip_str,
                mac=arp_map.get(ip_str),
                hostname=host if isinstance(host, str) else None,
            )
        )
    return entries
