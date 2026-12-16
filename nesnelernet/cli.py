"""NesnelerNet komut satırı arayüzü (CLI)."""

from __future__ import annotations

import argparse
import asyncio

import uvicorn
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from nesnelernet import __version__
from nesnelernet.api.app import create_app
from nesnelernet.core.event_bus import EventBus
from nesnelernet.core.storage import DeviceStorage
from nesnelernet.discovery.coordinator import DiscoveryCoordinator
from nesnelernet.discovery.network_info import get_network_info

console = Console()


def _cmd_info(args: argparse.Namespace) -> None:
    info = get_network_info(subnet_override=args.subnet)
    body = (
        f"[bold cyan]Yerel IP:[/] {info.local_ip}\n"
        f"[bold cyan]Modem (Gateway):[/] {info.gateway_ip or 'Tespit edilemedi'}\n"
        f"[bold cyan]Alt Ağ (CIDR):[/] {info.subnet_cidr}\n"
        f"[bold cyan]Arayüz:[/] {info.interface or '-'}\n"
        f"[bold cyan]Makine / Sistem:[/] {info.hostname} ({info.platform})"
    )
    console.print(Panel(body, title="NesnelerNet — Yerel Ağ Bilgisi", border_style="cyan"))


async def _run_scan(args: argparse.Namespace) -> None:
    storage = DeviceStorage(db_path=args.db)
    event_bus = EventBus()
    coordinator = DiscoveryCoordinator(storage=storage, event_bus=event_bus)

    with console.status("[bold green]Ev ağı taranıyor (ARP + mDNS + SSDP + Port parmak izi)..."):
        devices, summary = await coordinator.scan(
            subnet=args.subnet,
            active_sweep=not args.passive,
            probe_ports=not args.no_ports,
            demo=args.demo,
        )

    table = Table(
        title=f"Tespit Edilen Cihazlar ({summary.online_count}/{summary.device_count} çevrimiçi — {summary.subnet_cidr})",
        show_lines=False,
    )
    table.add_column("IP", style="cyan", no_wrap=True)
    table.add_column("MAC", style="dim", no_wrap=True)
    table.add_column("Ad / Üretici", style="bold")
    table.add_column("Kategori", style="magenta")
    table.add_column("Açık Portlar", style="green")
    table.add_column("Önerilen Sürücü", style="yellow")

    for d in devices:
        label = d.display_name
        if d.is_gateway:
            label = f"[bold yellow]★ {label} (Modem)[/]"
        elif d.vendor and d.vendor not in label:
            label = f"{label} ({d.vendor})"
        ports_str = ", ".join(str(p) for p in d.open_ports) if d.open_ports else "-"
        table.add_row(
            d.ip,
            d.mac or "-",
            label,
            d.category.value,
            ports_str,
            d.adapter or d.suggested_adapter or "-",
        )

    console.print(table)


def _cmd_serve(args: argparse.Namespace) -> None:
    net_info = get_network_info()
    phone_url = f"http://{net_info.local_ip}:{args.port}"
    console.print(
        Panel(
            f"[bold green]NesnelerNet v{__version__}[/] başlatılıyor...\n"
            f"Bu Bilgisayardan: [bold cyan]http://localhost:{args.port}[/]\n"
            f"Telefondan (Aynı Wi-Fi): [bold yellow]{phone_url}[/]\n"
            f"API Dokümantasyonu: [bold cyan]{phone_url}/docs[/]",
            border_style="green",
        )
    )
    application = create_app(db_path=args.db)
    uvicorn.run(application, host=args.host, port=args.port)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nesnelernet",
        description="NesnelerNet — Yerel Ağ Keşif ve IoT Yönetim Merkezi",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    p_info = subparsers.add_parser("info", help="Yerel ağ ve modem bilgilerini göster")
    p_info.add_argument("--subnet", default=None, help="Özel alt ağ CIDR (örn. 192.168.1.0/24)")
    p_info.set_defaults(func=_cmd_info)

    p_scan = subparsers.add_parser("scan", help="Ev ağındaki cihazları tara ve listele")
    p_scan.add_argument("--subnet", default=None, help="Özel alt ağ CIDR (örn. 192.168.1.0/24)")
    p_scan.add_argument("--passive", action="store_true", help="Ping taraması yapmadan sadece ARP/mDNS/SSDP oku")
    p_scan.add_argument("--no-ports", action="store_true", help="IoT port taramasını atla")
    p_scan.add_argument("--demo", action="store_true", help="Örnek ev ağı cihazlarıyla demo tarama yap")
    p_scan.add_argument("--db", default="nesnelernet.db", help="SQLite veritabanı yolu")
    p_scan.set_defaults(func=lambda a: asyncio.run(_run_scan(a)))

    p_serve = subparsers.add_parser("serve", help="Web kontrol paneli ve REST/WebSocket sunucusunu başlat")
    p_serve.add_argument("--host", default="0.0.0.0", help="Dinlenecek IP (varsayılan: 0.0.0.0)")
    p_serve.add_argument("--port", type=int, default=8080, help="Port numarası (varsayılan: 8080)")
    p_serve.add_argument("--db", default="nesnelernet.db", help="SQLite veritabanı yolu")
    p_serve.set_defaults(func=_cmd_serve)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
