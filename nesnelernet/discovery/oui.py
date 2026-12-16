"""MAC adresi OUI (ilk 3 bayt) üretici veritabanı.

Türkiye'de ve dünyada en yaygın modem, router ve akıllı ev (IoT) cihaz
üreticilerinin OUI öneklerini içerir.
"""

from __future__ import annotations

OUI_VENDORS: dict[str, str] = {
    # Espressif (ESP8266 / ESP32)
    "24:0A:C4": "Espressif (ESP32/ESP8266)",
    "30:AE:A4": "Espressif (ESP32/ESP8266)",
    "3C:71:BF": "Espressif (ESP32/ESP8266)",
    "84:CC:A8": "Espressif (ESP32/ESP8266)",
    "A4:CF:12": "Espressif (ESP32/ESP8266)",
    "B4:E6:2D": "Espressif (ESP32/ESP8266)",
    "C8:C9:A3": "Espressif (ESP32/ESP8266)",
    "DC:4F:22": "Espressif (ESP32/ESP8266)",
    "EC:FA:BC": "Espressif (ESP32/ESP8266)",
    # TP-Link / Tapo / Kasa
    "14:EB:B6": "TP-Link / Tapo",
    "50:C7:BF": "TP-Link / Tapo",
    "60:32:B1": "TP-Link / Tapo",
    "98:DA:C4": "TP-Link / Tapo",
    "B0:95:75": "TP-Link / Tapo",
    "C0:06:C3": "TP-Link / Tapo",
    "D8:0D:17": "TP-Link / Tapo",
    # Tuya Smart
    "10:D5:61": "Tuya Smart",
    "18:69:D8": "Tuya Smart",
    "50:8A:06": "Tuya Smart",
    "70:89:76": "Tuya Smart",
    "D8:1F:12": "Tuya Smart",
    # Xiaomi / Aqara / Roborock
    "04:CF:8C": "Xiaomi / Aqara",
    "28:6C:07": "Xiaomi",
    "34:CE:00": "Xiaomi",
    "54:48:E6": "Xiaomi",
    "64:09:80": "Xiaomi",
    "78:11:DC": "Xiaomi",
    "7C:49:EB": "Xiaomi",
    "B0:4A:39": "Roborock",
    # Philips Hue / Signify
    "00:17:88": "Philips Hue (Signify)",
    "EC:B5:FA": "Philips Hue (Signify)",
    # Shelly / Allterco
    "34:94:54": "Shelly",
    "E8:DB:84": "Shelly",
    # Raspberry Pi
    "B8:27:EB": "Raspberry Pi",
    "DC:A6:32": "Raspberry Pi",
    "E4:5F:01": "Raspberry Pi",
    "2C:CF:67": "Raspberry Pi",
    # Modems & Routers (Zyxel, Huawei, ZTE, Keenetic, Asus, AirTies, Sagemcom)
    "00:19:CB": "Zyxel",
    "4C:9E:FF": "Zyxel",
    "B8:EC:A3": "Zyxel",
    "00:E0:FC": "Huawei",
    "28:31:52": "Huawei",
    "48:46:FB": "Huawei",
    "70:8C:B6": "Huawei",
    "2C:26:C5": "ZTE",
    "78:96:82": "ZTE",
    "D4:72:26": "ZTE",
    "50:FF:20": "Keenetic",
    "E4:18:6B": "Keenetic",
    "04:D4:C4": "ASUS",
    "2C:FD:A1": "ASUS",
    "00:1C:A8": "AirTies",
    "88:41:FC": "AirTies",
    "E8:AD:A6": "Sagemcom",
    # Smart TVs & Media (Samsung, LG, Google, Apple, Sony)
    "00:12:FB": "Samsung",
    "50:85:69": "Samsung",
    "8C:79:F5": "Samsung",
    "CC:6E:A4": "Samsung",
    "00:E0:91": "LG Electronics",
    "34:4D:F7": "LG Electronics",
    "78:5D:C8": "LG Electronics",
    "A8:23:FE": "LG Electronics",
    "54:60:09": "Google / Chromecast",
    "F4:F5:D8": "Google / Nest",
    "00:1C:B3": "Apple",
    "3C:15:C2": "Apple",
    "A4:83:E7": "Apple",
    "F0:18:98": "Apple",
    # TCL Smart TV (TCL / TTE Technology)
    "00:1D:C9": "TCL Electronics",
    "18:4F:32": "TCL Electronics",
    "24:62:78": "TCL Electronics",
    "38:A4:ED": "TCL Electronics",
    "4C:17:44": "TCL Electronics",
    "68:9E:19": "TCL Electronics",
    "74:3E:2B": "TCL Electronics",
    "88:E7:12": "TCL Electronics",
    "A8:82:00": "TCL Electronics",
    "C8:16:BD": "TCL Electronics",
    "D4:3A:2C": "TCL Electronics",
    # Cameras (Hikvision, Dahua, Reolink)
    "28:57:BE": "Hikvision",
    "44:19:B6": "Hikvision",
    "C0:56:E3": "Hikvision",
    "3C:EF:8C": "Dahua",
    "EC:71:DB": "Reolink",
}


def normalize_mac(mac: str | None) -> str | None:
    """MAC adresini standart 'aa:bb:cc:dd:ee:ff' formatına çevirir."""
    if not mac:
        return None
    cleaned = mac.strip().lower().replace("-", ":")
    parts = cleaned.split(":")
    if len(parts) != 6:
        return None
    try:
        return ":".join(f"{int(p, 16):02x}" for p in parts)
    except ValueError:
        return None


def lookup_vendor(mac: str | None) -> str | None:
    """MAC adresinden üretici adını döndürür."""
    norm = normalize_mac(mac)
    if not norm:
        return None
    prefix = norm[:8].upper()
    return OUI_VENDORS.get(prefix)
