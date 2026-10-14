"""Per-round, per-player text protocol: who did what, when, where (``r6a protocol``).

Built from the own decoder's round payload only. Meant for the local operator:
real usernames, every decoded fact, and an explicit marker on everything that is
estimated or probable:

* ``~t`` times come from the estimated movement clock (docs/REPLAY_FORMAT.md 14.4);
* ``(wahrscheinlich)`` / ``(unklar)`` mark damage attribution by nearest enemy shot (11.13);
* positions are given as distance to the site and floor level, because the
  current build does not record room names (13, 14.6).
"""

from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Iterable

ACTION_CLOCK = 180
PREP_CLOCK = 45
FLOOR_HEIGHT = 3.0
#: Distance bands to the site centre (mean of the defenders' spawn positions).
ZONES = ((8.0, "am Site"), (18.0, "nahe Site"), (35.0, "mittlere Distanz"), (math.inf, "weit weg"))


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
        return f"{prefix}Post-Plant {_clock(ACTION_CLOCK + PREP_CLOCK - elapsed)}"
    return f"{prefix}{_clock(ACTION_CLOCK - elapsed)}"


class _Site:
    """Site centre and floor from the defenders' spawn positions."""

    def __init__(self, payload: dict[str, Any]) -> None:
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
        if not self.ok:
            return f"x {sample['x']:.0f} y {sample['y']:.0f} z {sample['z']:.0f}"
        d = math.hypot(sample["x"] - self.x, sample["y"] - self.y)
        level = round((sample["z"] - self.z) / FLOOR_HEIGHT)
        floor = "Site-Ebene" if level == 0 else (f"{level:+d} Ebene" if abs(level) == 1 else f"{level:+d} Ebenen")
        zone = next(label for limit, label in ZONES if d < limit)
        return f"{zone} ({d:.0f} m, {floor})"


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


