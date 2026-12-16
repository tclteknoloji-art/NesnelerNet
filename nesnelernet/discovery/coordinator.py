"""Tüm keşif motorlarını (ARP, mDNS, SSDP, Port) koordine eden ana servis."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from nesnelernet.core.event_bus import EventBus
from nesnelernet.core.models import (
    Device,
    DeviceCategory,
    DeviceStatus,
    DiscoveredService,
    NetworkInfo,
    ScanSummary,
    utc_now,
)
from nesnelernet.core.storage import DeviceStorage
from nesnelernet.discovery.arp_scanner import scan_subnet_arp
from nesnelernet.discovery.mdns_scanner import scan_mdns
from nesnelernet.discovery.network_info import get_network_info
from nesnelernet.discovery.oui import lookup_vendor, normalize_mac
from nesnelernet.discovery.port_probe import IOT_PORTS, classify_device, probe_device_ports
from nesnelernet.discovery.ssdp_scanner import scan_ssdp


def build_demo_devices() -> list[Device]:
    """Ev ağına geçmeden önce arayüzü ve kontrol akışını test etmek için demo cihazlar."""
    now = utc_now()
    return [
        Device(
            id="50:ff:20:aa:11:01",
            ip="192.168.1.1",
            mac="50:ff:20:aa:11:01",
            hostname="keenetic-modem.local",
            custom_name="Ana Modem (Keenetic)",
            room="Salon",
            vendor="Keenetic",
            category=DeviceCategory.ROUTER,
            status=DeviceStatus.ONLINE,
            is_gateway=True,
            open_ports=[80, 443],
            services=[
                DiscoveredService(
                    protocol="ssdp",
                    service_type="urn:schemas-upnp-org:device:InternetGatewayDevice:1",
                    name="Keenetic Router UPnP",
                )
            ],
            suggested_adapter="http_generic",
            adapter="http_generic",
            capabilities=["ping", "http_info"],
            state={"uptime": "14g 6s", "connected_clients": 6},
            first_seen=now,
            last_seen=now,
        ),
        Device(
            id="50:c7:bf:12:34:56",
            ip="192.168.1.24",
            mac="50:c7:bf:12:34:56",
            hostname="tapo-p110-salon",
            custom_name="Salon Akıllı Priz",
            room="Salon",
            vendor="TP-Link / Tapo",
            category=DeviceCategory.SMART_PLUG,
            status=DeviceStatus.ONLINE,
            open_ports=[80, 9999],
            services=[
                DiscoveredService(
                    protocol="mdns",
                    service_type="_http._tcp.local.",
                    port=80,
                    name="Tapo P110",
                )
            ],
            suggested_adapter="http_generic",
            adapter="http_generic",
            capabilities=["ping", "http_info", "power_toggle"],
            state={"power": "on", "watts": 42.3},
            first_seen=now,
            last_seen=now,
        ),
        Device(
            id="34:94:54:88:99:10",
            ip="192.168.1.31",
            mac="34:94:54:88:99:10",
            hostname="shelly-lamp-oda",
            custom_name="Çalışma Odası Lambası",
            room="Çalışma Odası",
            vendor="Shelly",
            category=DeviceCategory.SMART_LIGHT,
            status=DeviceStatus.ONLINE,
            open_ports=[80],
            services=[
                DiscoveredService(
                    protocol="mdns",
                    service_type="_shelly._tcp.local.",
                    port=80,
                    name="Shelly Bulb RGBW",
                )
            ],
            suggested_adapter="http_generic",
            adapter="http_generic",
            capabilities=["ping", "http_info", "power_toggle"],
            state={"power": "off", "brightness": 80},
            first_seen=now,
            last_seen=now,
        ),
        Device(
            id="24:0a:c4:77:21:09",
            ip="192.168.1.45",
            mac="24:0a:c4:77:21:09",
            hostname="esp32-balkon-sensor.local",
            custom_name="ESP32 Balkon Sensörü",
            room="Balkon",
            vendor="Espressif (ESP32/ESP8266)",
            category=DeviceCategory.IOT_MCU,
            status=DeviceStatus.ONLINE,
            open_ports=[80, 6053],
            services=[
                DiscoveredService(
                    protocol="mdns",
                    service_type="_esphomelib._tcp.local.",
                    port=6053,
                    name="esp32-balkon",
                )
            ],
            suggested_adapter="http_generic",
            adapter="http_generic",
            capabilities=["ping", "http_info", "power_toggle", "custom_http"],
            state={"temperature_c": 22.4, "humidity_pct": 54, "relay": "off"},
            first_seen=now,
            last_seen=now,
        ),
        Device(
            id="18:4f:32:33:44:55",
            ip="192.168.1.52",
            mac="18:4f:32:33:44:55",
            hostname="tcl-google-tv",
            custom_name="Salon TCL Smart TV",
            room="Salon",
            vendor="TCL Electronics",
            category=DeviceCategory.SMART_TV,
            status=DeviceStatus.ONLINE,
            open_ports=[5555, 6466, 8008],
            services=[
                DiscoveredService(
                    protocol="mdns",
                    service_type="_googlecast._tcp.local.",
                    port=8008,
                    name="TCL Google TV",
                )
            ],
            suggested_adapter="tcl_tv",
            adapter="tcl_tv",
            capabilities=["ping", "power_on", "tv_info", "launch_app", "remote_key"],
            state={"power": "on"},
            first_seen=now,
            last_seen=now,
        ),
        Device(
            id="14:eb:b6:55:66:77",
            ip="192.168.1.60",
            mac="14:eb:b6:55:66:77",
            hostname="tapo-c210-salon",
            custom_name="Tapo Kamera (Salon)",
            room="Salon",
            vendor="TP-Link / Tapo",
            category=DeviceCategory.CAMERA,
            status=DeviceStatus.ONLINE,
            open_ports=[554, 2020, 8800],
            services=[],
            suggested_adapter="tapo_camera",
            adapter="tapo_camera",
            capabilities=["ping", "camera_info", "rtsp_urls", "ptz_move", "snapshot"],
            state={"stream": "rtsp://192.168.1.60:554/stream1"},
            first_seen=now,
            last_seen=now,
        ),
    ]


class DiscoveryCoordinator:
    """ARP + mDNS + SSDP + Port taramasını paralel çalıştırıp sonuçları birleştirir."""

    def __init__(self, storage: DeviceStorage, event_bus: EventBus) -> None:
        self.storage = storage
        self.event_bus = event_bus
        self._scan_lock = asyncio.Lock()

    async def scan(
        self,
        *,
        subnet: str | None = None,
        active_sweep: bool = True,
        probe_ports: bool = True,
        demo: bool = False,
    ) -> tuple[list[Device], ScanSummary]:
        async with self._scan_lock:
            scan_id = uuid.uuid4().hex[:10]
            started_at = datetime.now(timezone.utc)
            net_info: NetworkInfo = get_network_info(subnet_override=subnet)

            await self.event_bus.publish(
                "scan.started",
                {
                    "scan_id": scan_id,
                    "subnet_cidr": net_info.subnet_cidr,
                    "demo": demo,
                },
            )

            if demo:
                await asyncio.sleep(0.4)
                devices = build_demo_devices()
                saved = [self.storage.upsert_device(d) for d in devices]
                self.storage.mark_missing_offline({d.id for d in saved})
                finished_at = datetime.now(timezone.utc)
                summary = ScanSummary(
                    scan_id=scan_id,
                    started_at=started_at,
                    finished_at=finished_at,
                    subnet_cidr="192.168.1.0/24 (Demo)",
                    device_count=len(saved),
                    online_count=len(saved),
                    demo_mode=True,
                )
                self.storage.record_scan(summary)
                await self.event_bus.publish(
                    "scan.completed",
                    {
                        "summary": summary.model_dump(mode="json"),
                        "devices": [d.model_dump(mode="json") for d in saved],
                    },
                )
                return saved, summary

            # 1. ARP/Ping, mDNS ve SSDP taramalarını paralel başlat
            await self.event_bus.publish(
                "scan.progress",
                {"scan_id": scan_id, "stage": "discovery", "message": "ARP, mDNS ve SSDP taraması çalışıyor..."},
            )
            arp_entries, mdns_map, ssdp_map = await asyncio.gather(
                scan_subnet_arp(net_info.subnet_cidr, active_sweep=active_sweep),
                scan_mdns(timeout_s=2.5),
                scan_ssdp(timeout_s=2.2),
            )

            # IP bazlı birleştirme
            ip_to_arp = {e.ip: e for e in arp_entries}
            all_ips: set[str] = set(ip_to_arp.keys()) | set(mdns_map.keys()) | set(ssdp_map.keys())
            if net_info.gateway_ip:
                all_ips.add(net_info.gateway_ip)

            # 2. Keşfedilen IP'lerde hızlı IoT port parmak izi
            port_map: dict[str, list[int]] = {}
            if probe_ports and all_ips:
                await self.event_bus.publish(
                    "scan.progress",
                    {
                        "scan_id": scan_id,
                        "stage": "fingerprint",
                        "message": f"{len(all_ips)} cihaz için servis ve port parmak izi çıkarılıyor...",
                    },
                )
                ip_list = sorted(all_ips)
                probed = await asyncio.gather(
                    *(probe_device_ports(ip) for ip in ip_list),
                    return_exceptions=True,
                )
                for ip, open_ports in zip(ip_list, probed):
                    port_map[ip] = open_ports if isinstance(open_ports, list) else []

            now = utc_now()
            saved_devices: list[Device] = []
            seen_ids: set[str] = set()

            for ip in sorted(all_ips):
                arp = ip_to_arp.get(ip)
                mac = normalize_mac(arp.mac) if arp and arp.mac else None
                device_id = mac if mac else f"ip:{ip}"
                seen_ids.add(device_id)

                hostname = arp.hostname if arp else None
                services: list[DiscoveredService] = []
                services.extend(mdns_map.get(ip, []))
                services.extend(ssdp_map.get(ip, []))

                open_ports = port_map.get(ip, [])
                for p in open_ports:
                    if p in IOT_PORTS:
                        services.append(
                            DiscoveredService(
                                protocol="tcp",
                                service_type=IOT_PORTS[p],
                                port=p,
                                name=f"TCP/{p} ({IOT_PORTS[p]})",
                            )
                        )

                vendor = lookup_vendor(mac)
                is_gateway = bool(net_info.gateway_ip and ip == net_info.gateway_ip)
                category, suggested_adapter, capabilities = classify_device(
                    is_gateway=is_gateway,
                    vendor=vendor,
                    hostname=hostname,
                    open_ports=open_ports,
                    services=services,
                )

                device = Device(
                    id=device_id,
                    ip=ip,
                    mac=mac,
                    hostname=hostname,
                    vendor=vendor,
                    category=category,
                    status=DeviceStatus.ONLINE,
                    is_gateway=is_gateway,
                    open_ports=open_ports,
                    services=services,
                    suggested_adapter=suggested_adapter,
                    adapter=suggested_adapter,
                    capabilities=capabilities,
                    first_seen=now,
                    last_seen=now,
                )
                saved = self.storage.upsert_device(device)
                saved_devices.append(saved)

            self.storage.mark_missing_offline(seen_ids)
            all_devices = self.storage.list_devices()
            online_count = sum(1 for d in all_devices if d.status == DeviceStatus.ONLINE)

            finished_at = datetime.now(timezone.utc)
            summary = ScanSummary(
                scan_id=scan_id,
                started_at=started_at,
                finished_at=finished_at,
                subnet_cidr=net_info.subnet_cidr,
                device_count=len(all_devices),
                online_count=online_count,
                demo_mode=False,
            )
            self.storage.record_scan(summary)
            await self.event_bus.publish(
                "scan.completed",
                {
                    "summary": summary.model_dump(mode="json"),
                    "devices": [d.model_dump(mode="json") for d in all_devices],
                },
            )
            return all_devices, summary
