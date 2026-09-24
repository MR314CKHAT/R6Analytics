"""Derived facts layer: computed from normalized events by named, configurable rules.

Contents:

* phases.py  - round phase timeline (preparation/action boundary + execute window)
* trade.py   - kill trades (configurable window, interpretation kept explicit)
* spatial.py - the documented spatial SEAM: declares what will be derivable once
               positions are decoded, and returns UNAVAILABLE until then.

Nothing here invents observables: every derived fact names its rule, thresholds
and input event ids (see model.facts.DerivedFact).
"""

from .phases import derive_phases
from .spatial import SpatialQuery, spatial_summary
from .trade import derive_trades

__all__ = ["derive_phases", "derive_trades", "spatial_summary", "SpatialQuery"]
