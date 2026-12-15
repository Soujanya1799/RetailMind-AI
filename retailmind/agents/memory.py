"""Lightweight in-process agent memory for plan self-correction."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentMemory:
    max_items: int = 50
    _items: deque[dict[str, Any]] = field(default_factory=deque)

    def __post_init__(self) -> None:
        self._items = deque(maxlen=self.max_items)

    def remember(self, question: str, plan: dict[str, Any], ok: bool, note: str = "") -> None:
        self._items.append(
            {"question": question, "plan": plan, "ok": ok, "note": note}
        )

    def recent_failures(self, n: int = 5) -> list[dict[str, Any]]:
        return [x for x in list(self._items)[-n:] if not x["ok"]]

    def similar_success(self, question: str) -> dict[str, Any] | None:
        tokens = set(question.lower().split())
        best = None
        best_score = 0
        for item in self._items:
            if not item["ok"]:
                continue
            score = len(tokens & set(item["question"].lower().split()))
            if score > best_score:
                best_score = score
                best = item
        return best if best_score >= 3 else None


GLOBAL_MEMORY = AgentMemory()
