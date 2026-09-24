"""Operator knowledge lookup.

Sides and ids come from `config/operators.toml`, which was *measured* on the corpus
(270 player-round entries). Role hints in the same file are explicitly marked as the
project owner's role model, not measurement - `role_hint_ids()` only ever returns
candidates, never an assignment.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..model.entities import Side

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FILE = REPO_ROOT / "config" / "operators.toml"

_SIDE_MAP = {
    "attack": Side.ATTACK,
    "defense": Side.DEFENSE,
    "conflict": Side.UNKNOWN,
    "unknown": Side.UNKNOWN,
}


@dataclass(frozen=True)
class MeasuredOperator:
    name: str
    operator_id: int | None
    side: Side
    seen: int
    conflict_note: str = ""


class OperatorKnowledge:
    """Lookup façade over the measured operator table and the role hints."""

    def __init__(self, data: dict) -> None:
        measured = data.get("measured", {}).get("operators", {})
        conflicts = data.get("side_conflicts", {})
        self._operators: dict[str, MeasuredOperator] = {}
        for name, entry in measured.items():
            conflict = conflicts.get(name, {})
            self._operators[name] = MeasuredOperator(
                name=name,
                operator_id=entry.get("id"),
                side=_SIDE_MAP.get(str(entry.get("side", "unknown")), Side.UNKNOWN),
                seen=int(entry.get("seen", 0)),
                conflict_note=str(conflict.get("note", "")),
            )
        self._by_id = {
            op.operator_id: op.name for op in self._operators.values() if op.operator_id is not None
        }
        self._conflicts = conflicts
        self._role_hints = {
            role: tuple(names) for role, names in data.get("role_hints", {}).items()
        }
        self._hints_meta = dict(data.get("role_hints_meta", {}))
        self._defaults = dict(data.get("defaults", {}))

    # --- lookup -------------------------------------------------------------

    def is_known(self, name: str | None) -> bool:
        return bool(name) and name in self._operators

    def get(self, name: str | None) -> MeasuredOperator | None:
        if not name:
            return None
        return self._operators.get(name)

    def side_of(self, name: str | None) -> Side:
        op = self.get(name)
        return op.side if op else Side.UNKNOWN

    def id_of(self, name: str | None) -> int | None:
        op = self.get(name)
        return op.operator_id if op else None

    def name_of_id(self, operator_id: int | None) -> str | None:
        if operator_id is None:
            return None
        return self._by_id.get(operator_id)

    def role_hint_ids(self, name: str | None) -> tuple[str, ...]:
        """Role ids this operator may plausibly fill (prior only)."""
        if not name:
            return ()
        return tuple(sorted(role for role, names in self._role_hints.items() if name in names))

    def hint_names(self, role_id: str) -> tuple[str, ...]:
        return self._role_hints.get(role_id, ())

    @property
    def conflicts(self) -> dict:
        return dict(self._conflicts)

    @property
    def hints_meta(self) -> dict:
        return dict(self._hints_meta)

    @property
    def defaults(self) -> dict:
        return dict(self._defaults)

    @property
    def known_operator_count(self) -> int:
        return len(self._operators)

    def to_dict(self) -> dict:
        return {
            "measured_operators": self.known_operator_count,
            "side_conflicts": sorted(self._conflicts),
            "role_hint_groups": {role: len(names) for role, names in sorted(self._role_hints.items())},
            "hints_meta": self.hints_meta,
        }


@lru_cache(maxsize=4)
def load_operator_knowledge(path: str | None = None) -> OperatorKnowledge:
    file = Path(path) if path else DEFAULT_FILE
    with file.open("rb") as fh:
        data = tomllib.load(fh)
    if int(data.get("schema", {}).get("version", 0)) != 1:
        raise ValueError(f"{file}: unsupported schema version")
    return OperatorKnowledge(data)
