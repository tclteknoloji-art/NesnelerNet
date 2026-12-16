"""Tüm cihaz sürücülerinin (adapter) türediği soyut temel sınıf."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from nesnelernet.core.models import CommandResult, Device


class DeviceAdapter(ABC):
    """Yeni bir marka/protokol eklemek için bu sınıftan türetip registry'ye kaydedin."""

    name: str = "base"
    description: str = ""
    supported_commands: list[str] = []

    @abstractmethod
    async def execute(
        self,
        device: Device,
        command: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        """Cihaza komut gönderir ve standart CommandResult döndürür."""
        raise NotImplementedError
