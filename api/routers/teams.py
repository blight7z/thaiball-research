"""GET /teams, GET /teams/{id}, GET /teams/{id}/players"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from api import data
from api.core.gemini import local_team_summary
from api.core.positions import normalize_position as _norm_pos
from api.core.team_codes import team_short_code

router = APIRouter(prefix="/teams", tags=["teams"])


@router.get("")
def list_teams() -> list[dict]:
    """All 16 Thai League teams (summary fields for selectors/cards)."""
    out = []
    for t in data.teams():
        out.append({
            "id": t["id"],
            "name": t["name"],
            "short_code": team_short_code(t),
            "color": t.get("color"),
            "average_possession": t.get("average_possession"),
            "goals_per_match": t.get("goals_per_match"),
            "fotmob_rating": t.get("fotmob_rating"),
        })
    return out


@router.get("/{team_id}")
def get_team(
    team_id: str,
    summary: bool = True,
    language: Literal["th", "en"] = Query(default="th"),
) -> dict:
    team = data.get_team(team_id)
    if not team:
        raise HTTPException(404, f"Team '{team_id}' not found")
    out = dict(team)
    out["short_code"] = team_short_code(team)
    if summary:
        # Team detail must remain instant and usable even when the optional
        # external AI provider is unavailable. Rich AI analysis belongs on an
        # explicit user action, not in this page's blocking data request.
        out["tactical_summary"] = local_team_summary(team, language)
    return out


@router.get("/{team_id}/players")
def get_team_players(team_id: str) -> list[dict]:
    """Players in the player pool whose new_team matches this team."""
    team = data.get_team(team_id)
    if not team:
        raise HTTPException(404, f"Team '{team_id}' not found")
    team_name = team["name"]
    roster: list[dict] = []
    for p in data.players():
        if p.get("new_team") != team_name:
            continue
        roster.append({
            "id": p["id"],
            "name": p.get("name"),
            "position": p.get("position"),
            "position_code": _norm_pos(p.get("position")),
            "all_positions": p.get("all_positions"),
            "age": p.get("age"),
            "nationality": p.get("nationality"),
            "quota_status": p.get("quota_status"),
            "preferred_foot": p.get("preferred_foot"),
            "market_value_eur": p.get("market_value_eur"),
            "market_value_text": p.get("market_value_text"),
            "old_club": p.get("old_club"),
        })
    # Sort: outfield positions first by a rough ordering, then by name
    pos_order = [
        "Goalkeeper", "Right Back", "Left Back", "Centre Back", "Center Back",
        "Defensive Midfielder", "Central Midfielder", "midfielder",
        "Attacking Midfielder", "Left Midfielder", "Right Midfielder",
        "Left Winger", "Right Winger", "Striker",
    ]

    def pos_rank(pos: str | None) -> int:
        if not pos:
            return 99
        for i, label in enumerate(pos_order):
            if label.lower() in pos.lower():
                return i
        return 50

    roster.sort(key=lambda p: (pos_rank(p.get("position")), p.get("name") or ""))
    return roster
