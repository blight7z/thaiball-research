"""Pydantic request/response schemas shared across routers."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_core import PydanticCustomError

# Scout Chat history limits. The server keeps the last CHAT_HISTORY_WINDOW
# messages, which must cover what retrieval (6) and the chat prompt
# (CHAT_PROMPT_HISTORY_MESSAGES in api.core.gemini) read. Longer histories are
# trimmed rather than rejected. CHAT_MESSAGES_HARD_CAP and
# CHAT_MESSAGE_HARD_MAX_CHARS only reject abnormal payloads.
CHAT_HISTORY_WINDOW = 12
CHAT_MESSAGES_HARD_CAP = 100
CHAT_MESSAGE_MAX_CHARS = 4000
CHAT_MESSAGE_HARD_MAX_CHARS = 32000


class PredictRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=128)
    team_id: str = Field(min_length=1, max_length=128)


class FeatureContribution(BaseModel):
    feature: str
    label: str
    value: float


class Prediction(BaseModel):
    player_id: str
    team_id: str
    minutes_ratio: float
    starts_ratio: float
    goal_contributions_per90: float
    overall_score: float
    score_band: str
    tactical_fit: float
    style_axes: dict[str, dict[str, float]]
    feature_contributions: list[FeatureContribution] = Field(default_factory=list)
    selected_features: list[str] = Field(default_factory=list)
    is_mock: bool


class PlayerSummary(BaseModel):
    id: str
    name: str
    position: str | None = None
    age: float | None = None
    nationality: str | None = None
    quota_status: str | None = None


class TeamSummary(BaseModel):
    id: str
    name: str
    color: str | None = None


class RecommendationRow(BaseModel):
    rank: int
    id: str
    name: str
    position: str | None = None
    nationality: str | None = None
    age: float | None = None
    similarity: float | None = None
    predicted_fit: float
    goal_contributions_per90: float


class ExplainRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=128)
    team_id: str | None = Field(default=None, max_length=128)
    prediction: dict[str, Any] | None = None
    language: Literal["th", "en"] = "th"


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"] = "user"
    content: str = Field(min_length=1, max_length=CHAT_MESSAGE_HARD_MAX_CHARS)

    @model_validator(mode="after")
    def _limit_content_length(self) -> "ChatMessage":
        if len(self.content) <= CHAT_MESSAGE_MAX_CHARS:
            return self
        if self.role == "user":
            raise PydanticCustomError(
                "string_too_long",
                "String should have at most {max_length} characters",
                {"max_length": CHAT_MESSAGE_MAX_CHARS},
            )
        self.content = self.content[: CHAT_MESSAGE_MAX_CHARS - 1].rstrip() + "…"
        return self


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=CHAT_MESSAGES_HARD_CAP)
    team_id: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def _keep_recent_history(self) -> "ChatRequest":
        self.messages = self.messages[-CHAT_HISTORY_WINDOW:]
        return self


# =========================================================================== #
# Feature 2 — Similar Players
# =========================================================================== #
class SimilarPlayerRow(BaseModel):
    rank: int
    id: str
    name: str
    position: str | None = None
    nationality: str | None = None
    age: float | None = None
    similarity_score: float  # 0-100
    overall_adaptation_score: float | None = None  # requires a target team
    market_value_eur: float | None = None
    market_value_text: str | None = None
    market_value_date: str | None = None
    value_assessment: dict[str, Any] | None = None


# =========================================================================== #
# Feature 1 & 7 — Compare Players / Candidate vs Current
# =========================================================================== #
class PlayerStatBlock(BaseModel):
    """Summary bio + the key stat values for one player."""
    id: str
    name: str
    position: str | None = None
    age: float | None = None
    nationality: str | None = None
    preferred_foot: str | None = None
    height_cm: float | None = None
    market_value_eur: float | None = None
    market_value_text: str | None = None
    minutes_played: float | None = None
    matches: float | None = None
    old_club: str | None = None
    old_league: str | None = None


class PredictionSummary(BaseModel):
    """Subset of a full Prediction used inside comparison payloads."""
    minutes_ratio: float
    starts_ratio: float
    goal_contributions_per90: float
    overall_score: float
    score_band: str
    tactical_fit: float


class MetricPair(BaseModel):
    """One metric, two players' values + percentiles."""
    metric: str
    label: str
    value_a: float | None
    value_b: float | None
    percentile_a: float | None = None  # 0-100
    percentile_b: float | None = None


class PlayerComparison(BaseModel):
    player_a: PlayerStatBlock
    player_b: PlayerStatBlock
    radar_axes: dict[str, dict[str, float]]  # {"player_a": {...6 axes}, "player_b": {...}}
    metrics: list[MetricPair]
    similarity_score: float  # 0-100 overall profile similarity
    style_similarity: float  # 0-100 6-axis cosine
    predictions: dict[str, PredictionSummary] | None = None  # {"player_a":..,"player_b":..} when team_id given
    recommendation: str | None = None  # when team_id: which fits better + why


class ImprovementRow(BaseModel):
    """Candidate-vs-current delta for one metric."""
    metric: str
    label: str
    current: float | None
    candidate: float | None
    delta_pct: float | None  # signed % change
    direction: str  # "up" | "down" | "flat"
    positive: bool  # whether the direction is desirable


class CandidateComparison(BaseModel):
    team_id: str
    current_player_id: str
    candidate_player_id: str
    comparison: PlayerComparison
    improvement: list[ImprovementRow]
    replacement_verdict: str  # "strong_upgrade" | "marginal_upgrade" | "not_recommended"
    similarity_breakdown: dict[str, float]  # per-attribute 0-100
    ai_report: str  # markdown


