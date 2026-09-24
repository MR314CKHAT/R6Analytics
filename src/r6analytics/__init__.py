"""r6analytics - competitive analytics engine for Rainbow Six Siege `.rec` files.

Unofficial project. Not affiliated with or endorsed by Ubisoft.

Layering (see docs/ARCHITECTURE.md):

    decoder/   our own .rec reader: container -> payload -> byte patterns -> records
    ingest/    parser-facing boundary (RawRound); reference parser is dev-only
    model/     normalized, parser-independent entities/events/facts
    normalize/ raw -> normalized round state and primitive events
    derive/    derived facts (trades, phases) and the spatial seam
    maps/      map/site/region abstraction
    roles/     per-round role definitions and detection
    metrics/   role metrics with capability requirements
    analysis/  orchestration into a machine-readable result
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
