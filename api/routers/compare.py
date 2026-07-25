"""Compare players: side-by-side stats, radar, percentiles, predictions, similarity."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Query

from api import data
from api.ml import percentiles, similarity
from api.ml.predict import predict_player_team
from api.ml.style import player_style_axes
from api.schemas import (
    CandidateComparison,
    ImprovementRow,
    MetricPair,
    PlayerComparison,
    PlayerStatBlock,
    PredictionSummary,
)

logger = logging.getLogger("api.compare")

router = APIRouter(prefix="/compare", tags=["compare"])

# Key metrics for the side-by-side comparison (subset of KEY_METRICS).
COMPARE_METRICS: list[tuple[str, str]] = [
    ("before_goals_per90", "Goals per 90"),
    ("before_assists_per90", "Assists per 90"),
    ("before_goal_involvement", "Goal Involvement per 90"),
    ("before_shots_on_target_per90", "Shots on Target per 90"),
    ("before_dribbles_per90", "Dribbles per 90"),
    ("before_dribbles_success_rate", "Dribble Success %"),
    ("before_chances_created_per90", "Chances Created per 90"),
    ("before_touches_in_opposition_box_per90", "Box Touches per 90"),
    ("before_accurate_passes_per90", "Accurate Passes per 90"),
    ("before_pass_accuracy", "Pass Accuracy %"),
    ("before_accurate_long_balls_per90", "Long Balls per 90"),
    ("before_successful_crosses_per90", "Crosses per 90"),
    ("before_recoveries_per90", "Recoveries per 90"),
    ("before_tackles_per90", "Tackles per 90"),
    ("before_interceptions_per90", "Interceptions per 90"),
    ("before_fouls_won_per90", "Fouls Won per 90"),
    ("before_aerials_won_per90", "Aerials Won per 90"),
]


def _fnum(v) -> float | None:
    if v is None:
        return None
    try:
        import math
        x = float(v)
        return None if math.isnan(x) else x
    except (TypeError, ValueError):
        return None


def _stat_block(p: dict) -> PlayerStatBlock:
    return PlayerStatBlock(
        id=p["id"],
        name=p.get("name", "?"),
        position=p.get("position"),
        age=_fnum(p.get("age")),
        nationality=p.get("nationality"),
        preferred_foot=p.get("preferred_foot"),
        height_cm=_fnum(p.get("height_cm")),
        market_value_eur=_fnum(p.get("market_value_eur")),
        market_value_text=p.get("market_value_text"),
        minutes_played=_fnum(p.get("before_minutes")),
        matches=_fnum(p.get("before_matches")),
        old_club=p.get("old_club"),
        old_league=p.get("old_league"),
    )


def _metric_pairs(pa: dict, pb: dict) -> list[MetricPair]:
    pairs: list[MetricPair] = []
    pcts_a = percentiles.player_percentiles(pa)
    pcts_b = percentiles.player_percentiles(pb)
    for metric, label in COMPARE_METRICS:
        pairs.append(MetricPair(
            metric=metric,
            label=label,
            value_a=_fnum(pa.get(metric)),
            value_b=_fnum(pb.get(metric)),
            percentile_a=pcts_a.get(metric),
            percentile_b=pcts_b.get(metric),
        ))
    return pairs


# ---------------------------------------------------------------------------
# Feature 1 — Compare Players
# ---------------------------------------------------------------------------
@router.get("/players", response_model=PlayerComparison)
def compare_players(
    a: str = Query(..., description="Player A id"),
    b: str = Query(..., description="Player B id"),
    team_id: str | None = Query(None, description="Optional target team for predictions"),
) -> PlayerComparison:
    pa = data.get_player(a)
    pb = data.get_player(b)
    if not pa:
        raise HTTPException(404, f"Player A '{a}' not found")
    if not pb:
        raise HTTPException(404, f"Player B '{b}' not found")

    team = data.get_team(team_id) if team_id else None
    if team_id and not team:
        raise HTTPException(404, f"Team '{team_id}' not found")

    # Radar axes (6 style axes, 0-100)
    axes_a = player_style_axes(pa)
    axes_b = player_style_axes(pb)

    # Metric pairs + percentiles
    metrics = _metric_pairs(pa, pb)

    # Similarity scores
    style_sim = similarity.style_similarity(pa, pb)
    prof_sim = similarity.profile_similarity(pa, pb)

    # Predictions (when team selected)
    preds: dict[str, PredictionSummary] | None = None
    recommendation: str | None = None
    if team is not None:
        pred_a = pred_b = None
        try:
            pred_a = predict_player_team(pa, team)
        except Exception:
            pass
        try:
            pred_b = predict_player_team(pb, team)
        except Exception:
            pass

        preds = {}
        if pred_a:
            preds["player_a"] = PredictionSummary(
                minutes_ratio=pred_a["minutes_ratio"],
                starts_ratio=pred_a["starts_ratio"],
                goal_contributions_per90=pred_a["goal_contributions_per90"],
                overall_score=pred_a["overall_score"],
                score_band=pred_a["score_band"],
                tactical_fit=pred_a["tactical_fit"],
            )
        if pred_b:
            preds["player_b"] = PredictionSummary(
                minutes_ratio=pred_b["minutes_ratio"],
                starts_ratio=pred_b["starts_ratio"],
                goal_contributions_per90=pred_b["goal_contributions_per90"],
                overall_score=pred_b["overall_score"],
                score_band=pred_b["score_band"],
                tactical_fit=pred_b["tactical_fit"],
            )

        # Recommendation
        score_a = (pred_a or {}).get("overall_score", 0)
        score_b = (pred_b or {}).get("overall_score", 0)
        diff = abs(score_a - score_b)
        if diff < 3:
            recommendation = (
                f"Both players show comparable predicted adaptation to "
                f"{team.get('name', 'the target team')} (Score A: {score_a:.0f}, "
                f"Score B: {score_b:.0f}). Neither has a clear advantage."
            )
        elif score_a > score_b:
            recommendation = (
                f"{pa.get('name')} is predicted to adapt better to "
                f"{team.get('name', 'the target team')} (Score {score_a:.0f} vs "
                f"{score_b:.0f})."
            )
        else:
            recommendation = (
                f"{pb.get('name')} is predicted to adapt better to "
                f"{team.get('name', 'the target team')} (Score {score_b:.0f} vs "
                f"{score_a:.0f})."
            )

    return PlayerComparison(
        player_a=_stat_block(pa),
        player_b=_stat_block(pb),
        radar_axes={
            "player_a": {k: round(v, 1) for k, v in axes_a.items()},
            "player_b": {k: round(v, 1) for k, v in axes_b.items()},
        },
        metrics=metrics,
        similarity_score=prof_sim["overall"],
        style_similarity=style_sim,
        predictions=preds,
        recommendation=recommendation,
    )


# ---------------------------------------------------------------------------
# Feature 7 — Candidate vs Current Player
# ---------------------------------------------------------------------------
@router.post("/candidate-vs-current", response_model=CandidateComparison)
def candidate_vs_current(
    body: dict,
) -> CandidateComparison:
    team_id = body.get("team_id")
    current_id = body.get("current_player_id")
    candidate_id = body.get("candidate_player_id")

    if not all([team_id, current_id, candidate_id]):
        raise HTTPException(400, "team_id, current_player_id, and candidate_player_id are required")

    team = data.get_team(team_id)
    if not team:
        raise HTTPException(404, f"Team '{team_id}' not found")
    current = data.get_player(current_id)
    if not current:
        raise HTTPException(404, f"Current player '{current_id}' not found")
    candidate = data.get_player(candidate_id)
    if not candidate:
        raise HTTPException(404, f"Candidate player '{candidate_id}' not found")

    # Base comparison (with team for predictions)
    comparison = compare_players(a=current_id, b=candidate_id, team_id=team_id)

    # --- Improvement analysis ---
    improvement: list[ImprovementRow] = []
    # For key stats: compare candidate vs current
    stat_keys = list(dict(COMPARE_METRICS).keys())
    for metric in stat_keys:
        cur_val = _fnum(current.get(metric))
        cand_val = _fnum(candidate.get(metric))
        label = dict(COMPARE_METRICS).get(metric, metric)

        # Determine if higher is better (most are, except maybe some defensive)
        higher_is_better = True

        if cur_val is not None and cand_val is not None and cur_val != 0:
            delta_pct = (cand_val - cur_val) / abs(cur_val) * 100
            direction = "up" if delta_pct > 1 else "down" if delta_pct < -1 else "flat"
            positive = (delta_pct > 0) if higher_is_better else (delta_pct < 0)
        elif cur_val is None and cand_val is not None:
            delta_pct = None
            direction = "up"
            positive = True
        else:
            delta_pct = None
            direction = "flat"
            positive = False

        improvement.append(ImprovementRow(
            metric=metric,
            label=label,
            current=cur_val,
            candidate=cand_val,
            delta_pct=round(delta_pct, 1) if delta_pct is not None else None,
            direction=direction,
            positive=positive,
        ))

    # Prediction improvement
    preds = comparison.predictions or {}
    pred_cur = preds.get("current_player") or preds.get("player_a")
    pred_cand = preds.get("candidate_player") or preds.get("player_b")
    if pred_cur and pred_cand:
        for key, label in [
            ("overall_score", "Overall Adaptation Score"),
            ("goal_contributions_per90", "Goal Contributions per 90"),
            ("minutes_ratio", "Minutes Ratio"),
        ]:
            cv = getattr(pred_cur, key)
            cndv = getattr(pred_cand, key)
            if cv is not None and cndv is not None and cv != 0:
                dp = (cndv - cv) / abs(cv) * 100
                improvement.append(ImprovementRow(
                    metric=key,
                    label=label,
                    current=cv,
                    candidate=cndv,
                    delta_pct=round(dp, 1),
                    direction="up" if dp > 1 else "down" if dp < -1 else "flat",
                    positive=dp > 0,
                ))

    # --- Replacement verdict ---
    positive_improvements = [r for r in improvement if r.positive and r.direction != "flat"]
    positive_count = len(positive_improvements)
    # Weight: prediction improvements count double
    pred_improvements = [r for r in positive_improvements if r.metric in
                         ("overall_score", "goal_contributions_per90", "minutes_ratio")]
    weighted_score = positive_count + len(pred_improvements)

    if weighted_score >= 8 or (pred_improvements and all(r.positive for r in pred_improvements)):
        verdict = "strong_upgrade"
    elif weighted_score >= 4:
        verdict = "marginal_upgrade"
    else:
        verdict = "not_recommended"

    # --- Similarity breakdown ---
    prof = similarity.profile_similarity(current, candidate)

    # --- AI report (offline deterministic) ---
    ai_report = _build_candidate_report(current, candidate, team, comparison, improvement, verdict)

    return CandidateComparison(
        team_id=team_id,
        current_player_id=current_id,
        candidate_player_id=candidate_id,
        comparison=comparison,
        improvement=improvement,
        replacement_verdict=verdict,
        similarity_breakdown=prof["groups"],
        ai_report=ai_report,
    )


def _build_candidate_report(
    current: dict, candidate: dict, team: dict,
    comparison: PlayerComparison,
    improvement: list[ImprovementRow],
    verdict: str,
) -> str:
    """Deterministic fallback for the candidate-vs-current AI report."""
    cur_name = current.get("name", "Current Player")
    cand_name = candidate.get("name", "Candidate")
    team_name = team.get("name", "the target team")

    verdict_label = {
        "strong_upgrade": "✅ **Strong Upgrade**",
        "marginal_upgrade": "🟨 **Marginal Upgrade**",
        "not_recommended": "❌ **Not Recommended**",
    }.get(verdict, "⚠️ No Verdict")

    # Collect notable improvements
    ups = [r for r in improvement if r.positive and r.delta_pct is not None and r.direction == "up"]
    downs = [r for r in improvement if r.positive and r.direction == "down"]
    downs_non = [r for r in improvement if not r.positive and r.direction in ("down", "up")]

    lines = [
        f"### Candidate vs Current Player Report",
        "",
        f"**Team:** {team_name}",
        f"**Current:** {cur_name} ({current.get('position')})",
        f"**Candidate:** {cand_name} ({candidate.get('position')})",
        "",
        f"**Style Similarity:** {comparison.style_similarity}% (6-axis cosine)",
        f"**Profile Similarity:** {comparison.similarity_score}%",
        "",
        f"## Verdict: {verdict_label}",
    ]

    if ups:
        lines += ["", "**Key improvements (candidate over current):**"]
        for r in sorted(ups, key=lambda x: -(x.delta_pct or 0))[:5]:
            lines.append(f"- **{r.label}**: +{r.delta_pct}% ({r.current} → {r.candidate})")

    if downs_non:
        lines += ["", "**Areas where the current player is stronger:**"]
        for r in sorted(downs_non, key=lambda x: abs(x.delta_pct or 0))[:3]:
            lines.append(f"- **{r.label}**: {r.delta_pct}% ({r.current} → {r.candidate})")

    if verdict == "strong_upgrade":
        lines += ["", f"{cand_name} is expected to significantly improve the squad quality."],
    elif verdict == "marginal_upgrade":
        lines += ["", f"{cand_name} offers only a slight statistical improvement over {cur_name}."],
    else:
        lines += ["", f"{cur_name} already performs at a comparable or higher level."]

    preds = comparison.predictions or {}
    pred_cand = preds.get("candidate_player") or preds.get("player_b")
    if pred_cand:
        lines += [
            "",
            f"**Candidate Predictions for {team_name}:**",
            f"- Overall Adaptation Score: {pred_cand.overall_score:.0f}/100 ({pred_cand.score_band})",
            f"- Predicted Minutes Ratio: {pred_cand.minutes_ratio:.2f}",
            f"- Predicted Starts Ratio: {pred_cand.starts_ratio:.2f}",
            f"- Predicted GC/90: {pred_cand.goal_contributions_per90:.3f}",
            f"- Tactical Fit: {pred_cand.tactical_fit:.0f}%",
        ]

    lines += ["", "*(สรุปจากหลักฐานและสูตรในระบบ ไม่ใช่การทำนายผลสำเร็จหลังย้ายทีม)*"]
    return "\n".join(lines)
