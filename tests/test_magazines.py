"""Magazine timeline: every magazine write per weapon, reload transients folded."""

from r6analytics.decoder.framing import TAG_ENTITY_FIELD, TAG_FIELD
from r6analytics.decoder.weapons import MAGAZINE_FIELD, RESERVE_FIELD, decode_magazines

WEAPON = 0x00000000F0001234
PLAYER = 0x00000000F0000001


class _Owners:
    def owner(self, entity, players):
        return (PLAYER if entity == WEAPON else None, ())


def _chain(entity: int, magazine: int, reserve: int) -> bytes:
    return (
        bytes((TAG_ENTITY_FIELD,)) + entity.to_bytes(8, "little")
        + MAGAZINE_FIELD + b"\x04" + magazine.to_bytes(4, "little", signed=True)
        + bytes((TAG_FIELD,)) + RESERVE_FIELD + b"\x04" + reserve.to_bytes(4, "little", signed=True)
    )


def test_decode_magazines_keeps_values_and_marks_reloads():
    payload = b"\x00" * 16 + _chain(WEAPON, 30, 120) + b"\x00" * 7 + _chain(WEAPON, 25, 115) + b"\x00" * 5
    payload += _chain(WEAPON, 1, 115) + b"\x00" * 3 + _chain(WEAPON, 30, 115) + b"\x00" * 9 + _chain(WEAPON, 28, 113)
    writes = decode_magazines(payload, frozenset({PLAYER}), _Owners())
    assert [(w.rounds, w.reload) for w in writes] == [(30, False), (25, False), (30, True), (28, False)]
    assert all(w.player_entity_id == PLAYER and w.weapon_entity_id == WEAPON for w in writes)
    assert writes[0].offset < writes[1].offset < writes[2].offset < writes[3].offset
    # an unowned weapon yields nothing
    assert decode_magazines(_chain(0xF0009999, 30, 1), frozenset({PLAYER}), _Owners()) == ()
