# Role Model

Ten canonical roles (project owner's model). **Operator != role**: the operator
table only supplies *candidates* (a prior); a role assignment must rest on
observed behaviour and is per-ROUND, per-PLAYER — never permanent.

Implemented in `src/r6analytics/roles/`:

| Role | Side | Status | Definition (objective) | Why not implemented (if declared only) |
|---|---|---|---|---|
| `hard_breacher` | attack | **implemented** | Convert a required breach into team advantage and integrate it into the execute | — |
| `shield_cheese` | attack | declared | Create safe space and information by being the first contact | needs damage/DBNO and utility events |
| `lurk` | attack | declared | Deny rotations and gather flank info away from the main push | needs positions |
| `execute_util` | attack | declared | Deliver execute utility onto site in the execute window | needs utility events |
| `space_taker` | attack | declared | Convert operator kit into controllable map space | needs positions |
| `extended_roamer` | defense | declared | Hold extended map control outside the site | needs positions over time |
| `lurk_roamer` | defense | declared | Delay and gather info from close-to-site positions | needs positions over time |
| `connector_player` | defense | declared | Link sites and rotations so info/support can flow | needs positions |
| `anchor` | defense | declared | Hold the site and convert utility into site survival | needs utility + damage events |
| `power_position` | defense | declared | Make a position itself costly to contest | needs utility placement + positions |

Connector Player is deliberately operator-agnostic (any operator can fill it).

## Hard Breacher — what the engine does today

Candidate prior: operators Ace / Thermite / Hibana
(`config/operators.toml [role_hints.hard_breacher]`, marked NOT measured).
Maverick is `hard_breach_enabler`, not a breacher.

For each round the engine emits `RoleAssignment`s with:

* `confidence = low` and `provisional = true` — because the replay build exposes
  NO gadget usage (`utility_events` unavailable): "did they actually breach" is
  not observable;
* `evidence`: the operator prior, plus kill-feed facts (death observed with
  clock value / survived round);
* `note` explaining exactly what would raise the confidence.

"Hard Breach Charge users" (secondary gadget) is explicitly unknown — which
attackers can carry it is not in the measured data, so it is not guessed
(`role_hints_meta` in config/operators.toml).

## Metrics of the role

Ten spec metrics exist in `metrics/hard_breacher.py`:

* **Computing**: breacher_survival, breacher_death_timing,
  breach_to_plant_relationship (correlation only — names the planter and
  whether it was the assigned breacher when `defuser_attribution` is verified,
  i.e. with the own decoder), role_confidence.
* **UNIMPLEMENTED** (definitions present, blocked on capabilities):
  breach_success_rate, effective_breach_rate, breach_timing,
  breach_to_execute_delay, team_utilization_of_breach, breach_failure_context,
  breacher_pressure_context.

The UNVALIDATED trade window (8 s) and the plant-coverage threshold (30%) live
in `config/default.toml` with rationale comments; every result repeats the
thresholds it used.
