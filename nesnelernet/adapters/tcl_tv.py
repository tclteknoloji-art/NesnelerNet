"""TCL Smart TV (Android TV / Google TV) sürücüsü.

Desteklenen kontroller:
- power_on: Wake-on-LAN ile TV'yi ağ üzerinden uyandırma
- tv_info: Google Cast / Eureka yerel API (port 8008) ile TV adı ve durum bilgisi
- launch_app / stop_app: DIAL (port 8008) üzerinden YouTube vb. uygulamaları açma/kapatma
- remote_key: ADB over Wi-Fi (port 5555) açıksa tam kumanda kontrolü
  (ses +/-, sessiz, güç, ana ekran, geri, yön tuşları, oynat/duraklat, kanal +/-)
"""

from __future__ import annotations

import asyncio
import shutil
from typing import Any

import httpx

from nesnelernet.adapters.base import DeviceAdapter
from nesnelernet.adapters.wol import ping_device, send_wol_packet
from nesnelernet.core.models import CommandResult, Device

ANDROID_KEYCODES: dict[str, str] = {
    "power": "KEYCODE_POWER",
    "sleep": "KEYCODE_SLEEP",
    "wakeup": "KEYCODE_WAKEUP",
    "volume_up": "KEYCODE_VOLUME_UP",
    "volume_down": "KEYCODE_VOLUME_DOWN",
    "mute": "KEYCODE_VOLUME_MUTE",
    "home": "KEYCODE_HOME",
    "back": "KEYCODE_BACK",
    "up": "KEYCODE_DPAD_UP",
    "down": "KEYCODE_DPAD_DOWN",
    "left": "KEYCODE_DPAD_LEFT",
    "right": "KEYCODE_DPAD_RIGHT",
    "ok": "KEYCODE_DPAD_CENTER",
    "play_pause": "KEYCODE_MEDIA_PLAY_PAUSE",
    "channel_up": "KEYCODE_CHANNEL_UP",
    "channel_down": "KEYCODE_CHANNEL_DOWN",
    "menu": "KEYCODE_MENU",
    "settings": "KEYCODE_SETTINGS",
}

DIAL_APPS: dict[str, str] = {
    "youtube": "YouTube",
    "netflix": "Netflix",
    "spotify": "Spotify",
    "prime": "AmazonInstantVideo",
}


async def _run_adb_key(ip: str, keycode: str, port: int = 5555) -> tuple[bool, str]:
    if not shutil.which("adb"):
        return (
            False,
            "Tam kumanda tuşları için laptopta 'adb' (Android Platform Tools) kurulu ve TV'de 'Ağ Hata Ayıklama (ADB)' açık olmalıdır.",
        )
    target = f"{ip}:{port}"
    try:
        conn = await asyncio.create_subprocess_exec(
            "adb",
            "connect",
            target,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(conn.communicate(), timeout=3.0)

        proc = await asyncio.create_subprocess_exec(
            "adb",
            "-s",
            target,
            "shell",
            "input",
            "keyevent",
            keycode,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=3.0)
        if proc.returncode == 0:
            return True, f"Kumanda tuşu gönderildi: {keycode}"
        err = stderr.decode("utf-8", errors="ignore").strip()
        return False, f"ADB kumanda hatası ({target}): {err or 'TV ekranında ADB iznini onaylayın.'}"
    except (OSError, asyncio.TimeoutError) as exc:
        return False, f"ADB bağlantı zaman aşımı: {exc}"


class TclTvAdapter(DeviceAdapter):
    name = "tcl_tv"
    description = "TCL Android TV / Google TV (Wake-on-LAN, Cast/DIAL uygulama başlatma, ADB kumanda)"
    supported_commands = ["ping", "power_on", "tv_info", "launch_app", "stop_app", "remote_key"]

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
                    f"TCL TV ({device.ip}) açık / erişilebilir ({latency_ms} ms)"
                    if ok
                    else f"TCL TV ({device.ip}) yanıt vermiyor (uyku modunda olabilir)"
                ),
                data={"reachable": ok, "latency_ms": latency_ms},
            )

        if command in ("power_on", "wake_on_lan"):
            if not device.mac:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message="TV'yi uyandırmak için MAC adresi gerekiyor.",
                )
            try:
                send_wol_packet(device.mac)
                return CommandResult(
                    success=True,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"TCL TV ({device.mac}) için Wake-on-LAN açma paketi gönderildi.",
                    data={"mac": device.mac},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"WoL hatası: {exc}",
                )

        if command == "tv_info":
            url = f"http://{device.ip}:8008/setup/eureka_info"
            try:
                async with httpx.AsyncClient(timeout=3.0) as client:
                    resp = await client.get(url)
                if resp.status_code == 200:
                    info = resp.json()
                    name = info.get("name") or device.display_name
                    version = info.get("cast_build_revision") or info.get("build_version") or "-"
                    return CommandResult(
                        success=True,
                        device_id=device.id,
                        adapter=self.name,
                        command=command,
                        message=f"TCL TV: {name} (Cast sürümü: {version})",
                        data={
                            "name": name,
                            "cast_version": version,
                            "ssid": info.get("ssid"),
                            "signal_level": info.get("signal_level"),
                        },
                    )
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"TV bilgi uç noktası HTTP {resp.status_code} döndü.",
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"TCL TV Cast servisine (8008) erişilemedi: {exc}",
                )

        if command == "launch_app":
            raw_app = str(params.get("app", "youtube")).lower()
            app_name = DIAL_APPS.get(raw_app, params.get("app", "YouTube"))
            url = f"http://{device.ip}:8008/apps/{app_name}"
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.post(url)
                ok = resp.status_code in (200, 201, 204)
                return CommandResult(
                    success=ok,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=(
                        f"TCL TV'de {app_name} başlatıldı."
                        if ok
                        else f"{app_name} başlatılamadı (HTTP {resp.status_code})"
                    ),
                    data={"app": app_name, "status_code": resp.status_code},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"DIAL uygulama başlatma hatası: {exc}",
                )

        if command == "stop_app":
            raw_app = str(params.get("app", "youtube")).lower()
            app_name = DIAL_APPS.get(raw_app, params.get("app", "YouTube"))
            url = f"http://{device.ip}:8008/apps/{app_name}"
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.delete(url)
                ok = resp.status_code in (200, 204)
                return CommandResult(
                    success=ok,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"{app_name} kapatma isteği gönderildi (HTTP {resp.status_code}).",
                    data={"app": app_name, "status_code": resp.status_code},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"Uygulama kapatma hatası: {exc}",
                )

        if command == "remote_key":
            key = str(params.get("key", "")).lower()
            keycode = ANDROID_KEYCODES.get(key)
            if not keycode:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"Bilinmeyen kumanda tuşu: {key}",
                )
            adb_port = int(device.adapter_config.get("adb_port") or 5555)
            ok, msg = await _run_adb_key(device.ip, keycode, port=adb_port)
            return CommandResult(
                success=ok,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=msg,
                data={"key": key, "keycode": keycode},
            )

        return CommandResult(
            success=False,
            device_id=device.id,
            adapter=self.name,
            command=command,
            message=f"Desteklenmeyen TCL TV komutu: {command}",
        )
