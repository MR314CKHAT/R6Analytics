"""Decoder-layer error types.

Every error here means "we do not know", never "we guessed". Callers are expected
to surface the accompanying data-quality flag rather than a value.
"""

from __future__ import annotations


class RecFormatError(Exception):
    """The `.rec` container could not be decoded as documented."""


class RecIntegrityError(RecFormatError):
    """The container decoded, but a structural invariant was violated."""


class DecoderUnavailableError(Exception):
    """A decoder cannot run because a required capability is missing."""
