"""SQLite tabanlı kalıcı cihaz ve komut geçmişi deposu."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from nesnelernet.core.models import (
    CommandResult,
    Device,
    DeviceStatus,
    ScanSummary,
)


class DeviceStorage:
    """Keşfedilen cihazları, kullanıcı etiketlerini ve tarama geçmişini saklar."""

    def __init__(self, db_path: str | Path = "nesnelernet.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    ip TEXT NOT NULL,
                    mac TEXT,
                    hostname TEXT,
                    custom_name TEXT,
                    room TEXT,
                    vendor TEXT,
                    category TEXT NOT NULL,
                    status TEXT NOT NULL,
                    is_gateway INTEGER NOT NULL DEFAULT 0,
                    open_ports TEXT NOT NULL DEFAULT '[]',
                    services TEXT NOT NULL DEFAULT '[]',
                    suggested_adapter TEXT,
                    adapter TEXT,
                    adapter_config TEXT NOT NULL DEFAULT '{}',
                    capabilities TEXT NOT NULL DEFAULT '[]',
                    state TEXT NOT NULL DEFAULT '{}',
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scan_history (
                    scan_id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    subnet_cidr TEXT NOT NULL,
                    device_count INTEGER NOT NULL,
                    online_count INTEGER NOT NULL,
                    demo_mode INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS command_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    adapter TEXT NOT NULL,
                    command TEXT NOT NULL,
                    success INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    data TEXT NOT NULL DEFAULT '{}',
                    executed_at TEXT NOT NULL
                );
                """
            )

    def _row_to_device(self, row: sqlite3.Row) -> Device:
        return Device(
            id=row["id"],
            ip=row["ip"],
            mac=row["mac"],
            hostname=row["hostname"],
            custom_name=row["custom_name"],
            room=row["room"],
            vendor=row["vendor"],
            category=row["category"],
            status=row["status"],
            is_gateway=bool(row["is_gateway"]),
            open_ports=json.loads(row["open_ports"]),
            services=json.loads(row["services"]),
            suggested_adapter=row["suggested_adapter"],
            adapter=row["adapter"],
            adapter_config=json.loads(row["adapter_config"]),
            capabilities=json.loads(row["capabilities"]),
            state=json.loads(row["state"]),
            first_seen=datetime.fromisoformat(row["first_seen"]),
            last_seen=datetime.fromisoformat(row["last_seen"]),
        )

    def list_devices(self) -> list[Device]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM devices ORDER BY is_gateway DESC, status ASC, ip ASC"
            ).fetchall()
        return [self._row_to_device(row) for row in rows]

    def get_device(self, device_id: str) -> Device | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM devices WHERE id = ?", (device_id,)
            ).fetchone()
        return self._row_to_device(row) if row else None

    def upsert_device(self, device: Device, *, preserve_user_fields: bool = True) -> Device:
        """Cihazı kaydeder; preserve_user_fields=True iken kullanıcının isim/oda/adaptör ayarlarını korur."""
        existing = self.get_device(device.id)
        if existing:
            if preserve_user_fields:
                device = device.model_copy(
                    update={
                        "custom_name": existing.custom_name or device.custom_name,
                        "room": existing.room or device.room,
                        "adapter": existing.adapter or device.adapter,
                        "adapter_config": (
                            existing.adapter_config
                            if existing.adapter_config
                            else device.adapter_config
                        ),
                        "first_seen": existing.first_seen,
                    }
                )
            else:
                device = device.model_copy(update={"first_seen": existing.first_seen})

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO devices (
                    id, ip, mac, hostname, custom_name, room, vendor,
                    category, status, is_gateway, open_ports, services,
                    suggested_adapter, adapter, adapter_config,
                    capabilities, state, first_seen, last_seen
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    ip=excluded.ip,
                    mac=excluded.mac,
                    hostname=excluded.hostname,
                    custom_name=excluded.custom_name,
                    room=excluded.room,
                    vendor=excluded.vendor,
                    category=excluded.category,
                    status=excluded.status,
                    is_gateway=excluded.is_gateway,
                    open_ports=excluded.open_ports,
                    services=excluded.services,
                    suggested_adapter=excluded.suggested_adapter,
                    adapter=excluded.adapter,
                    adapter_config=excluded.adapter_config,
                    capabilities=excluded.capabilities,
                    state=excluded.state,
                    last_seen=excluded.last_seen
                """,
                (
                    device.id,
                    device.ip,
                    device.mac,
                    device.hostname,
                    device.custom_name,
                    device.room,
                    device.vendor,
                    device.category.value,
                    device.status.value,
                    int(device.is_gateway),
                    json.dumps(device.open_ports),
                    json.dumps([s.model_dump() for s in device.services]),
                    device.suggested_adapter,
                    device.adapter,
                    json.dumps(device.adapter_config),
                    json.dumps(device.capabilities),
                    json.dumps(device.state),
                    device.first_seen.isoformat(),
                    device.last_seen.isoformat(),
                ),
            )
        return device

    def mark_missing_offline(self, seen_ids: set[str]) -> None:
        with self._connect() as conn:
            rows = conn.execute("SELECT id FROM devices").fetchall()
            for row in rows:
                if row["id"] not in seen_ids:
                    conn.execute(
                        "UPDATE devices SET status = ? WHERE id = ?",
                        (DeviceStatus.OFFLINE.value, row["id"]),
                    )

    def delete_device(self, device_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM devices WHERE id = ?", (device_id,))
            return cur.rowcount > 0

    def record_scan(self, summary: ScanSummary) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scan_history (
                    scan_id, started_at, finished_at, subnet_cidr,
                    device_count, online_count, demo_mode
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary.scan_id,
                    summary.started_at.isoformat(),
                    summary.finished_at.isoformat(),
                    summary.subnet_cidr,
                    summary.device_count,
                    summary.online_count,
                    int(summary.demo_mode),
                ),
            )

    def list_scans(self, limit: int = 20) -> list[ScanSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scan_history ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            ScanSummary(
                scan_id=r["scan_id"],
                started_at=datetime.fromisoformat(r["started_at"]),
                finished_at=datetime.fromisoformat(r["finished_at"]),
                subnet_cidr=r["subnet_cidr"],
                device_count=r["device_count"],
                online_count=r["online_count"],
                demo_mode=bool(r["demo_mode"]),
            )
            for r in rows
        ]

    def record_command(self, result: CommandResult) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO command_logs (
                    device_id, adapter, command, success, message, data, executed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.device_id,
                    result.adapter,
                    result.command,
                    int(result.success),
                    result.message,
                    json.dumps(result.data),
                    result.executed_at.isoformat(),
                ),
            )

    def list_command_logs(
        self, device_id: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if device_id:
                rows = conn.execute(
                    "SELECT * FROM command_logs WHERE device_id = ? ORDER BY id DESC LIMIT ?",
                    (device_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM command_logs ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            {
                "id": r["id"],
                "device_id": r["device_id"],
                "adapter": r["adapter"],
                "command": r["command"],
                "success": bool(r["success"]),
                "message": r["message"],
                "data": json.loads(r["data"]),
                "executed_at": r["executed_at"],
            }
            for r in rows
        ]
