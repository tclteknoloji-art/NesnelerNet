@echo off
title NesnelerNet IoT Hub
echo ============================================
echo   NesnelerNet - Ev Agi ve IoT Merkezi
echo ============================================

if not exist ".venv" (
    echo [1/2] Python sanal ortami olusturuluyor...
    python -m venv .venv
)

call .venv\Scripts\activate.bat

echo [2/2] Bagimliliklar kontrol ediliyor...
pip install -q -e .

echo.
echo Sunucu baslatiliyor... Telefondan ayni Wi-Fi ile baglanabilirsiniz.
nesnelernet serve --host 0.0.0.0 --port 8080
pause
