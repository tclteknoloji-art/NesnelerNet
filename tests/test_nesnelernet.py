"""NesnelerNet birim ve entegrasyon testleri."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from nesnelernet.api.app import create_app
from nesnelernet.core.models import DeviceCategory, DiscoveredService
from nesnelernet.core.storage import DeviceStorage
from nesnelernet.discovery.oui import lookup_vendor, normalize_mac
from nesnelernet.discovery.port_probe import classify_device


def test_mac_normalization_and_vendor_lookup() -> None:
    assert normalize_mac("24-0A-C4-11-22-33") == "24:0a:c4:11:22:33"
    assert normalize_mac("invalid") is None
    assert lookup_vendor("24:0a:c4:aa:bb:cc") == "Espressif (ESP32/ESP8266)"
    assert lookup_vendor("50:FF:20:01:02:03") == "Keenetic"
    assert lookup_vendor("02:00:00:00:00:01") is None


def test_device_classification() -> None:
    cat, adapter, caps = classify_device(
        is_gateway=True,
        vendor="Zyxel",
        hostname="modem",
        open_ports=[80, 443],
        services=[],
    )
    assert cat == DeviceCategory.ROUTER
    assert adapter == "http_generic"
    assert "http_info" in caps

    cat2, adapter2, _ = classify_device(
        is_gateway=False,
        vendor="Espressif (ESP32/ESP8266)",
        hostname="esp32-salon",
        open_ports=[80, 6053],
        services=[DiscoveredService(protocol="mdns", service_type="_esphomelib._tcp.local.")],
    )
    assert cat2 == DeviceCategory.IOT_MCU
    assert adapter2 == "http_generic"

    cat3, adapter3, _ = classify_device(
        is_gateway=False,
        vendor="TCL Electronics",
        hostname="tcl-tv",
        open_ports=[6466, 8008],
        services=[],
    )
    assert cat3 == DeviceCategory.SMART_TV
    assert adapter3 == "tcl_tv"

    cat4, adapter4, _ = classify_device(
        is_gateway=False,
        vendor="TP-Link / Tapo",
        hostname="tapo-c210",
        open_ports=[554, 2020],
        services=[],
    )
    assert cat4 == DeviceCategory.CAMERA
    assert adapter4 == "tapo_camera"


def test_api_demo_scan_update_and_storage(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    app = create_app(db_path=db_file)
    client = TestClient(app)

    # Sağlık ve ağ bilgisi
    assert client.get("/api/health").status_code == 200
    net_resp = client.get("/api/network")
    assert net_resp.status_code == 200
    assert "subnet_cidr" in net_resp.json()

    # Demo tarama
    scan_resp = client.post("/api/scan", json={"demo": True})
    assert scan_resp.status_code == 200
    payload = scan_resp.json()
    assert payload["summary"]["demo_mode"] is True
    assert payload["summary"]["device_count"] >= 5

    # Cihaz listesi ve güncelleme
    devices = client.get("/api/devices").json()
    target_id = devices[0]["id"]
    patch_resp = client.patch(
        f"/api/devices/{target_id}",
        json={"custom_name": "Ev Ana Modemi", "room": "Hol"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["custom_name"] == "Ev Ana Modemi"
    assert patch_resp.json()["room"] == "Hol"

    # Yeniden demo tarama yapıldığında kullanıcı özelleştirmesi korunmalı
    client.post("/api/scan", json={"demo": True})
    storage = DeviceStorage(db_file)
    saved = storage.get_device(target_id)
    assert saved is not None
    assert saved.custom_name == "Ev Ana Modemi"
    assert saved.room == "Hol"

    # Web paneli ve PWA dosyaları dönmeli
    html_resp = client.get("/")
    assert html_resp.status_code == 200
    assert "NesnelerNet" in html_resp.text
    assert client.get("/manifest.json").status_code == 200
    assert client.get("/icon.svg").status_code == 200

    # Adaptörler listelenmeli (Tapo Kamera ve TCL TV dahil)
    adapters = client.get("/api/adapters").json()
    names = {a["name"] for a in adapters}
    assert {"tapo_camera", "tcl_tv", "http_generic", "wol", "mqtt"}.issubset(names)

    # Tapo kamera RTSP URL komutu
    cam = next(d for d in devices if d["adapter"] == "tapo_camera")
    rtsp_resp = client.post(
        f"/api/devices/{cam['id']}/command",
        json={"command": "rtsp_urls", "adapter": "tapo_camera"},
    )
    assert rtsp_resp.status_code == 200
    assert rtsp_resp.json()["success"] is True
    assert "rtsp://" in rtsp_resp.json()["data"]["hd_masked"]
