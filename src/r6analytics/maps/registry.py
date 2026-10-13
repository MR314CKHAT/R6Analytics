"""Map registry: payload map/site names -> semantic identifiers.

Scope for the first milestone: lookup only, backed by measured labels in
`config/maps.toml`. Region/geometry resolution (floor, room, choke point,
rotation path) is declared here but returns `UNIMPLEMENTED`-style results until
position data exists - it never guesses coordinates.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_FILE = REPO_ROOT / "config" / "maps.toml"


@dataclass(frozen=True)
class MapEntry:
    map_id: str
    payload_name: str
    rounds_seen: int
    sites: tuple[str, ...]
    spawns: tuple[str, ...]


class MapRegistry:
    def __init__(self, entries: tuple[MapEntry, ...]) -> None:
        self._by_payload_name = {e.payload_name: e for e in entries}
        self._by_id = {e.map_id: e for e in entries}

    @property
    def entries(self) -> tuple[MapEntry, ...]:
        return tuple(self._by_id.values())

    def by_payload_name(self, name: str | None) -> MapEntry | None:
        if not name:
            return None
        return self._by_payload_name.get(name)

    def by_id(self, map_id: str) -> MapEntry | None:
        return self._by_id.get(map_id)

    def resolve_site(self, payload_name: str | None, site: str | None) -> str | None:
        """Canonical site id within a map, or None when unknown.

        Sites are compared case-insensitively against the measured label list;
        an unmeasured label is returned as-is with no id invented for it.
        """
        entry = self.by_payload_name(payload_name)
        if entry is None or not site:
            return None
        wanted = _rooms(site)
        for known in entry.sites:
            if _rooms(known) == wanted:
                return known
        return None


def _rooms(label: str) -> frozenset[str]:
    """A site label as a set of rooms: Y11S3 lists the same two rooms reversed."""
    return frozenset(" ".join(part.split()).lower() for part in label.split(","))


@lru_cache(maxsize=4)
def load_map_registry(path: str | None = None) -> MapRegistry:
    file = Path(path) if path else DEFAULT_FILE
    with file.open("rb") as fh:
        data = tomllib.load(fh)
    if int(data.get("schema", {}).get("version", 0)) != 1:
        raise ValueError(f"{file}: unsupported schema version")
    entries = tuple(
        MapEntry(
            map_id=str(m["id"]),
            payload_name=str(m["payload_name"]),
            rounds_seen=int(m.get("rounds_seen", 0)),
            sites=tuple(m.get("sites", ())),
            spawns=tuple(m.get("spawns", ())),
        )
        for m in data.get("map", [])
    )
    return MapRegistry(entries)
