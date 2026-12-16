"""Yerel ağ arayüzü, IP, ağ geçidi (modem) ve alt ağ (CIDR) tespiti."""

from __future__ import annotations

import ipaddress
import platform
import re
import socket
import subprocess

from nesnelernet.core.models import NetworkInfo


def _detect_local_ip() -> str:
    """Dışarıya paket göndermeden aktif yerel ağ IP adresini tespit eder."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("1.1.1.1", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def _detect_gateway_and_interface() -> tuple[str | None, str | None]:
    """Linux, macOS ve Windows üzerinde varsayılan ağ geçidini (modem IP) bulur."""
    system = platform.system().lower()
    try:
        if system == "linux":
            out = subprocess.check_output(
                ["ip", "route", "show", "default"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            match = re.search(r"default via (\d+\.\d+\.\d+\.\d+)(?: dev (\S+))?", out)
            if match:
                return match.group(1), match.group(2)
        elif system == "darwin":
            out = subprocess.check_output(
                ["route", "-n", "get", "default"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            gw = re.search(r"gateway:\s*(\d+\.\d+\.\d+\.\d+)", out)
            iface = re.search(r"interface:\s*(\S+)", out)
            return (
                gw.group(1) if gw else None,
                iface.group(1) if iface else None,
            )
        elif system == "windows":
            out = subprocess.check_output(
                ["route", "print", "0.0.0.0"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            match = re.search(
                r"0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)", out
            )
            if match:
                return match.group(1), None
    except (OSError, subprocess.SubprocessError):
        pass
    return None, None


def get_network_info(subnet_override: str | None = None) -> NetworkInfo:
    """Aktif yerel ağ bilgilerini döndürür."""
    local_ip = _detect_local_ip()
    gateway_ip, interface = _detect_gateway_and_interface()

    if subnet_override:
        network = ipaddress.ip_network(subnet_override, strict=False)
        subnet_cidr = str(network)
    else:
        base_ip = gateway_ip or local_ip
        network = ipaddress.ip_network(f"{base_ip}/24", strict=False)
        subnet_cidr = str(network)

    return NetworkInfo(
        local_ip=local_ip,
        gateway_ip=gateway_ip,
        subnet_cidr=subnet_cidr,
        interface=interface,
        hostname=socket.gethostname(),
        platform=platform.system(),
    )
