"""Per-round, per-player text protocol: who did what, when, where (``r6a protocol``).

Built from the own decoder's round payload only. Meant for the local operator:
real usernames, every decoded fact, and an explicit marker on everything that is
estimated or probable:

* ``~t`` times come from the estimated movement clock (docs/REPLAY_FORMAT.md 14.4);
* ``(probable)`` / ``(ambiguous)`` mark damage attribution by nearest enemy shot (11.13);
* positions are given as distance to the site and floor level, because the
  current build does not record room names (13, 14.6).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Callable, Iterable

from ..derive.holes import cluster_holes, describe_hole

ACTION_CLOCK = 180
PREP_CLOCK = 45
FLOOR_HEIGHT = 3.0
#: Distance bands to the site centre (mean of the defenders' spawn positions).
ZONES = ((8.0, "on site"), (18.0, "near site"), (35.0, "mid range"), (math.inf, "far away"))


def _clock(seconds: int | float | None) -> str:
    if seconds is None:
        return "?"
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _elapsed_from_event(event: dict[str, Any]) -> float | None:
    """Elapsed seconds since action start of a clocked event (None after a plant)."""
    seconds, phase = event.get("timeInSeconds"), event.get("phase")
    if seconds is None:
        return None
    if phase == "preparation":
        return float(-seconds)
    if phase == "action":
        return float(ACTION_CLOCK - seconds)
    if phase == "post_plant":
        # ordering axis only: the plant may have completed earlier than the action clock's end
        return float(ACTION_CLOCK + PREP_CLOCK - seconds)
    return None


def _fmt_t(elapsed: float | None, estimated: bool = False) -> str:
    if elapsed is None:
        return "?"
    prefix = "~" if estimated else ""
    if elapsed < 0:
        return f"{prefix}Prep {_clock(-elapsed)}"
    if elapsed > ACTION_CLOCK:
        return f"{prefix}Post-plant {_clock(ACTION_CLOCK + PREP_CLOCK - elapsed)}"
    return f"{prefix}{_clock(ACTION_CLOCK - elapsed)}"


class _Site:
    """Site centre and floor from the defenders' spawn positions (+ optional room names)."""

    def __init__(self, payload: dict[str, Any], room_of: Callable[[dict[str, Any]], str | None] | None = None) -> None:
        self.room_of = room_of
        teams = payload.get("teams") or []
        role_of_team = {i: t.get("role") for i, t in enumerate(teams)}
        pts = [
            p["spawnPosition"]
            for p in payload.get("players") or []
            if role_of_team.get(p.get("teamIndex")) == "Defense" and p.get("spawnPosition")
        ]
        self.ok = bool(pts)
        self.x = sum(p["x"] for p in pts) / len(pts) if pts else 0.0
        self.y = sum(p["y"] for p in pts) / len(pts) if pts else 0.0
        self.z = sum(p["z"] for p in pts) / len(pts) if pts else 0.0

    def describe(self, sample: dict[str, Any]) -> str:
        room = self.room_of(sample) if self.room_of else None
        prefix = f"{room}: " if room else ""
        if not self.ok:
            return f"{prefix}x {sample['x']:.0f} y {sample['y']:.0f} z {sample['z']:.0f}"
        d = math.hypot(sample["x"] - self.x, sample["y"] - self.y)
        level = round((sample["z"] - self.z) / FLOOR_HEIGHT)
        floor = "site level" if level == 0 else (f"{level:+d} level" if abs(level) == 1 else f"{level:+d} levels")
        zone = next(label for limit, label in ZONES if d < limit)
        return f"{prefix}{zone} ({d:.0f} m, {floor})"


def _movement_lines(samples: list[dict[str, Any]], site: _Site, step: float = 15.0) -> list[str]:
    """One line per *step* seconds of estimated time: where the player is."""
    out: list[str] = []
    next_t: float | None = None
    last_desc = None
    for s in samples:
        t = s.get("t")
        if t is None:
            continue
        if next_t is not None and t < next_t:
            continue
        desc = site.describe(s)
        if desc != last_desc or next_t is None:
            out.append(f"{_fmt_t(t, True)} {desc}")
            last_desc = desc
        next_t = (math.floor(t / step) + 1) * step
    return out


def _distance(samples: list[dict[str, Any]]) -> float:
    total = 0.0
    prev = None
    for s in samples:
        if prev is not None:
            total += math.hypot(s["x"] - prev["x"], s["y"] - prev["y"])
        prev = s
    return total


