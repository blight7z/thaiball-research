"""Explicitly separated experimental research endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from api import data
from api.ml.epl_outcome import epl_model_status, predict_epl_outlook
from api.schemas import EPLOutlookRequest


router = APIRouter(prefix="/experimental", tags=["experimental"])


@router.get("/epl-outlook/status")
def epl_outlook_status() -> dict[str, Any]:
    return epl_model_status()


@router.post("/epl-outlook")
def epl_outlook(req: EPLOutlookRequest) -> dict[str, Any]:
    player = data.get_player(req.player_id)
    if not player:
        raise HTTPException(status_code=404, detail=f"Player '{req.player_id}' not found")
    try:
        return predict_epl_outlook(player, req.target_season)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
