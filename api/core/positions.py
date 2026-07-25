"""
Canonical position normalizer.

Maps the heterogeneous raw position names found in the player pool
(Fotmob, manual entry, etc.) to a single short code per role.

Usage:
    from api.core.positions import normalize_position, ALL_POSITIONS

    normalize_position("Left Winger")   -> "LW"
    normalize_position("forward")         -> "ST"
    normalize_position("midfielder")      -> "AM"
    normalize_position("defender")        -> "defender"  (pass-through)
"""
from __future__ import annotations

# ── Mapping: every known raw variant → short code ──────────────────────
_POSITION_MAP: dict[str, str] = {
    # Strikers / forwards
    "striker": "ST",
    "forward": "ST",
    "centre-forward": "ST",
    "centre forward": "ST",
    "center-forward": "ST",
    "center forward": "ST",
    "st": "ST",
    # Second strikers
    "second striker": "SS",
    "ss": "SS",
    # Left side
    "left winger": "LW",
    "left midfielder": "LW",
    "lw": "LW",
    "left midfield": "LW",
    # Right side
    "right winger": "RW",
    "right midfielder": "RW",
    "rw": "RW",
    "right midfield": "RW",
    # Attacking midfielders
    "attacking midfielder": "AM",
    "attacking midfield": "AM",
    "midfielder": "AM",
    "amf": "AM",
    "am": "AM",
    "attacking mid": "AM",
    # Central midfielders
    "central midfielder": "CM",
    "central mid": "CM",
    "cm": "CM",
}

# ── Ordered list of the standard short codes (for UI filters etc.) ─────
ALL_POSITIONS: list[str] = ["ST", "SS", "LW", "RW", "AM", "CM"]

# ── Short code → display label (optional, for tooltips) ───────────────
POSITION_DISPLAY: dict[str, str] = {
    "ST": "Striker",
    "SS": "Second Striker",
    "LW": "Left Winger",
    "RW": "Right Winger",
    "AM": "Attacking Midfielder",
    "CM": "Central Midfielder",
}


def normalize_position(pos: str | None) -> str:
    """Return the canonical short code for a raw position string.

    Case-insensitive. Unknown positions are returned as-is (e.g. "defender",
    "Goalkeeper").
    """
    if not pos:
        return "—"
    return _POSITION_MAP.get(pos.lower().strip(), pos.strip())


def is_attacking_position(pos: str | None) -> bool:
    """True if the position falls within the scouting scope (ST/SS/LW/RW/AM)."""
    code = normalize_position(pos)
    return code in ("ST", "SS", "LW", "RW", "AM")
