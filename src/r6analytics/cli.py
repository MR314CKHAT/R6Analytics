"""``r6a`` command line interface.

Subcommands:

    r6a info         - what the engine is, which version, which config
    r6a capabilities - the capability matrix for a build (or the base matrix)
    r6a analyze      - run the pipeline on a match folder, write JSON
    r6a rooms        - readable room-by-room timeline of every player (local use)
    r6a positions    - JSON with every player's x/y/z track, loadout and wall hits (local use)
    r6a protocol     - per round and player: who did what, when, where - as text (local use)
    r6a web          - local web app (dashboard, matches, replay viewer, heatmaps, reports)
    r6a schema       - print the output document schema
    r6a validate     - check a JSONL label file against an analysis document

`analyze` runs our own decoder by default (no third-party code). ``--parser oracle``
switches to the pinned dev-time reference parser for comparisons only.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .config.loader import load_config
from .ingest.capabilities import capability_statuses, resolve_capabilities


def _cmd_info(args: argparse.Namespace) -> int:
    from . import __version__
    from .roles.registry import build_default_registry

    cfg = load_config()
    roles = build_default_registry()
    doc = {
        "name": "r6analytics",
        "version": __version__,
        "python_requires": ">=3.14 (stdlib compression.zstd)",
        "config": {"path": str(cfg.source_path), "hash": cfg.config_hash},
        "replay_root": cfg.paths.replay_root,
        "roles": roles.describe(),
    }
    print(json.dumps(doc, indent=2))
    return 0


def _cmd_capabilities(args: argparse.Namespace) -> int:
    if args.build is None:
        caps = capability_statuses()
        print(json.dumps({"base_matrix": caps}, indent=2))
        return 0
    resolved = resolve_capabilities(
        args.build, parser_supported=not args.unsupported, parser_kind=args.parser
    )
    print(json.dumps(resolved.to_dict(), indent=2))
    return 0


def _cmd_analyze(args: argparse.Namespace) -> int:
    from .analysis import analyze_match
    from .io.json_out import write_json

    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"error: not a directory: {folder}", file=sys.stderr)
        return 2
    cfg = load_config()
    parser = None
    if args.parser == "oracle":
        from .ingest.reference_adapter import ReferenceParserAdapter

        parser = ReferenceParserAdapter(cfg)
        if not parser.available():
            print(f"error: reference parser missing at {parser.exe}", file=sys.stderr)
            return 2
    analysis = analyze_match(folder, config=cfg, parser=parser)
    out = Path(args.out) if args.out else (
        Path(cfg.paths.out_dir) / f"{folder.name}.analysis.json"
    )
    write_json(analysis, out, include_player_ids=args.include_player_ids)
    metrics = analysis.all_metrics
    implemented = sum(1 for m in metrics if m.implemented)
    print(
        f"analyzed {len(analysis.rounds)} rounds -> {out}\n"
        f"metrics: {implemented}/{len(metrics)} implemented "
        f"({len(metrics) - implemented} UNIMPLEMENTED by capability gate)"
    )
    return 0


def _cmd_rooms(args: argparse.Namespace) -> int:
    from .ingest.own_adapter import OwnDecoderAdapter
    from .io.room_report import render_match

    target = Path(args.target)
    if not target.exists():
        print(f"error: not found: {target}", file=sys.stderr)
        return 2
    rounds = OwnDecoderAdapter(load_config()).parse_match(target)
    if args.round is not None:
        rounds = [r for r in rounds if int(r.payload.get("roundNumber") or 0) + 1 == args.round]
        if not rounds:
            print(f"error: no round {args.round} in {target}", file=sys.stderr)
            return 2
    text = render_match(r.payload for r in rounds)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {len(rounds)} round(s) -> {out}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        print(text)
    return 0


def _cmd_protocol(args: argparse.Namespace) -> int:
    """Text protocol per round and player (real names, local use)."""
    from .ingest.own_adapter import OwnDecoderAdapter
    from .io.protocol_report import render_match

    target = Path(args.target)
    if not target.exists():
        print(f"error: not found: {target}", file=sys.stderr)
        return 2
    rounds = OwnDecoderAdapter(load_config()).parse_match(target)
    if args.round is not None:
        rounds = [r for r in rounds if int(r.payload.get("roundNumber") or 0) + 1 == args.round]
        if not rounds:
            print(f"error: no round {args.round} in {target}", file=sys.stderr)
            return 2
    text = render_match(r.payload for r in rounds)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {len(rounds)} round(s) -> {out}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        print(text)
    return 0


def _cmd_positions(args: argparse.Namespace) -> int:
    """Positions, loadouts and destruction per round as JSON (real names, local use).

    Sample times are ESTIMATED (docs/REPLAY_FORMAT.md 14.4); the document says so
    in ``movementClock`` of every round.
    """
    from .ingest.own_adapter import OwnDecoderAdapter

    target = Path(args.target)
    if not target.exists():
        print(f"error: not found: {target}", file=sys.stderr)
        return 2
    rounds = OwnDecoderAdapter(load_config()).parse_match(target)
    if args.round is not None:
        rounds = [r for r in rounds if int(r.payload.get("roundNumber") or 0) + 1 == args.round]
        if not rounds:
            print(f"error: no round {args.round} in {target}", file=sys.stderr)
            return 2
    document = []
    for raw in rounds:
        payload = raw.payload
        role_of_team = {i: t.get("role") for i, t in enumerate(payload.get("teams") or [])}
        # elapsed seconds (from action start) of each death, from the victim's health event
        elapsed_of_death: dict[str, float | None] = {}
        for event in payload.get("healthEvents") or []:
            if event.get("kind") != "dead" or event.get("username") in elapsed_of_death:
                continue
            seconds, phase = event.get("timeInSeconds"), event.get("phase")
            if seconds is None or phase == "post_plant":
                elapsed_of_death[event["username"]] = None
            else:
                elapsed_of_death[event["username"]] = float(-seconds if phase == "preparation" else 180 - seconds)
        document.append(
            {
                "roundNumber": int(payload.get("roundNumber") or 0) + 1,
                "map": payload.get("map"),
                "site": payload.get("site"),
                "movementClock": payload.get("movementClock"),
                "players": [
                    {
                        "username": p.get("username"),
                        "side": role_of_team.get(p.get("teamIndex")),
                        "operator": (p.get("operator") or {}).get("name"),
                        "spawn": p.get("spawn"),
                        "spawnPosition": p.get("spawnPosition"),
                        "loadout": {k: v.get("name") for k, v in (p.get("loadout") or {}).items()},
                    }
                    for p in payload.get("players") or []
                ],
                "kills": [
                    {
                        "time": e.get("time"),
                        "killer": e.get("username"),
                        "victim": e.get("target"),
                        "elapsed": elapsed_of_death.get(e.get("target")),
                    }
                    for e in payload.get("matchFeedback") or []
                    if e.get("type", {}).get("name") == "Kill"
                ],
                "playerPositions": payload.get("playerPositions"),
                "destructionEvents": payload.get("destructionEvents"),
            }
        )
    text = json.dumps(document, ensure_ascii=False, indent=1)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {len(rounds)} round(s) -> {out}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        print(text)
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    """Start the local web app (``python -m r6analytics.web``)."""
    from .web.__main__ import main as web_main

    argv: list[str] = ["--port", str(args.port)]
    if args.data_dir:
        argv += ["--data-dir", args.data_dir]
    if args.no_open:
        argv.append("--no-open")
    if args.verbose:
        argv.append("--verbose")
    return web_main(argv)


def _cmd_schema(args: argparse.Namespace) -> int:
    schema = {
        "schema_version": "int",
        "generated_at": "ISO-8601 UTC timestamp",
        "provenance": {
            "parser": {"name": "str", "version": "str", "kind": "own|oracle"},
            "config_hash": "sha256 of config/default.toml",
            "thresholds_used": "flat map of every threshold in effect",
            "capabilities": "resolved capability matrix for the build",
            "quality": "quality report (issue_count, codes, issues[])",
        },
        "match": "match-level identity (id, map, mode, teams, versions)",
        "roles": "all ten roles with status implemented|declared_only",
        "rounds": [
            {
                "round_id": "str",
                "outcome": "winner + source + confidence (never the won flag alone)",
                "events": "normalized events; absent kinds are UNIMPLEMENTED by design",
                "role_assignments": "per-round, confidence + evidence + provisional flag",
                "metrics": (
                    "each carries status; IMPLEMENTED has value+confidence+evidence, "
                    "UNIMPLEMENTED has reason+requires+missing_capabilities and NO value"
                ),
                "rooms": (
                    "per player: room path (HUD labels, not coordinates) with phase and "
                    "clock, death_room, seconds_in_room; empty without room_locations"
                ),
            }
        ],
        "metric_summary": "implemented/unimplemented counts and unimplemented names",
        "notes": "standing caveats repeated in every document",
    }
    print(json.dumps({"output_document_schema": schema}, indent=2))
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    from .validation import load_labels, validate_labels

    document = json.loads(Path(args.document).read_text(encoding="utf-8"))
    labels = load_labels(Path(args.labels))

    rounds_by_id: dict[str, dict[str, Any]] = {
        entry["round_id"]: entry for entry in document.get("rounds", [])
    }

    def round_entry(round_file: str) -> dict[str, Any]:
        for key, entry in rounds_by_id.items():
            if round_file in key or key.endswith(round_file):
                return entry
        return {}

    def winner_side(round_file: str) -> Any:
        return round_entry(round_file).get("outcome", {}).get("winner_side")

    def plant_observed(round_file: str) -> Any:
        for metric in round_entry(round_file).get("metrics", []):
            if metric["name"] == "breach_to_plant_relationship" and metric["status"] == "implemented":
                return metric["value"].get("plant_observed")
        return None

    def event_count(round_file: str) -> Any:
        return len(round_entry(round_file).get("events", []))

    extractors = {
        "winner_side": winner_side,
        "plant_observed": plant_observed,
        "event_count": event_count,
    }

    issues = validate_labels(labels, extractors)
    report = {
        "labels": len(labels),
        "issues": len(issues),
        "detail": [i.to_dict() for i in issues],
    }
    print(json.dumps(report, indent=2))
    return 1 if issues else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="r6a", description="R6 replay analysis")
    sub = parser.add_subparsers(dest="command", required=True)

    p_info = sub.add_parser("info", help="engine version, config and role registry")
    p_info.set_defaults(func=_cmd_info)

    p_caps = sub.add_parser("capabilities", help="capability matrix")
    p_caps.add_argument("--build", type=int, default=None, help="CodeVersion to resolve for")
    p_caps.add_argument(
        "--unsupported", action="store_true",
        help="pretend the payload parser does not support this build",
    )
    p_caps.add_argument(
        "--parser", choices=("own", "oracle"), default="own",
        help="apply the measured parser rules of this parser kind (default: own)",
    )
    p_caps.set_defaults(func=_cmd_capabilities)

    p_an = sub.add_parser("analyze", help="analyze one match folder")
    p_an.add_argument("folder", help="folder containing .rec files")
    p_an.add_argument("--out", default=None, help="output JSON path")
    p_an.add_argument(
        "--include-player-ids", action="store_true",
        help="include player ids/usernames (off by default for publishable output)",
    )
    p_an.add_argument(
        "--parser", choices=("own", "oracle"), default="own",
        help="own decoder (default) or the dev-time reference parser for comparison",
    )
    p_an.set_defaults(func=_cmd_analyze)

    p_rooms = sub.add_parser(
        "rooms", help="room-by-room timeline of every player (real names, local use)"
    )
    p_rooms.add_argument("target", help="match folder or single .rec file")
    p_rooms.add_argument("--round", type=int, default=None, help="only this round (1-based)")
    p_rooms.add_argument("--out", default=None, help="write the report to a text file")
    p_rooms.set_defaults(func=_cmd_rooms)

    p_pos = sub.add_parser(
        "positions", help="x/y/z tracks, loadouts and wall hits per round as JSON (real names, local use)"
    )
    p_pos.add_argument("target", help="match folder or single .rec file")
    p_pos.add_argument("--round", type=int, default=None, help="only this round (1-based)")
    p_pos.add_argument("--out", default=None, help="write the JSON to a file")
    p_pos.set_defaults(func=_cmd_positions)

    p_prot = sub.add_parser(
        "protocol", help="per round and player: who did what, when, where (real names, local use)"
    )
    p_prot.add_argument("target", help="match folder or single .rec file")
    p_prot.add_argument("--round", type=int, default=None, help="only this round (1-based)")
    p_prot.add_argument("--out", default=None, help="write the protocol to a text file")
    p_prot.set_defaults(func=_cmd_protocol)

    p_web = sub.add_parser("web", help="start the local web app on 127.0.0.1")
    p_web.add_argument("--port", type=int, default=8766, help="TCP port (default 8766)")
    p_web.add_argument("--data-dir", default=None, help="database folder (default out/web)")
    p_web.add_argument("--no-open", action="store_true", help="do not open the browser")
    p_web.add_argument("--verbose", action="store_true", help="log every request")
    p_web.set_defaults(func=_cmd_web)

    p_schema = sub.add_parser("schema", help="print the output document schema")
    p_schema.set_defaults(func=_cmd_schema)

    p_val = sub.add_parser(
        "validate", help="validate an analysis document against JSONL labels"
    )
    p_val.add_argument("document", help="analysis JSON produced by `r6a analyze`")
    p_val.add_argument("labels", help="JSONL label file")
    p_val.set_defaults(func=_cmd_validate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

