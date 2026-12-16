# NesnelerNet

**NesnelerNet**, ev ağınızdaki modemi ve modeme bağlı tüm akıllı/IoT cihazları tespit eden, sınıflandıran ve modüler sürücü (adapter) mimarisiyle yönetmenizi sağlayan açık ve genişletilebilir bir IoT merkezidir.

## Mimari

```text
nesnelernet/
├── core/
│   ├── models.py        # Birleşik Device, Service, Command Pydantic v2 modelleri
│   ├── storage.py       # SQLite kalıcı cihaz, oda, tarama ve komut geçmişi
│   └── event_bus.py     # Gerçek zamanlı WebSocket olay otobüsü
├── discovery/
│   ├── network_info.py  # Yerel IP, modem (gateway) ve alt ağ (CIDR) tespiti
│   ├── arp_scanner.py   # Asenkron ping + ARP tablosu + ters DNS tarayıcı
│   ├── mdns_scanner.py  # mDNS / Bonjour (HomeKit, Cast, ESPHome, Hue, Shelly, Matter)
│   ├── ssdp_scanner.py  # UPnP / SSDP (Modem, Smart TV, Medya, Kamera)
│   ├── port_probe.py    # IoT port parmak izi ve otomatik cihaz sınıflandırıcı
│   ├── oui.py           # MAC adresi üretici (OUI) veritabanı
│   └── coordinator.py   # Tüm keşif motorlarını paralel çalıştıran koordinatör
├── adapters/
│   ├── base.py          # Soyut DeviceAdapter arayüzü (yeni markalar için)
│   ├── http_generic.py  # HTTP/REST (Modem, Shelly, Tasmota, WLED, ESP32)
│   ├── wol.py           # Ping durum kontrolü & Wake-on-LAN
│   ├── mqtt.py          # MQTT broker (ESP32, Zigbee2MQTT, Tasmota)
│   └── registry.py      # Dinamik sürücü kayıt merkezi
├── api/
│   └── app.py           # FastAPI REST API + WebSocket (/ws) + OpenAPI (/docs)
├── web/
│   └── index.html       # Gerçek zamanlı Web Kontrol Paneli
└── cli.py               # Komut satırı arayüzü (info, scan, serve)
```

## Kurulum (Ev Bilgisayarı veya Raspberry Pi)

```bash
git clone https://github.com/tclteknoloji-art/NesnelerNet.git
cd NesnelerNet
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
```

MQTT desteği de isterseniz:

```bash
pip install -e ".[mqtt]"
```

## Kullanım

1. **Modem ve yerel ağ bilgisini gör:**
   ```bash
   nesnelernet info
   ```

2. **Ev ağındaki tüm cihazları tara:**
   ```bash
   nesnelernet scan
   ```
   *(Test etmek için örnek cihazlarla: `nesnelernet scan --demo`)*

3. **Web Kontrol Panelini ve REST/WebSocket API'yi başlat:**
   ```bash
   nesnelernet serve --port 8080
   ```
   Tarayıcıdan `http://localhost:8080` (API dokümantasyonu için `/docs`) adresine gidin.

## Yeni Akıllı Cihaz Markası Nasıl Eklenir?

`nesnelernet/adapters/` altına [`DeviceAdapter`](nesnelernet/adapters/base.py) sınıfından türeyen yeni bir dosya ekleyin (örneğin `tapo.py`, `tuya.py`, `hue.py`, `samsung_tv.py`) ve [`AdapterRegistry`](nesnelernet/adapters/registry.py) içine kaydedin. Çekirdek koda dokunmadan hem API hem Web Paneli yeni sürücüyü otomatik olarak kullanır.