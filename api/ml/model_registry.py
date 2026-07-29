"""Product-facing policy for the final academic-demo scope.

Post-transfer outcome experiments remain reproducible in the repository but
are not part of the public product, report claim, or default API surface.
"""
from __future__ import annotations

from typing import Any

from api.ml.learned_similarity import model_status as learned_similarity_status


REGISTRY_VERSION = "final-research-scope-v2"

TARGETS: list[dict[str, Any]] = [
    {
        "key": "season_appearance_share",
        "label": "Season Appearance Share",
        "model": "RandomForest",
        "feature_set": "Top40",
        "training_scope": "EPL + Thai",
        "supported_destination": "EPL",
        "temporal_r2": 0.1599980591,
        "temporal_mae": 0.2308985673,
        "temporal_rmse": 0.2707886107,
        "temporal_spearman": 0.3988178710,
        "recommended": True,
    },
    {
        "key": "season_minutes_share",
        "label": "Season Minutes Share",
        "model": "RandomForest",
        "feature_set": "Top15",
        "training_scope": "EPL + Thai",
        "supported_destination": "EPL",
        "temporal_r2": 0.1545270370,
        "temporal_mae": 0.1847398910,
        "temporal_rmse": 0.2167906587,
        "temporal_spearman": 0.3283105138,
        "recommended": True,
    },
    {
        "key": "season_starts_share",
        "label": "Season Starts Share",
        "model": "RandomForest",
        "feature_set": "Top40",
        "training_scope": "EPL + Thai",
        "supported_destination": "EPL",
        "temporal_r2": 0.1750082626,
        "temporal_mae": 0.1925473410,
        "temporal_rmse": 0.2286978531,
        "temporal_spearman": 0.3149947743,
        "recommended": True,
    },
    {
        "key": "goal_contributions_per90_strict",
        "label": "Strict Goal Contributions / 90",
        "model": "RandomForest",
        "feature_set": "Top40",
        "training_scope": "EPL + Thai",
        "supported_destination": None,
        "temporal_r2": -0.0313278716,
        "temporal_epl_r2": -0.1026449817,
        "recommended": False,
    },
]

THAI_TEMPORAL_RESULTS = {
    "season_appearance_share_r2": -0.1036884946,
    "season_minutes_share_r2": -0.1843860492,
    "season_starts_share_r2": -0.2159037549,
    "goal_contributions_per90_strict_r2": -0.4504490096,
}


def model_registry() -> dict[str, Any]:
    similarity = learned_similarity_status()
    return {
        "version": REGISTRY_VERSION,
        "research_scope": [
            "Tactical Requirement Fit V3.1",
            "Learned Similarity V3",
            "Scout Chat RAG",
        ],
        "product_policy": {
            "compatibility_is_primary": True,
            "compatibility_version": "attacker-fit-v3.1-tactical-only",
            "compatibility_headline_score": "tactical_requirement_fit",
            "role_quality_in_compatibility_score": False,
            "sample_reliability_in_compatibility_score": False,
            "data_confidence_in_compatibility_score": False,
            "compatibility_is_transfer_success_probability": False,
            "learned_similarity_enabled": True,
            "learned_similarity_version": "attacker-similarity-v3",
            "learned_similarity_model": "logistic regression over absolute Core23 differences",
            "learned_similarity_fallback": "attacker-similarity-v2.1 for insufficient live features",
            "learned_similarity_is_transfer_success_probability": False,
            "thai_outcome_predictions_enabled": False,
            "goal_contributions_enabled": False,
            "epl_outcome_predictions_enabled": False,
            "outcome_experiments_publicly_exposed": False,
            "outcome_artifacts_retained_for_reproducibility": True,
            "relative_value_screening_enabled": True,
            "relative_value_screening_version": "recruitment-value-screening-v1",
            "financial_roi_prediction_enabled": False,
            "scout_rag_enabled": True,
            "scout_rag_version": "scout-rag-v1.1",
            "scout_rag_requires_evidence_citations": True,
            "scout_rag_uses_post_transfer_predictions": False,
        },
        "scout_rag_policy": {
            "retrieval": "structured player, team, compatibility and similarity evidence",
            "generation": "Gemini explains retrieved evidence in the user's language",
            "fallback": "deterministic local evidence summary when Gemini is unavailable",
            "citations": "source IDs and clickable player/team evidence cards",
            "guardrails": [
                "no invented statistics",
                "no transfer-success probability",
                "no financial ROI prediction",
                "state when evidence is insufficient",
            ],
        },
        "value_screening_policy": {
            "type": "transparent decision-support index",
            "inputs": [
                "tactical fit",
                "role quality",
                "estimated market-value percentile within role",
                "age-only development runway",
            ],
            "not_available": [
                "actual asking price",
                "club transfer budget",
                "wages and bonuses",
                "agent fees",
                "future resale value",
            ],
            "warning": "This is not a financial ROI, profit, or transfer-success prediction.",
        },
        "learned_similarity_policy": {
            "status": "active" if similarity.get("available") else "v2.1_fallback",
            "version": similarity.get("version", "attacker-similarity-v3"),
            "model_type": similarity.get("model_type"),
            "features": similarity.get("features", 23),
            "training_examples": similarity.get("training_examples", 0),
            "offline_validation": similarity.get("offline_validation", {}),
            "fallback": "attacker-similarity-v2.1 when the model or 19/23 live features are unavailable",
            "score_warning": "Learned similarity index; not player quality, team fit, transfer-success probability, or ROI.",
            "label_limitation": "Positive=same player next season; negatives=role-matched proxies, not expert similarity judgements.",
        },
        "archived_research": {
            "post_transfer_outcome_models": {
                "status": "excluded_from_final_scope",
                "public_api_enabled": False,
                "reason": (
                    "The final system focuses on explainable compatibility, "
                    "learned player similarity, and evidence-grounded RAG."
                ),
            },
        },
    }


def experiment_status_for_team(team: dict[str, Any]) -> dict[str, Any]:
    league = str(team.get("league") or "").lower()
    is_epl = "premier league" in league and "thai" not in league
    if is_epl:
        return {
            "status": "available_separate_endpoint",
            "available": True,
            "scope": "EPL",
            "message": (
                "Three usage-share models passed the project deployment rule. "
                "League-level inference is available separately at /experimental/epl-outlook."
            ),
            "targets": [target for target in TARGETS if target["recommended"]],
        }
    return {
        "status": "research_only",
        "available": False,
        "scope": "Thai destination",
        "message": (
            "Thai temporal R2 was below zero for every outcome target, so the "
            "website does not present these values as live predictions."
        ),
        "temporal_results": THAI_TEMPORAL_RESULTS,
    }
