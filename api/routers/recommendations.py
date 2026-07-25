"""GET /recommendations"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from api import data
from api.ml.recommend import recommend
from api.schemas import RecommendationRow

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("", response_model=list[RecommendationRow], deprecated=True)
def get_recommendations(
    team_id: str = Query(..., description="Target team id"),
    player_id: str | None = Query(None, description="Optional reference player id"),
    top_k: int = Query(10, ge=1, le=50),
):
    team = data.get_team(team_id)
    if not team:
        raise HTTPException(404, f"Team '{team_id}' not found")

    reference = data.get_player(player_id) if player_id else None
    players = data.players()
    return recommend(players, team, reference_player=reference, top_k=top_k)
