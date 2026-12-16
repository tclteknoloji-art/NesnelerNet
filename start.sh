#!/usr/bin/env bash
set -euo pipefail

if [ ! -d ".venv" ]; then
  echo "[1/2] Python sanal ortamı oluşturuluyor..."
  python3 -m venv .venv
fi

source .venv/bin/activate
echo "[2/2] Bağımlılıklar kontrol ediliyor..."
pip install -q -e .

exec nesnelernet serve --host 0.0.0.0 --port 8080
