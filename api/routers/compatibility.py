"""
Team Compatibility Engine — API Router
=======================================

Endpoints:
  POST /compatibility/score         — Full compatibility analysis for a player-team pair
  GET  /compatibility/similar/{id}  — Top-K role-aware similar attackers
  GET  /compatibility/similarity/{id} — Detailed comparison table/radar payload
  GET  /compatibility/team-needs/{id} — Team gap analysis vs league average
  POST /compatibility/batch         — Ranked compatibility list for multiple players
"""
from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query

from api import data
from api.ml.compatibility import compute_compatibility, compute_team_needs
from api.ml.compatibility_report import build_compatibility_report
from api.ml.similar_compat import build_similarity_report, find_similar_players
from api.schemas import (
    BatchCompatibilityRequest,
    CompatibilityRequest,
)

logger = logging.getLogger("api.compatibility_router")

router = APIRouter(prefix="/compatibility", tags=["compatibility"])


# ---------------------------------------------------------------------------
# POST /compatibility/score
# ---------------------------------------------------------------------------
@router.post("/score")
def compatibility_score(req: CompatibilityRequest) -> dict[str, Any]:
    """
    Compute Tactical Requirement Fit for a player-team pair.

    Returns:
    - compatibility_score (0-100; Tactical Requirement Fit only)
    - verdict
    - components (role quality, readiness, and confidence are context only)
    - player_style_vector (8 role-cohort percentile axes)
    - team_style_vector (8 role-specific requirements)
    - dim_alignment (per-dimension comparison)
    - strengths / weaknesses
    """
    player = data.get_player(req.player_id)
    if not player:
        raise HTTPException(status_code=404, detail=f"Player '{req.player_id}' not found")

    team = data.get_team(req.team_id)
    if not team:
        raise HTTPException(status_code=404, detail=f"Team '{req.team_id}' not found")

    # — Core compatibility computation —
    result = compute_compatibility(player, team)

    return {
        "player_id": req.player_id,
        "team_id":   req.team_id,
        **result,
    }


@router.post("/report")
def compatibility_report(req: CompatibilityRequest) -> dict[str, str]:
    """Generate a deterministic report from the same v3 score shown in the UI."""
    player = data.get_player(req.player_id)
    if not player:
        raise HTTPException(status_code=404, detail=f"Player '{req.player_id}' not found")
    team = data.get_team(req.team_id)
    if not team:
        raise HTTPException(status_code=404, detail=f"Team '{req.team_id}' not found")
    result = compute_compatibility(player, team)
    return {"markdown": build_compatibility_report(player, team, result, language=req.language)}


# ---------------------------------------------------------------------------
# GET /compatibility/similar/{player_id}
# ---------------------------------------------------------------------------
@router.get("/similar/{player_id}")
def similar_players_compat(
    player_id: str,
    top_k: int = 5,
    team_id: str | None = None,
    max_market_value: float | None = Query(default=None, gt=0),
    budget_currency: Literal["EUR", "THB"] = "EUR",
) -> list[dict[str, Any]]:
    """
    Find the top-K players using role-cohort percentile profiles.

    If ``team_id`` is provided, each result also includes its team-fit score.
    """
    results = find_similar_players(
        player_id,
        top_k=min(top_k, 20),
        team_id=team_id,
        max_market_value=max_market_value,
        budget_currency=budget_currency,
    )
    if not results and not data.get_player(player_id):
        raise HTTPException(status_code=404, detail=f"Player '{player_id}' not found")
    return results


# ---------------------------------------------------------------------------
# GET /compatibility/similarity/{player_id}
# ---------------------------------------------------------------------------
@router.get("/similarity/{player_id}")
def similar_players_report(
    player_id: str,
    top_k: int = 5,
    team_id: str | None = None,
    max_market_value: float | None = Query(default=None, gt=0),
    budget_currency: Literal["EUR", "THB"] = "EUR",
) -> dict[str, Any]:
    """Detailed learned V3 similarity report for the comparison table and radar."""
    if team_id and not data.get_team(team_id):
        raise HTTPException(status_code=404, detail=f"Team '{team_id}' not found")
    report = build_similarity_report(
        player_id,
        top_k=min(max(top_k, 1), 20),
        team_id=team_id,
        max_market_value=max_market_value,
        budget_currency=budget_currency,
    )
    if report is None:
        raise HTTPException(status_code=404, detail=f"Player '{player_id}' not found")
    return report


# ---------------------------------------------------------------------------
# GET /compatibility/team-needs/{team_id}
# ---------------------------------------------------------------------------
@router.get("/team-needs/{team_id}")
def team_needs_compat(team_id: str) -> dict[str, Any]:
    """
    Analyse where a team falls below the league average and generate
    recruitment recommendations for each gap.
    """
    team = data.get_team(team_id)
    if not team:
        raise HTTPException(status_code=404, detail=f"Team '{team_id}' not found")

    all_teams = [
        row for row in data.teams()
        if str(row.get("league") or "").strip().lower()
        == str(team.get("league") or "").strip().lower()
        and str(row.get("season") or "").strip().lower()
        == str(team.get("season") or "").strip().lower()
    ]
    if len(all_teams) < 6:
        all_teams = data.teams()
    result = compute_team_needs(team, all_teams)

    return {
        "team_id":   team_id,
        "team_name": team.get("name", team_id),
        **result,
    }


# ---------------------------------------------------------------------------
# POST /compatibility/batch
# ---------------------------------------------------------------------------
@router.post("/batch")
def batch_compatibility(req: BatchCompatibilityRequest) -> list[dict[str, Any]]:
    """
    Compute compatibility scores for a list of player IDs against one team.

    Returns the list sorted by compatibility_score descending.
    """
    team = data.get_team(req.team_id)
    if not team:
        raise HTTPException(status_code=404, detail=f"Team '{req.team_id}' not found")

    results: list[dict[str, Any]] = []
    for pid in req.player_ids[:50]:  # cap at 50 to prevent abuse
        player = data.get_player(pid)
        if not player:
            continue
        try:
            compat = compute_compatibility(player, team)
            results.append({
                "player_id":          pid,
                "player_name":        player.get("name", pid),
                "position":           player.get("position"),
                "compatibility_score": compat["compatibility_score"],
                "verdict":            compat["verdict"],
                "style_similarity":   compat["components"]["style_similarity"],
                "quality_score":      compat["components"]["quality_score"],
                "adaptation_score":   compat["components"]["adaptation_score"],
            })
        except Exception as exc:
            logger.warning("Batch compat failed for player %s: %s", pid, exc)

    results.sort(key=lambda r: r["compatibility_score"], reverse=True)
    return results
