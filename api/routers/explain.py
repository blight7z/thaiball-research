"""POST /explain -> markdown explanation of a prediction."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from api import data
from api.core.config import get_settings
from api.core.gemini import explain_prediction, scouting_report
from api.core.rate_limit import enforce_llm_rate_limit, reserve_daily_llm_call
from api.ml.compatibility import compute_compatibility
from api.ml.percentiles import player_percentiles
from api.ml.predict import predict_player_team
from api.ml.similarity import similar_players
from api.schemas import ExplainRequest, ScoutingReport

router = APIRouter(prefix="/explain", tags=["explain"])


@router.post("", include_in_schema=False)
def explain(req: ExplainRequest, request: Request) -> dict:
    if not get_settings().enable_outcome_experiments:
        raise HTTPException(status_code=404, detail="Not found")
    enforce_llm_rate_limit(request)
    player = data.get_player(req.player_id)
    if not player:
        raise HTTPException(404, f"Player '{req.player_id}' not found")
    team = data.get_team(req.team_id)
    if not team:
        raise HTTPException(404, f"Team '{req.team_id}' not found")

    # Never trust client-supplied prediction values in a public explanation.
    # Recompute on the server so the narrative and model output cannot diverge.
    prediction = predict_player_team(player, team)
    context = {"player": player, "team": team, "prediction": prediction}
    markdown = explain_prediction(context, llm_allowed=reserve_daily_llm_call())
    return {"markdown": markdown, "is_mock": prediction.get("is_mock", False)}


@router.post("/report", response_model=ScoutingReport)
def scouting_report_route(req: ExplainRequest, request: Request) -> ScoutingReport:
    """Generate the full 9-section AI scouting report.

    `team_id` is optional. With a target team, the report is grounded in the
    current role-aware compatibility index. The report never presents that
    index as a probability of transfer success.
    """
    enforce_llm_rate_limit(request)
    player = data.get_player(req.player_id)
    if not player:
        raise HTTPException(404, f"Player '{req.player_id}' not found")

    team = data.get_team(req.team_id) if req.team_id else None

    percentiles = player_percentiles(player)
    similar = similar_players(req.player_id, top_k=5)
    compatibility = compute_compatibility(player, team) if team is not None else None

    context = {
        "player": player,
        "team": team,
        "compatibility": compatibility,
        "percentiles": percentiles,
        "similar_players": similar,
        "language": req.language,
    }
    result = scouting_report(context, llm_allowed=reserve_daily_llm_call())
    return ScoutingReport(
        player_id=req.player_id,
        team_id=req.team_id,
        sections=result["sections"],
        markdown=result["markdown"],
        is_mock=result["is_mock"],
    )