def _position_at(samples: list[dict[str, Any]], t: float | None) -> dict[str, Any] | None:
    if t is None:
        return None
    best = None
    for s in samples:
        if s.get("t") is None:
            continue
        if s["t"] <= t:
            best = s
        else:
            break
    return best


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def render_round(payload: dict[str, Any], room_of: Callable[[dict[str, Any]], str | None] | None = None) -> list[str]:
    """Protocol lines of one round. *room_of* (sample -> room name) adds user-drawn
    room names (web app) in front of every location."""
    teams = payload.get("teams") or []
    role_of_team = {i: t.get("role") for i, t in enumerate(teams)}
    winner = next((t for t in teams if t.get("won")), None)
    outcome = "outcome unknown"
    if winner:
        outcome = {"Attack": "Attack wins", "Defense": "Defense wins"}.get(winner.get("role"), "?")
        if winner.get("winCondition"):
            outcome += f" ({winner['winCondition']})"
    number = int(payload.get("roundNumber") or 0) + 1
    site = _Site(payload, room_of)
    clock = payload.get("movementClock") or {}
    lines = [
        f"=== Round {number} | {(payload.get('map') or {}).get('name')} | Site {payload.get('site')} | {outcome}",
        f"    Times with ~ are estimated (movement clock from {clock.get('anchors', 0)} anchors); this build does not record room names,",
        "    Locations are distance to the site centre and floor level. Damage source = nearest enemy shot (probable/ambiguous).",
        "    Wall hits = destruction updates on wall panels (one shotgun blast makes several); shots = decreases of the total ammo.",
    ]
    players = payload.get("players") or []
    side_of = {p.get("username"): role_of_team.get(p.get("teamIndex")) for p in players}
    operator_of = {p.get("username"): (p.get("operator") or {}).get("name") for p in players}
    tracks = {t["username"]: t.get("samples") or [] for t in payload.get("playerPositions") or []}

    # --- per-player event lists --------------------------------------------------
    events: dict[str, list[tuple[float | None, int, str]]] = defaultdict(list)  # (elapsed, order, text)
    order = 0

    def add(user: str | None, elapsed: float | None, text: str) -> None:
        nonlocal order
        if user is None:
            return
        order += 1
        events[user].append((elapsed, order, text))

    for e in payload.get("matchFeedback") or []:
        kind = e.get("type", {}).get("name")
        t = _elapsed_from_event(e) if e.get("timeInSeconds") is not None else None
        if kind == "Kill":
            victim, killer = e.get("target"), e.get("username")
            hs = " headshot" if e.get("headshot") else ""
            dist = ""
            where_k = where_v = ""
            if t is not None and killer in tracks and victim in tracks:
                a, b = _position_at(tracks[killer], t), _position_at(tracks[victim], t)
                if a and b:
                    dist = f", distance ~{math.hypot(a['x'] - b['x'], a['y'] - b['y']):.0f} m"
                if room_of:
                    ra, rb = (room_of(a) if a else None), (room_of(b) if b else None)
                    where_k = f" from {ra}" if ra else ""
                    where_v = f" in {rb}" if rb else ""
            add(killer, t, f"{_fmt_t(t)} kills {victim} ({operator_of.get(victim)}){hs}{dist}{where_k}")
            add(victim, t, f"{_fmt_t(t)} dies to {killer} ({operator_of.get(killer)}){hs}{dist}{where_v}")
        elif kind == "Death":
            add(e.get("username"), t, f"{_fmt_t(t)} dies without a killer (fall / own gadget)")
        elif kind == "Downed":
            add(e.get("username"), t, f"{_fmt_t(t)} is downed (DBNO)")
        elif kind == "Revived":
            add(e.get("username"), t, f"{_fmt_t(t)} is revived")
        elif kind == "OperatorSwap":
            add(e.get("username"), t, f"{_fmt_t(t)} swaps to {(e.get('operator') or {}).get('name')}")
        elif kind in ("DefuserPlantStart", "DefuserPlantComplete", "DefuserDisableStart", "DefuserDisableComplete"):
            label = {
                "DefuserPlantStart": "starts planting",
                "DefuserPlantComplete": "PLANTS the defuser",
                "DefuserDisableStart": "starts defusing",
                "DefuserDisableComplete": "DEFUSES the defuser",
            }[kind]
            add(e.get("username"), t, f"{_fmt_t(t)} {label}")

    for h in payload.get("healthEvents") or []:
        t = _elapsed_from_event(h)
        user = h.get("username")
        if h.get("kind") == "damage":
            attacker = h.get("attacker")
            conf = {"probable": "probable", "ambiguous": "ambiguous"}.get(h.get("attribution") or "", "")
            src = f" from {attacker} ({conf})" if attacker else " (source unknown: melee / gadget / explosion)"
            add(user, t, f"{_fmt_t(t)} takes {h.get('amount')} damage{src}, {h.get('hpAfter')} HP left")
            if attacker:
                add(attacker, t, f"{_fmt_t(t)} hits {user} for {h.get('amount')} ({conf})")
        elif h.get("kind") == "heal" and (t is None or t >= 0):
            # preparation "heals" are the spawn / operator-swap refills, not heals
            add(user, t, f"{_fmt_t(t)} heals {h.get('amount')} to {h.get('hpAfter')} HP")

    loadout_of = {p.get("username"): p.get("loadout") or {} for p in players}
    swap_times: dict[str, list[float]] = defaultdict(list)
    for e in payload.get("matchFeedback") or []:
        if e.get("type", {}).get("name") == "OperatorSwap":
            t_swap = _elapsed_from_event(e)
            if t_swap is not None:
                swap_times[e.get("username")].append(t_swap)
    for d in payload.get("deployableEvents") or []:
        user = d.get("username")
        slot = d.get("slot") or d.get("kind")
        t = _elapsed_from_event(d)
        if slot == "drone" and t is not None and t < 0:
            # measured: the drone pool is re-written at every operator swap and at the end of
            # the preparation phase; only the first deployment in preparation is a real one
            if t > -2.0 or any(abs(t - ts) <= 1.5 for ts in swap_times.get(user, [])):
                continue
        item = (loadout_of.get(user, {}).get(slot) or {}).get("name") if slot in ("secondary_gadget", "operator_gadget") else None
        what = item or {"drone": "drone", "secondary_gadget": "secondary gadget", "operator_gadget": "operator gadget"}.get(slot, slot)
        verb = "places" if d.get("event") == "deployed" else "loses (destroyed or picked up)"
        add(user, t, f"{_fmt_t(t)} {verb} {what}")

    # reloads (magazine refilled; shell-by-shell reloads within 3 s are one reload)
    open_reloads: dict[tuple[str, int], list[Any]] = {}
    for m in payload.get("magazineEvents") or []:
        if not m.get("reload"):
            continue
        t = _elapsed_from_event(m)
        key = (m.get("username"), m.get("weapon"))
        current = open_reloads.get(key)
        if current and t is not None and current[1] is not None and t - current[1] <= 3.0:
            current[1], current[2] = t, m.get("rounds")
        else:
            open_reloads[key] = [t, t, m.get("rounds")]
            add(m.get("username"), t, "")  # placeholder, replaced below
    for (user, weapon), (t0, _, rounds) in open_reloads.items():
        events[user] = [e for e in events[user] if e[2] != ""]
        add(user, t0, f"{_fmt_t(t0)} reloads weapon {weapon} to {rounds} rounds")

    # shots: group bursts within 2 s
    by_user_shots: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for s in payload.get("shotEvents") or []:
        t = _elapsed_from_event(s)
        if t is not None:
            by_user_shots[s.get("username")].append((t, int(s.get("rounds") or 1)))
    for user, shots in by_user_shots.items():
        shots.sort()
        burst_start, burst_rounds, last_t = None, 0, None
        for t, rounds in shots + [(math.inf, 0)]:
            if burst_start is not None and (t - last_t > 2.0):
                add(user, burst_start, f"{_fmt_t(burst_start)} fires ({_plural(burst_rounds, 'round')})")
                burst_start, burst_rounds = None, 0
            if t == math.inf:
                break
            if burst_start is None:
                burst_start = t
            burst_rounds += rounds
            last_t = t

    # wall hits -> hole events (derive/holes.py): size ESTIMATED from the hit count
    by_user_holes: dict[str, int] = defaultdict(int)
    hits = []
    for d in payload.get("destructionEvents") or []:
        if d.get("username") and d.get("t") is not None:
            by_user_holes[d["username"]] += 1
            panel = d.get("panel") or {}
            hits.append({"t": float(d["t"]), "x": panel.get("x"), "y": panel.get("y"), "z": panel.get("z"), "username": d["username"], "large": bool(d.get("large"))})
    for hole in cluster_holes(hits):
        add(hole["username"], hole["t"], f"{_fmt_t(hole['t'], True)} makes {describe_hole(hole, room_of)}")

    # reinforcements attributed by the interaction end after the pool drop (decoder/interactions.py)
    for r in payload.get("reinforcementEvents") or []:
        if not r.get("username"):
            continue
        t = _elapsed_from_event(r)
        pos = r.get("position")
        room = room_of(pos) if room_of and pos else None
        where = f" in {room}" if room else (f" at {site.describe(pos).split(' (')[0]}" if pos and site.ok else "")
        others = [c for c in r.get("candidates") or [] if c != r["username"]]
        how = f"{r.get('confidence') or 'probable'}: interaction ended as the team pool dropped to {r.get('remaining')}"
        if others:
            how += f"; also possible: {', '.join(others)}"
        add(r["username"], t, f"{_fmt_t(t)} reinforces a wall{where} ({how})")

    # --- team block --------------------------------------------------------------
    pool = payload.get("reinforcements") or {}
    if pool.get("start") is not None:
        changes = [f"{_fmt_t(_elapsed_from_event(c))}" for c in pool.get("changes", []) if c.get("remaining") is not None]
        attributed = [r for r in payload.get("reinforcementEvents") or [] if r.get("username")]
        who = f"; {len(attributed)} attributed by the interaction end (probable)" if attributed else "; who: not attributable"
        lines.append(f"  DEFENSE: {pool.get('used')} of {pool.get('start')} reinforcements (team{who}) at {', '.join(changes)}")

    # --- players ------------------------------------------------------------------
    titles = {"Defense": "DEFENSE", "Attack": "ATTACK", None: "NO TEAM (reconnect / no header row)"}
    for side in ("Defense", "Attack", None):
        members = [p for p in players if side_of.get(p.get("username")) == side]
        if not members:
            continue
        lines.append(f"  {titles[side]}")
        for p in members:
            user = p.get("username")
            lo = p.get("loadout") or {}
            items = " / ".join((lo[k].get("name") or "unknown") for k in ("primary_weapon", "secondary_weapon", "operator_gadget", "secondary_gadget") if k in lo)
            samples = tracks.get(user, [])
            spawn = p.get("spawn") or "?"
            lines.append(f"    {user} ({operator_of.get(user)}) - spawn {spawn} - loadout: {items or 'unknown'}")
            evs = sorted(events.get(user, []), key=lambda x: (x[0] if x[0] is not None else math.inf, x[1]))
            prep = [e for e in evs if e[0] is not None and e[0] < 0]
            action = [e for e in evs if e[0] is None or e[0] >= 0]
            prep_moves = _movement_lines([s for s in samples if s.get("t") is not None and s["t"] < 0], site)
            action_moves = _movement_lines([s for s in samples if s.get("t") is not None and s["t"] >= 0], site)
            lines.append("      Preparation:")
            if prep_moves:
                lines.append("        Path: " + " > ".join(prep_moves))
            for _, _, text in prep:
                lines.append(f"        {text}")
            if not prep and not prep_moves:
                lines.append("        (nothing recorded)")
            lines.append("      Action:")
            if action_moves:
                lines.append("        Path: " + " > ".join(action_moves))
            for _, _, text in action:
                lines.append(f"        {text}")
            dist = _distance(samples)
            shots = sum(r for _, r in by_user_shots.get(user, []))
            holes = by_user_holes.get(user, 0)
            dealt = sum(int(h.get("amount") or 0) for h in payload.get("healthEvents") or [] if h.get("kind") == "damage" and h.get("attacker") == user and h.get("attribution") == "probable")
            taken = sum(int(h.get("amount") or 0) for h in payload.get("healthEvents") or [] if h.get("kind") == "damage" and h.get("username") == user)
            lines.append(f"      Total: {_plural(shots, 'shot')}, {dealt} damage dealt (probable), {taken} taken, {_plural(holes, 'wall hit')}, ~{dist:.0f} m travelled")
    return lines


def render_match(payloads: Iterable[dict[str, Any]], room_of: Callable[[dict[str, Any]], str | None] | None = None) -> str:
    out: list[str] = []
    for payload in payloads:
        out.extend(render_round(payload, room_of))
        out.append("")
    return "\n".join(out)