# =========================================================================== #
# Feature 3 — Advanced Filter & Search
# =========================================================================== #
class PlayerSummaryRich(BaseModel):
    id: str
    name: str
    position: str | None = None
    age: float | None = None
    nationality: str | None = None
    quota_status: str | None = None
    preferred_foot: str | None = None
    market_value_eur: float | None = None
    market_value_text: str | None = None
    old_club: str | None = None
    old_league: str | None = None
    new_team: str | None = None
    new_league: str | None = None
    position_code: str | None = None
    goals_per90: float | None = None
    overall_score: float | None = None  # only when a team is selected
    minutes_ratio: float | None = None
    starts_ratio: float | None = None
    goal_contributions_per90: float | None = None


class PlayerSearchResponse(BaseModel):
    total: int
    page: int
    page_size: int
    results: list[PlayerSummaryRich]


# =========================================================================== #
# Feature 6 — Team Needs Analysis
# =========================================================================== #
class TeamOverviewStat(BaseModel):
    key: str
    label: str
    value: float | None
    league_median: float | None
    league_percentile: float | None  # 0-100 (rank among 16 teams)


class TeamDiagnosisItem(BaseModel):
    issue: str
    severity: str  # "low" | "medium" | "high"
    supporting_stats: list[dict[str, Any]]  # [{label, team_value, league_median}]


class RecommendedPlayer(BaseModel):
    rank: int
    id: str
    name: str
    position: str | None = None
    overall_fit: float
    reason: str


class TeamNeedsReport(BaseModel):
    team_id: str
    team_name: str
    overview: list[TeamOverviewStat]
    diagnosis: list[TeamDiagnosisItem]
    recommended_profile: dict[str, Any]  # {"positions": [...], "desired_attributes": [...]}
    recommended_players: list[RecommendedPlayer]
    ai_report: str  # markdown recruitment advice


# =========================================================================== #
# Feature 4 — AI Scouting Report (9 sections)
# =========================================================================== #
class ReportSection(BaseModel):
    title: str
    content: str


class ScoutingReport(BaseModel):
    player_id: str
    team_id: str | None = None
    sections: list[ReportSection]
    markdown: str
    is_mock: bool


# =========================================================================== #
# Team Compatibility Engine schemas
# =========================================================================== #

class CompatibilityRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=128)
    team_id: str = Field(min_length=1, max_length=128)
    language: Literal["th", "en"] = "th"


class EPLOutlookRequest(BaseModel):
    player_id: str = Field(min_length=1, max_length=128)
    target_season: str = Field(default="2026-2027", pattern=r"^\d{4}-\d{4}$")


class BatchCompatibilityRequest(BaseModel):
    player_ids: list[str] = Field(min_length=1, max_length=50)
    team_id: str = Field(min_length=1, max_length=128)


class DimAlignment(BaseModel):
    dimension: str
    player_projected: float
    team_requirement: float
    gap: float
    match: str  # "strong" | "moderate" | "weak"
    importance: float | None = None
    requirement_fit: float | None = None


class CompatibilityComponents(BaseModel):
    style_similarity: float
    quality_score: float
    adaptation_score: float
    tactical_fit: float
    style_fit: float
    team_need_fit: float
    readiness_score: float
    data_confidence: float


class CompatibilityScore(BaseModel):
    player_id: str
    team_id: str
    compatibility_score: float
    verdict: str
    components: CompatibilityComponents
    player_style_vector: dict[str, float]
    team_style_vector: dict[str, float]
    dim_alignment: list[DimAlignment]
    strengths: list[str]
    weaknesses: list[str]
    player_profile: dict[str, Any]
    team_profile: dict[str, Any]
    methodology: dict[str, Any]


class ValueAssessment(BaseModel):
    status: str
    screening_score: float | None = None
    sporting_case_score: float | None = None
    team_fit_score: float | None = None
    tactical_fit_score: float | None = None
    role_quality_score: float | None = None
    relative_cost_score: float | None = None
    development_runway_score: float | None = None
    market_value_percentile: float | None = None
    price_band: str | None = None
    price_band_label: str | None = None
    development_outlook: str | None = None
    development_outlook_label: str | None = None
    data_confidence: float | None = None
    verdict: str
    verdict_label: str
    reasons: list[str]
    methodology: dict[str, Any]
    limitations: list[str]


class SimilarCompatPlayer(BaseModel):
    rank: int
    id: str
    name: str
    position: str | None = None
    nationality: str | None = None
    age: float | None = None
    similarity_score: float
    similar_in: list[str]
    different_in: list[str]
    adaptation_score: float | None = None
    current_team: str | None = None
    role: str | None = None
    minutes: float
    data_confidence: float
    comparison_confidence: float
    raw_similarity_score: float
    distance_similarity: float
    shape_similarity: float
    role_match: float
    team_fit_score: float | None = None
    market_value_eur: float | None = None
    market_value_text: str | None = None
    market_value_date: str | None = None
    contract_end: str | None = None
    value_assessment: ValueAssessment | None = None
    style_percentiles: dict[str, float]
    raw_style_percentiles: dict[str, float]


class TeamNeedItem(BaseModel):
    dimension: str
    gap: float
    severity: str
    team_value: float
    league_avg: float
    recommendation: str


class TeamStrengthItem(BaseModel):
    dimension: str
    above_avg_by: float


class CompatibilityTeamNeeds(BaseModel):
    team_id: str
    team_name: str
    team_style_vector: dict[str, float]
    league_average: dict[str, float]
    needs: list[TeamNeedItem]
    strengths: list[TeamStrengthItem]


class BatchCompatibilityItem(BaseModel):
    player_id: str
    player_name: str
    position: str | None = None
    compatibility_score: float
    verdict: str
    style_similarity: float
    quality_score: float
    adaptation_score: float
