"""The committed example document must stay publishable (docs/PUBLISHING.md).

Runs without the corpus: it inspects `docs/examples/milestone1_output.json` only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.fixture(scope="module")
def document(repo_root: Path) -> dict:
    path = repo_root / "docs" / "examples" / "milestone1_output.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_example_was_produced_by_the_own_decoder(document: dict) -> None:
    assert document["provenance"]["parser"]["kind"] == "own"
    assert document["provenance"]["player_id_policy"].startswith("pseudonymized")


def test_example_contains_no_player_identifiers(document: dict) -> None:
    text = json.dumps(document)
    assert "ubisoft:" not in text and "filelocal:" not in text
    # the only GUID allowed is the match id (profile ids are GUIDs too)
    assert set(GUID.findall(text)) <= {document["match"]["match_id"]}
    assert "players" not in document
    for round_entry in document["rounds"]:
        assert "players" not in round_entry
        for event in round_entry["events"]:
            for key in ("player_id",):
                if key in event:
                    assert re.fullmatch(r"player_\d+", event[key]), event[key]


def test_example_paths_are_basenames(document: dict) -> None:
    def paths(obj):
        if isinstance(obj, dict):
            for key, value in obj.items():
                if key == "path" and isinstance(value, str):
                    yield value
                else:
                    yield from paths(value)
        elif isinstance(obj, list):
            for item in obj:
                yield from paths(item)

    found = list(paths(document))
    assert found
    for value in found:
        assert "/" not in value and "\\" not in value and ":" not in value
