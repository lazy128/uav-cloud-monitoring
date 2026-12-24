"""Port interface for outbound MQTT command publishing."""
from __future__ import annotations

from typing import Protocol


class CommandPublisherPort(Protocol):
    def publish_command(self, topic: str, payload: dict, qos: int = 1) -> None: ...
    def close(self) -> None: ...
