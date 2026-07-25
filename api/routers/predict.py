"""POST /predict"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api import data
from api.ml.predict import predict_player_team
from api.schemas import PredictRequest, Prediction

router = APIRouter(prefix="/predict", tags=["predict"])


@router.post("", response_model=Prediction, deprecated=True)
def predict(req: PredictRequest):
    player = data.get_player(req.player_id)
    if not player:
        raise HTTPException(404, f"Player '{req.player_id}' not found")
    team = data.get_team(req.team_id)
    if not team:
        raise HTTPException(404, f"Team '{req.team_id}' not found")

    result = predict_player_team(player, team)
    result["player_id"] = req.player_id
    result["team_id"] = req.team_id
    return result
