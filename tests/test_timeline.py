"""Clock model: preparation / action / post-plant classification (SYNTHETIC values).

Sequences mirror measured rounds (docs/REPLAY_FORMAT.md section 11.6) but are
written inline as test data.
"""

from __future__ import annotations

from r6analytics.config.loader import load_config
from r6analytics.model.events import ClockPhase
from r6analytics.model.quality import Flag
from r6analytics.normalize.timeline import ClockModel


def _model() -> ClockModel:
    return ClockModel(load_config().clock)


def test_prep_swap_then_action_kills() -> None:
    result = _model().classify([16, 11, 169, 154])
    assert [o.phase for o in result.observations] == [
        ClockPhase.PREPARATION,
        ClockPhase.PREPARATION,
        ClockPhase.ACTION,
        ClockPhase.ACTION,
    ]
    assert result.observations[2].elapsed_action_seconds == 11


def test_round_without_prep_events_is_on_the_action_clock() -> None:
    """Regression: kills in the last 45 s used to turn the whole round 'unknown'."""
    result = _model().classify([169, 135, 103, 40, 18])
    assert {o.phase for o in result.observations} == {ClockPhase.ACTION}
    assert Flag.CLOCK_UNKNOWN_PHASE not in result.flags


def test_values_that_only_fit_the_prep_clock_stay_unknown() -> None:
    result = _model().classify([30, 20])
    assert {o.phase for o in result.observations} == {ClockPhase.UNKNOWN}
    assert Flag.CLOCK_UNKNOWN_PHASE in result.flags


def test_post_plant_tail_is_its_own_phase_not_out_of_order() -> None:
    # measured shape (Villa R05): ... 29, 27, 8, plant at 0, then 38, 25
    clocks = [136, 115, 77, 71, 29, 27, 8, 0, 38, 25]
    result = _model().classify(clocks, plant_index=7)
    phases = [o.phase for o in result.observations]
    assert phases[:8] == [ClockPhase.ACTION] * 8
    assert phases[8:] == [ClockPhase.POST_PLANT] * 2
    assert Flag.CLOCK_OUT_OF_ORDER not in result.flags
    elapsed = [o.elapsed_action_seconds for o in result.observations]
    assert elapsed == sorted(elapsed), "elapsed time must stay monotonic across the plant"
    # plant at 0:00 -> post-plant elapsed is a lower bound
    assert result.observations[8].elapsed_action_seconds == 180 + (45 - 38)
    assert result.observations[8].elapsed_is_lower_bound


def test_plant_with_time_left_gives_exact_post_plant_elapsed() -> None:
    result = _model().classify([164, 91, 89, 30, 24], plant_index=2)
    assert result.observations[3].phase is ClockPhase.POST_PLANT
    assert result.observations[3].elapsed_action_seconds == (180 - 89) + (45 - 30)
    assert not result.observations[3].elapsed_is_lower_bound


def test_plant_jump_is_not_mistaken_for_the_prep_boundary() -> None:
    # no prep events; the 0 -> 44 restart after the plant is not a phase boundary
    result = _model().classify([120, 2, 44], plant_index=1)
    assert result.boundary_index is None
    assert [o.phase for o in result.observations] == [
        ClockPhase.ACTION,
        ClockPhase.ACTION,
        ClockPhase.POST_PLANT,
    ]


def test_genuine_out_of_order_inside_action_is_still_flagged() -> None:
    result = _model().classify([150, 120, 130])
    assert Flag.CLOCK_OUT_OF_ORDER in result.flags