def render_round(payload: dict[str, Any]) -> list[str]:
    teams = payload.get("teams") or []
    role_of_team = {i: t.get("role") for i, t in enumerate(teams)}
    winner = next((t for t in teams if t.get("won")), None)
    outcome = "unbekannt"
    if winner:
        outcome = {"Attack": "Angriff gewinnt", "Defense": "Verteidigung gewinnt"}.get(winner.get("role"), "?")
        if winner.get("winCondition"):
            outcome += f" ({winner['winCondition']})"
    number = int(payload.get("roundNumber") or 0) + 1
    site = _Site(payload)
    clock = payload.get("movementClock") or {}
    lines = [
        f"=== Runde {number} | {(payload.get('map') or {}).get('name')} | Site {payload.get('site')} | {outcome}",
        f"    Zeiten mit ~ sind geschätzt (Bewegungsuhr aus {clock.get('anchors', 0)} Ankern); Räume werden auf diesem Build nicht aufgezeichnet,",
        "    Orte sind Abstand zur Site-Mitte und Ebene. Schadensquelle = nächster gegnerischer Schuss (wahrscheinlich/unklar).",
        "    Wandtreffer = Zerstörungs-Updates an Wandpaneelen (ein Schrotschuss erzeugt mehrere); Schüsse = Abnahme der Gesamtmunition.",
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
            hs = " Kopfschuss" if e.get("headshot") else ""
            dist = ""
            if t is not None and killer in tracks and victim in tracks:
                a, b = _position_at(tracks[killer], t), _position_at(tracks[victim], t)
                if a and b:
                    dist = f", Abstand ~{math.hypot(a['x'] - b['x'], a['y'] - b['y']):.0f} m"
            add(killer, t, f"{_fmt_t(t)} tötet {victim} ({operator_of.get(victim)}){hs}{dist}")
            add(victim, t, f"{_fmt_t(t)} stirbt durch {killer} ({operator_of.get(killer)}){hs}{dist}")
        elif kind == "Death":
            add(e.get("username"), t, f"{_fmt_t(t)} stirbt ohne Gegner (Sturz/eigenes Gadget)")
        elif kind == "Downed":
            add(e.get("username"), t, f"{_fmt_t(t)} wird DBNO")
        elif kind == "Revived":
            add(e.get("username"), t, f"{_fmt_t(t)} wird wiederbelebt")
        elif kind == "OperatorSwap":
            add(e.get("username"), t, f"{_fmt_t(t)} wechselt auf {(e.get('operator') or {}).get('name')}")
        elif kind in ("DefuserPlantStart", "DefuserPlantComplete", "DefuserDisableStart", "DefuserDisableComplete"):
            label = {
                "DefuserPlantStart": "beginnt zu planten",
                "DefuserPlantComplete": "PLANTET den Defuser",
                "DefuserDisableStart": "beginnt den Defuser zu entschärfen",
                "DefuserDisableComplete": "ENTSCHÄRFT den Defuser",
            }[kind]
            add(e.get("username"), t, f"{_fmt_t(t)} {label}")

    for h in payload.get("healthEvents") or []:
        t = _elapsed_from_event(h)
        user = h.get("username")
        if h.get("kind") == "damage":
            attacker = h.get("attacker")
            conf = {"probable": "wahrscheinlich", "ambiguous": "unklar"}.get(h.get("attribution") or "", "")
            src = f" von {attacker} ({conf})" if attacker else " (Quelle unbekannt: Nahkampf/Gadget/Explosion)"
            add(user, t, f"{_fmt_t(t)} nimmt {h.get('amount')} Schaden{src}, {h.get('hpAfter')} HP übrig")
            if attacker:
                add(attacker, t, f"{_fmt_t(t)} trifft {user} für {h.get('amount')} ({conf})")
        elif h.get("kind") == "heal" and (t is None or t >= 0):
            # preparation "heals" are the spawn / operator-swap refills, not heals
            add(user, t, f"{_fmt_t(t)} heilt {h.get('amount')} auf {h.get('hpAfter')} HP")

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
        what = item or {"drone": "Drohne", "secondary_gadget": "Sekundär-Gadget", "operator_gadget": "Operator-Gadget"}.get(slot, slot)
        verb = "setzt" if d.get("event") == "deployed" else "verliert (zerstört oder aufgehoben)"
        add(user, t, f"{_fmt_t(t)} {verb} {what}")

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
                add(user, burst_start, f"{_fmt_t(burst_start)} schießt ({burst_rounds} Schuss)")
                burst_start, burst_rounds = None, 0
            if t == math.inf:
                break
            if burst_start is None:
                burst_start = t
            burst_rounds += rounds
            last_t = t

    # wall hits: group within 5 s of estimated time
    by_user_holes: dict[str, list[tuple[float, bool]]] = defaultdict(list)
    for d in payload.get("destructionEvents") or []:
        if d.get("username") and d.get("t") is not None:
            by_user_holes[d["username"]].append((float(d["t"]), bool(d.get("large"))))
    for user, holes in by_user_holes.items():
        holes.sort()
        start, n, large, last_t = None, 0, 0, None
        for t, big in holes + [(math.inf, False)]:
            if start is not None and (t - last_t > 5.0):
                kind = " (Breach/Shotgun)" if large else ""
                add(user, start, f"{_fmt_t(start, True)} macht {n} Wandtreffer{kind}")
                start, n, large = None, 0, 0
            if t == math.inf:
                break
            if start is None:
                start = t
            n += 1
            large += big
            last_t = t

    # --- team block --------------------------------------------------------------
    pool = payload.get("reinforcements") or {}
    if pool.get("start") is not None:
        changes = [f"{_fmt_t(_elapsed_from_event(c))}" for c in pool.get("changes", []) if c.get("remaining") is not None]
        lines.append(f"  VERTEIDIGUNG: {pool.get('used')} von {pool.get('start')} Verstärkungen (Team; wer: nicht aufgezeichnet) um {', '.join(changes)}")

    # --- players ------------------------------------------------------------------
    titles = {"Defense": "VERTEIDIGUNG", "Attack": "ANGRIFF", None: "OHNE TEAMZUORDNUNG (Reconnect / kein Header-Eintrag)"}
    for side in ("Defense", "Attack", None):
        members = [p for p in players if side_of.get(p.get("username")) == side]
        if not members:
            continue
        lines.append(f"  {titles[side]}")
        for p in members:
            user = p.get("username")
            lo = p.get("loadout") or {}
            items = " / ".join((lo[k].get("name") or "unbekannt") for k in ("primary_weapon", "secondary_weapon", "operator_gadget", "secondary_gadget") if k in lo)
            samples = tracks.get(user, [])
            spawn = p.get("spawn") or "?"
            lines.append(f"    {user} ({operator_of.get(user)}) - Spawn {spawn} - Loadout: {items or 'unbekannt'}")
            evs = sorted(events.get(user, []), key=lambda x: (x[0] if x[0] is not None else math.inf, x[1]))
            prep = [e for e in evs if e[0] is not None and e[0] < 0]
            action = [e for e in evs if e[0] is None or e[0] >= 0]
            prep_moves = _movement_lines([s for s in samples if s.get("t") is not None and s["t"] < 0], site)
            action_moves = _movement_lines([s for s in samples if s.get("t") is not None and s["t"] >= 0], site)
            lines.append("      Vorbereitung:")
            if prep_moves:
                lines.append("        Weg: " + " > ".join(prep_moves))
            for _, _, text in prep:
                lines.append(f"        {text}")
            if not prep and not prep_moves:
                lines.append("        (nichts aufgezeichnet)")
            lines.append("      Aktion:")
            if action_moves:
                lines.append("        Weg: " + " > ".join(action_moves))
            for _, _, text in action:
                lines.append(f"        {text}")
            dist = _distance(samples)
            shots = sum(r for _, r in by_user_shots.get(user, []))
            holes = len(by_user_holes.get(user, []))
            dealt = sum(int(h.get("amount") or 0) for h in payload.get("healthEvents") or [] if h.get("kind") == "damage" and h.get("attacker") == user and h.get("attribution") == "probable")
            taken = sum(int(h.get("amount") or 0) for h in payload.get("healthEvents") or [] if h.get("kind") == "damage" and h.get("username") == user)
            lines.append(f"      Summe: {shots} Schuss, {dealt} Schaden verursacht (wahrscheinlich), {taken} erlitten, {holes} Wandtreffer, ~{dist:.0f} m Weg")
    return lines


def render_match(payloads: Iterable[dict[str, Any]]) -> str:
    out: list[str] = []
    for payload in payloads:
        out.extend(render_round(payload))
        out.append("")
    return "\n".join(out)
