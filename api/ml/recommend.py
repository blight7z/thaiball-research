"""
Alternative recommendations.

Given a target team and (optionally) a reference player, rank the player pool
by a blend of:
  - style similarity to the reference player (cosine over style axes), and
  - predicted fit score for the target team.

If no reference player is supplied we simply rank by predicted fit.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from api.ml.predict import predict_player_team
from api.ml.style import AXES, player_style_axes


def _axis_vector(d: dict[str, float]) -> np.ndarray:
    return np.array([d.get(k, 0.0) for k in AXES], dtype=float)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def recommend(
    players: list[dict[str, Any]],
    team: dict[str, Any],
    *,
    reference_player: dict[str, Any] | None = None,
    top_k: int = 10,
) -> list[dict[str, Any]]:
    ref_vec = _axis_vector(player_style_axes(reference_player)) if reference_player else None

    team_name = team.get("name")
    rows: list[dict[str, Any]] = []
    for p in players:
        # Exclude players already on the target team — they can't be transfer targets.
        if team_name and (p.get("new_team") or "") == team_name:
            continue
        try:
            pred = predict_player_team(p, team)
        except Exception:
            continue  # skip players we can't score
        sim = _cosine(ref_vec, _axis_vector(pred["style_axes"]["player"])) if ref_vec is not None else None
        rows.append({
            "id": p.get("id"),
            "name": p.get("name", "?"),
            "position": p.get("position", "?"),
            "nationality": p.get("nationality"),
            "age": p.get("age"),
            "similarity": round(sim * 100.0, 1) if sim is not None else None,
            "predicted_fit": pred["overall_score"],
            "goal_contributions_per90": pred["goal_contributions_per90"],
        })

    # Rank: predicted fit primarily; when a reference exists, blend 60% fit / 40% similarity.
    def rank_key(r: dict[str, Any]) -> float:
        fit = r["predicted_fit"]
        if r["similarity"] is None:
            return fit
        return 0.6 * fit + 0.4 * r["similarity"]

    rows.sort(key=rank_key, reverse=True)

    ranked: list[dict[str, Any]] = []
    for i, r in enumerate(rows[:top_k], start=1):
        r["rank"] = i
        ranked.append(r)
    return ranked
