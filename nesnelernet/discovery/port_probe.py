"""Akıllı cihaz port parmak izi ve kategori / adaptör sınıflandırıcı."""

from __future__ import annotations

import asyncio

from nesnelernet.core.models import DeviceCategory, DiscoveredService

# Yaygın IoT ve ağ servis portları
IOT_PORTS: dict[int, str] = {
    22: "ssh",
    80: "http",
    443: "https",
    554: "rtsp-camera",
    1883: "mqtt",
    2020: "onvif-camera",
    5000: "upnp/synology",
    5555: "android-tv-adb",
    6053: "esphome-api",
    6466: "android-tv-remote",
    6668: "tuya-local",
    8008: "chromecast",
    8080: "http-alt",
    8123: "home-assistant",
    8800: "tapo-camera-api",
    8883: "mqtt-tls",
    9999: "tp-link-kasa",
    55443: "yeelight",
}


async def _check_port(ip: str, port: int, timeout_s: float = 0.35) -> int | None:
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(ip, port),
            timeout=timeout_s,
        )
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return port
    except (OSError, asyncio.TimeoutError):
        return None


async def probe_device_ports(
    ip: str,
    ports: list[int] | None = None,
    timeout_s: float = 0.35,
) -> list[int]:
    """Bir IP adresindeki yaygın IoT/yönetim portlarını paralel tarar."""
    target_ports = ports or list(IOT_PORTS.keys())
    results = await asyncio.gather(
        *(_check_port(ip, p, timeout_s) for p in target_ports),
        return_exceptions=True,
    )
    return sorted(p for p in results if isinstance(p, int))


def classify_device(
    *,
    is_gateway: bool,
    vendor: str | None,
    hostname: str | None,
    open_ports: list[int],
    services: list[DiscoveredService],
) -> tuple[DeviceCategory, str | None, list[str]]:
    """Cihazı kategorize eder, önerilen adaptörü ve yetenekleri belirler."""
    v = (vendor or "").lower()
    h = (hostname or "").lower()
    svc_blob = " ".join(
        f"{s.service_type} {s.name or ''} {s.metadata}".lower() for s in services
    )
    ports = set(open_ports)

    if is_gateway or "internetgatewaydevice" in svc_blob:
        caps = ["ping", "http_info"] if (80 in ports or 443 in ports) else ["ping"]
        return DeviceCategory.ROUTER, "http_generic", caps

    # TP-Link Tapo Kameralar (RTSP 554 + ONVIF 2020 veya Tapo 8800 / vendor Tapo)
    if (2020 in ports or 8800 in ports) or (
        554 in ports and ("tapo" in v or "tp-link" in v or "tapo" in h)
    ):
        return (
            DeviceCategory.CAMERA,
            "tapo_camera",
            ["ping", "camera_info", "rtsp_urls", "ptz_move", "snapshot"],
        )

    if 554 in ports or any(k in v for k in ("hikvision", "dahua", "reolink")):
        return DeviceCategory.CAMERA, "tapo_camera", ["ping", "camera_info", "rtsp_urls", "snapshot"]

    if 6053 in ports or "_esphomelib" in svc_blob or "espressif" in v or "esp32" in h or "esp8266" in h:
        adapter = "mqtt" if (1883 in ports or "_mqtt" in svc_blob) else "http_generic"
        return DeviceCategory.IOT_MCU, adapter, ["ping", "http_info", "power_toggle", "custom_http"]

    if "_wled" in svc_blob or "hue" in v or "_hue" in svc_blob or 55443 in ports:
        return DeviceCategory.SMART_LIGHT, "http_generic", ["ping", "http_info", "power_toggle"]

    if (
        6668 in ports
        or 9999 in ports
        or "tuya" in v
        or "tapo" in v
        or "shelly" in v
        or "_shelly" in svc_blob
    ):
        return DeviceCategory.SMART_PLUG, "http_generic", ["ping", "http_info", "power_toggle"]

    # TCL / Android TV / Google TV
    if (
        "tcl" in v
        or "tcl" in h
        or "tcl" in svc_blob
        or 6466 in ports
        or 5555 in ports
        or "_androidtvremote" in svc_blob
    ):
        return (
            DeviceCategory.SMART_TV,
            "tcl_tv",
            ["ping", "power_on", "tv_info", "launch_app", "remote_key"],
        )

    if (
        8008 in ports
        or "_googlecast" in svc_blob
        or "_airplay" in svc_blob
        or "mediarenderer" in svc_blob
        or any(k in v for k in ("samsung", "lg electronics", "google / chromecast"))
    ):
        return DeviceCategory.SMART_TV, "tcl_tv", ["ping", "power_on", "tv_info", "launch_app"]

    if "roborock" in v or "xiaomi" in v or "_miio" in svc_blob:
        return DeviceCategory.SMART_APPLIANCE, "http_generic", ["ping", "http_info"]

    if "apple" in v and ("iphone" in h or "ipad" in h):
        return DeviceCategory.MOBILE, "wol", ["ping"]

    if "raspberry pi" in v or 22 in ports:
        return DeviceCategory.COMPUTER, "wol", ["ping", "wake_on_lan", "http_info"]

    if 80 in ports or 443 in ports or 8080 in ports:
        return DeviceCategory.UNKNOWN, "http_generic", ["ping", "http_info"]

    return DeviceCategory.UNKNOWN, "wol", ["ping", "wake_on_lan"]
