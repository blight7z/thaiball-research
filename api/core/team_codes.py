"""Short display codes for team badges (team logos are not served)."""
from __future__ import annotations

import re
from typing import Any

TEAM_SHORT_CODES: dict[str, str] = {
    "ayutthaya-united-fc": "AYU",
    "bangkok-united": "BKU",
    "bg-pathum-united": "BGP",
    "buriram-united": "BRU",
    "chiangrai-united": "CRU",
    "chonburi-fc": "CBI",
    "kanchanaburi-power": "KCP",
    "lamphun-warrior": "LPW",
    "muang-thong-united": "MTU",
    "nakhon-ratchasima-fc": "NRS",
    "port-fc": "POR",
    "prachuap-fc": "PRC",
    "ratchaburi-fc": "RBR",
    "rayong-fc": "RYG",
    "sukhothai-fc": "SKT",
    "uthai-thani-fc": "UTT",
}


def team_short_code(team: dict[str, Any]) -> str:
    """Return the curated code, or the first three letters of the name."""
    code = TEAM_SHORT_CODES.get(str(team.get("id", "")))
    if code:
        return code
    letters = re.sub(r"[^A-Za-z]", "", str(team.get("name", "")))
    return (letters[:3] or "?").upper()
