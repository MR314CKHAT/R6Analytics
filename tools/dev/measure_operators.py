"""Dev-time helper: re-measure the operator table in config/operators.toml.

Uses ONLY our own decoder. For every player-round of the corpus:

* operator id = initial pick (player record) with decoded swaps applied,
* name        = existing table entry, else the header ``rolename`` (title-cased),
* side        = header ``alliance`` (3 attack / 4 defense),

and asserts that the decoded operator agrees with the header ``rolename`` before
printing the ``[measured.operators]`` block. Paste the output into the TOML.

Usage:
    python tools/dev/measure_operators.py [--root <corpus>] [--root <another>]

Repeated player declarations (Y11S3 reconnects) are merged first; players
without a decoded operator are skipped and counted.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from r6analytics.decoder import (  # noqa: E402
    decode_header,
    decode_operator_swaps,
    decode_player_records,
    load,
)
from r6analytics.ingest.game_ids import _fold, load_game_ids  # noqa: E402
from r6analytics.ingest.own_adapter import merge_player_records  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    with (REPO_ROOT / "config" / "default.toml").open("rb") as fh:
        default_root = tomllib.load(fh)["paths"]["replay_root"]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, action="append", default=None)
    args = ap.parse_args(argv)
    roots = args.root or [Path(default_root)]

    known = load_game_ids().operators
    ids: dict[str, Counter] = defaultdict(Counter)
    sides: dict[str, Counter] = defaultdict(Counter)
    files = sorted(f for root in roots for f in root.rglob("*.rec"))
    skipped = 0
    for rec in files:
        container = load(rec)
        header = decode_header(container)
        records = merge_player_records(decode_player_records(container.payload))
        swaps = decode_operator_swaps(
            container.payload, frozenset(r.entity_id for r in records if r.entity_id)
        )
        final = {s.entity_id: s.operator_id for s in swaps}
        for record in records:
            hp = header.player_by_id(record.player_id)
            operator = final.get(record.entity_id, record.initial_operator_id)
            if hp is None or not hp.role_name or not operator:
                skipped += 1
                continue
            name = known.get(operator) or _fold(hp.role_name).title()
            if _fold(name) != _fold(hp.role_name):
                raise SystemExit(
                    f"{rec.name}: decoded {name} but header rolename is {hp.role_name}"
                )
            ids[name][operator] += 1
            sides[name][hp.side] += 1

    for name in sorted(ids, key=str.casefold):
        (operator, _), *rest = ids[name].most_common()
        if rest:
            raise SystemExit(f"{name} maps to several ids: {dict(ids[name])}")
        observed = set(sides[name])
        side = (
            "attack" if observed == {"Attack"} else "defense" if observed == {"Defense"} else "conflict"
        )
        key = name if re.fullmatch(r"[A-Za-z0-9_-]+", name) else f'"{name}"'
        print(f'{key} = {{ id = {operator}, side = "{side}", seen = {sum(sides[name].values())} }}')
    print(f"# {len(ids)} operators, {sum(sum(c.values()) for c in sides.values())} player-rounds, "
          f"{len(files)} files, {skipped} players without header row or operator skipped",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
