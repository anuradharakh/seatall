"""What every provider adapter looks like (fetch touches the network, normalize is pure; docs/events/DESIGN.md section 5)."""

from dataclasses import dataclass
from datetime import date
from typing import Protocol

from app.events import Event


@dataclass(frozen=True)
class Window:
    start: date
    end: date            # inclusive

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


class Adapter(Protocol):
    name: str
    last_cost_usd: float | None

    def fetch(self, window: Window) -> list[dict]:
        """Ask the provider. The only place that touches the network."""

    def normalize(self, item: dict, window: Window) -> Event | None:
        """Pure: one raw item to an Event, or None to drop it."""
