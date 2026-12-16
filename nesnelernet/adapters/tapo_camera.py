"""TP-Link Tapo Kamera sürücüsü (RTSP + ONVIF PTZ + Canlı Kare/Snapshot).

Tapo mobil uygulamasında:
Kamera Ayarları -> Gelişmiş Ayarlar -> Kamera Hesabı (Camera Account)
bölümünden oluşturduğunuz kullanıcı adı ve şifreyi cihaz ayarlarına girmeniz yeterlidir.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import re
import shutil
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import httpx

from nesnelernet.adapters.base import DeviceAdapter
from nesnelernet.adapters.wol import ping_device
from nesnelernet.core.models import CommandResult, Device


def _ws_security_header(username: str, password: str) -> str:
    """ONVIF WS-Security UsernameToken PasswordDigest SOAP başlığı oluşturur."""
    nonce_bytes = os.urandom(16)
    nonce_b64 = base64.b64encode(nonce_bytes).decode("ascii")
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest_raw = hashlib.sha1(
        nonce_bytes + created.encode("utf-8") + password.encode("utf-8")
    ).digest()
    digest_b64 = base64.b64encode(digest_raw).decode("ascii")
    return (
        "<s:Header>"
        '<Security s:mustUnderstand="1" xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd">'
        "<UsernameToken>"
        f"<Username>{username}</Username>"
        '<Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">'
        f"{digest_b64}</Password>"
        '<Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">'
        f"{nonce_b64}</Nonce>"
        '<Created xmlns="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">'
        f"{created}</Created>"
        "</UsernameToken>"
        "</Security>"
        "</s:Header>"
    )


def _soap_envelope(body_xml: str, username: str | None = None, password: str | None = None) -> str:
    header = _ws_security_header(username, password) if (username and password) else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">'
        f"{header}"
        f"<s:Body>{body_xml}</s:Body>"
        "</s:Envelope>"
    )


def _extract_xml_tag(xml_text: str, tag: str) -> str | None:
    match = re.search(rf"<(?:\w+:)?{tag}[^>]*>(.*?)</(?:\w+:)?{tag}>", xml_text, re.DOTALL)
    return match.group(1).strip() if match else None


def build_rtsp_urls(ip: str, username: str | None, password: str | None, port: int = 554) -> dict[str, str]:
    """Tapo HD (stream1) ve SD (stream2) RTSP yayın adreslerini oluşturur."""
    if username and password:
        u = quote(username, safe="")
        p = quote(password, safe="")
        auth = f"{u}:{p}@"
    else:
        auth = ""
    return {
        "hd": f"rtsp://{auth}{ip}:{port}/stream1",
        "sd": f"rtsp://{auth}{ip}:{port}/stream2",
        "hd_masked": f"rtsp://{'***:***@' if auth else ''}{ip}:{port}/stream1",
        "sd_masked": f"rtsp://{'***:***@' if auth else ''}{ip}:{port}/stream2",
    }


async def capture_rtsp_snapshot(rtsp_url: str, timeout_s: float = 6.0) -> bytes | None:
    """ffmpeg kuruluysa RTSP akışından tek bir JPEG kare yakalar."""
    if not shutil.which("ffmpeg"):
        return None
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-y",
        "-rtsp_transport",
        "tcp",
        "-i",
        rtsp_url,
        "-frames:v",
        "1",
        "-f",
        "image2pipe",
        "-vcodec",
        "mjpeg",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        return None
    return stdout if (proc.returncode == 0 and stdout) else None


class TapoCameraAdapter(DeviceAdapter):
    name = "tapo_camera"
    description = "TP-Link Tapo Kameralar (ONVIF PTZ yön kontrolü, RTSP canlı yayın, snapshot)"
    supported_commands = ["ping", "camera_info", "rtsp_urls", "ptz_move", "snapshot"]

    async def execute(
        self,
        device: Device,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        params = params or {}
        username = params.get("username") or device.adapter_config.get("username")
        password = params.get("password") or device.adapter_config.get("password")
        onvif_port = int(device.adapter_config.get("onvif_port") or 2020)
        rtsp_port = int(device.adapter_config.get("rtsp_port") or 554)

        if command == "ping":
            ok, latency_ms = await ping_device(device.ip)
            return CommandResult(
                success=ok,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=(
                    f"Tapo kamera ({device.ip}) erişilebilir ({latency_ms} ms)"
                    if ok
                    else f"Tapo kamera ({device.ip}) yanıt vermedi"
                ),
                data={"reachable": ok, "latency_ms": latency_ms},
            )

        if command == "rtsp_urls":
            urls = build_rtsp_urls(device.ip, username, password, port=rtsp_port)
            has_auth = bool(username and password)
            return CommandResult(
                success=True,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=(
                    f"RTSP HD: {urls['hd_masked']} (VLC / ffmpeg ile açabilirsiniz)"
                    if has_auth
                    else f"RTSP hazır: {urls['hd_masked']} — Kamera Hesabı (kullanıcı adı/şifre) girmeniz gerekiyor."
                ),
                data={
                    "hd_masked": urls["hd_masked"],
                    "sd_masked": urls["sd_masked"],
                    "has_credentials": has_auth,
                    "onvif_endpoint": f"http://{device.ip}:{onvif_port}/onvif/device_service",
                },
            )

        if command == "camera_info":
            if not (username and password):
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message="ONVIF bilgisi için Düzenle menüsünden Tapo Kamera Hesabı (kullanıcı adı ve şifre) girin.",
                )
            url = f"http://{device.ip}:{onvif_port}/onvif/device_service"
            body = '<GetDeviceInformation xmlns="http://www.onvif.org/ver10/device/wsdl"/>'
            envelope = _soap_envelope(body, username, password)
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.post(
                        url,
                        content=envelope.encode("utf-8"),
                        headers={"Content-Type": "application/soap+xml; charset=utf-8"},
                    )
                if resp.status_code != 200:
                    return CommandResult(
                        success=False,
                        device_id=device.id,
                        adapter=self.name,
                        command=command,
                        message=f"ONVIF yanıt hatası (HTTP {resp.status_code}). Kamera hesabı bilgilerini kontrol edin.",
                    )
                manufacturer = _extract_xml_tag(resp.text, "Manufacturer") or "TP-Link"
                model = _extract_xml_tag(resp.text, "Model") or "Tapo"
                firmware = _extract_xml_tag(resp.text, "FirmwareVersion") or "-"
                serial = _extract_xml_tag(resp.text, "SerialNumber") or "-"
                return CommandResult(
                    success=True,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"{manufacturer} {model} (FW: {firmware})",
                    data={
                        "manufacturer": manufacturer,
                        "model": model,
                        "firmware": firmware,
                        "serial": serial,
                    },
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"ONVIF bağlantı hatası ({url}): {exc}",
                )

        if command == "ptz_move":
            if not (username and password):
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message="PTZ hareketi için Düzenle menüsünden Tapo Kamera Hesabı (kullanıcı adı/şifre) girin.",
                )
            direction = str(params.get("direction", "right")).lower()
            step = float(params.get("step", 0.2))
            profile_token = str(device.adapter_config.get("profile_token") or "profile_1")
            vectors = {
                "left": (-step, 0.0),
                "right": (step, 0.0),
                "up": (0.0, step),
                "down": (0.0, -step),
            }
            if direction not in vectors:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"Geçersiz PTZ yönü: {direction} (left/right/up/down kullanın)",
                )
            x, y = vectors[direction]
            url = f"http://{device.ip}:{onvif_port}/onvif/ptz_service"
            body = (
                '<RelativeMove xmlns="http://www.onvif.org/ver20/ptz/wsdl">'
                f"<ProfileToken>{profile_token}</ProfileToken>"
                "<Translation>"
                f'<PanTilt x="{x}" y="{y}" xmlns="http://www.onvif.org/ver10/schema"/>'
                "</Translation>"
                "</RelativeMove>"
            )
            envelope = _soap_envelope(body, username, password)
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    resp = await client.post(
                        url,
                        content=envelope.encode("utf-8"),
                        headers={"Content-Type": "application/soap+xml; charset=utf-8"},
                    )
                ok = 200 <= resp.status_code < 300
                return CommandResult(
                    success=ok,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=(
                        f"Kamera '{direction}' yönüne hareket ettirildi."
                        if ok
                        else f"ONVIF PTZ hatası (HTTP {resp.status_code})"
                    ),
                    data={"direction": direction, "status_code": resp.status_code},
                )
            except Exception as exc:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message=f"ONVIF PTZ bağlantı hatası: {exc}",
                )

        if command == "snapshot":
            urls = build_rtsp_urls(device.ip, username, password, port=rtsp_port)
            stream_key = "sd" if params.get("quality") == "sd" else "hd"
            if not shutil.which("ffmpeg"):
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message="Canlı kare almak için laptopta 'ffmpeg' kurulu olmalıdır (winget install Gyan.FFmpeg).",
                    data={"rtsp_masked": urls[f"{stream_key}_masked"]},
                )
            frame = await capture_rtsp_snapshot(urls[stream_key])
            if not frame:
                return CommandResult(
                    success=False,
                    device_id=device.id,
                    adapter=self.name,
                    command=command,
                    message="RTSP akışından kare alınamadı. Kamera hesabı bilgilerini ve bağlantıyı kontrol edin.",
                )
            b64 = base64.b64encode(frame).decode("ascii")
            return CommandResult(
                success=True,
                device_id=device.id,
                adapter=self.name,
                command=command,
                message=f"Canlı kare alındı ({len(frame)} bayt)",
                data={"image_base64": b64, "content_type": "image/jpeg"},
            )

        return CommandResult(
            success=False,
            device_id=device.id,
            adapter=self.name,
            command=command,
            message=f"Desteklenmeyen Tapo kamera komutu: {command}",
        )
