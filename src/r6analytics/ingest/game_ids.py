"""Header/payload id -> display name lookups for the own decoder.

Backed by measured config only (config/game_ids.toml, config/operators.toml,
config/maps.toml, config/game_items.toml). An unknown id resolves to ``None``: the payload then carries
the raw id with ``name = null`` and the round gets a quality note - a name is
never guessed.
"""

from __future__ import annotations

import tomllib
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = REPO_ROOT / "config"


def _fold(text: str) -> str:
    """Accent/case-insensitive key: ``CAPITÃO`` -> ``capitao``, ``NØKK`` -> ``nokk``."""
    text = text.replace("Ø", "O").replace("ø", "o")
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


@dataclass(frozen=True)
class GameIds:
    match_types: dict[int, str]
    game_modes: dict[int, str]
    maps: dict[int, str]
    operators: dict[int, str]
    items: dict[int, tuple[str, str]]  # game item id -> (name, kind); spawn-record ids (docs 14.2)

    def match_type(self, value: int | None) -> str | None:
        return self.match_types.get(value) if value is not None else None

    def game_mode(self, value: int | None) -> str | None:
        return self.game_modes.get(value) if value is not None else None

    def map_name(self, world_id: int | None) -> str | None:
        return self.maps.get(world_id) if world_id is not None else None

    def operator_name(self, operator_id: int | None) -> str | None:
        return self.operators.get(operator_id) if operator_id is not None else None

    def item_name(self, game_id: int | None) -> str | None:
        entry = self.items.get(game_id) if game_id else None
        return entry[0] if entry else None

    def item_kind(self, game_id: int | None) -> str | None:
        entry = self.items.get(game_id) if game_id else None
        return entry[1] if entry else None

    def operator_by_game_id(self) -> dict[int, str]:
        """Operator game ids (spawn records) -> operator name."""
        return {gid: name for gid, (name, kind) in self.items.items() if kind == "operator"}

    def operator_by_role_name(self, role_name: str | None) -> tuple[int, str] | None:
        """(id, name) of the measured operator whose name matches a header ``rolename``."""
        if not role_name:
            return None
        key = _fold(role_name)
        for operator_id, name in self.operators.items():
            if _fold(name) == key:
                return operator_id, name
        return None

    def operator_matches_role(self, operator_id: int | None, role_name: str | None) -> bool | None:
        """Does the decoded operator agree with the header ``rolename``?

        ``None`` when either side is unknown (nothing to compare).
        """
        name = self.operator_name(operator_id)
        if name is None or not role_name:
            return None
        return _fold(name) == _fold(role_name)


def _int_keys(table: dict) -> dict[int, str]:
    return {int(key): str(value) for key, value in table.items()}


@lru_cache(maxsize=4)
def load_game_ids(config_dir: str | None = None) -> GameIds:
    base = Path(config_dir) if config_dir else CONFIG_DIR
    with (base / "game_ids.toml").open("rb") as fh:
        ids = tomllib.load(fh)
    with (base / "operators.toml").open("rb") as fh:
        operators = tomllib.load(fh)
    with (base / "maps.toml").open("rb") as fh:
        maps = tomllib.load(fh)
    items_file = base / "game_items.toml"
    items: dict[int, tuple[str, str]] = {}
    if items_file.is_file():
        with items_file.open("rb") as fh:
            for entry in tomllib.load(fh).get("item", []):
                items[int(entry["id"])] = (str(entry["name"]), str(entry.get("kind", "other")))
    return GameIds(
        match_types=_int_keys(ids.get("match_type", {})),
        game_modes=_int_keys(ids.get("game_mode", {})),
        maps={
            int(world_id): str(entry["payload_name"])
            for entry in maps.get("map", [])
            for world_id in entry.get("world_ids", [entry["world_id"]] if "world_id" in entry else [])
        },
        operators={
            int(entry["id"]): name
            for name, entry in operators.get("measured", {}).get("operators", {}).items()
            if entry.get("id") is not None
        },
        items=items,
    )
