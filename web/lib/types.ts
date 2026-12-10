// ─── Shared TypeScript types mirroring the API schemas ────────────────────

export interface Team {
  id: string;
  name: string;
  color: string | null;
  short_code?: string | null;
  league?: string;
  season?: string;
  matches_played?: number | null;
  average_possession?: number | null;
  goals_per_match?: number | null;
  goals_conceded_per_match?: number | null;
  big_chances?: number | null;
  big_chances_missed?: number | null;
  expected_goals?: number | null;
  fotmob_rating?: number | null;
  shots_on_target_per_match?: number | null;
  accurate_passes_per_match?: number | null;
  accurate_crosses_per_match?: number | null;
  tackles_per_match?: number | null;
  interceptions_per_match?: number | null;
  clean_sheets?: number | null;
  saves_per_match?: number | null;
  touches_in_opposition_box?: number | null;
  tactical_summary?: string;
}

export interface Player {
  id: string;
  name: string;
  position?: string | null;
  position_code?: string | null;
  all_positions?: string | null;
  age?: number | null;
  nationality?: string | null;
  quota_status?: string | null;
  preferred_foot?: string | null;
  market_value_eur?: number | null;
  market_value_text?: string | null;
  market_value_date?: string | null;
  height_cm?: number | null;
  contract_end?: string | null;
  birth_date?: string | null;
  old_club?: string | null;
  old_league?: string | null;
  old_country?: string | null;
  new_team?: string | null;
  new_league?: string | null;
  source_country?: string | null;
  season?: string | null;
  // Raw before_* season statistics
  before_rating?: number | null;
  before_matches?: number | null;
  before_started?: number | null;
  before_minutes?: number | null;
  before_minutes_per_match?: number | null;
  before_goals?: number | null;
  before_goals_per90?: number | null;
  before_assists?: number | null;
  before_assists_per90?: number | null;
  before_goal_involvement?: number | null;
  before_xg?: number | null;
  before_xg_per90?: number | null;
  before_xgot?: number | null;
  before_xgot_per90?: number | null;
  before_npxg?: number | null;
  before_npxg_per90?: number | null;
  before_xa?: number | null;
  before_xa_per90?: number | null;
  before_big_chances_created?: number | null;
  before_big_chances_created_per90?: number | null;
  before_shots?: number | null;
  before_shots_per90?: number | null;
  before_shots_on_target?: number | null;
  before_shots_on_target_per90?: number | null;
  before_headed_shots?: number | null;
  before_headed_shots_per90?: number | null;
  before_touches?: number | null;
  before_touches_per90?: number | null;
  before_touches_in_opposition_box?: number | null;
  before_touches_in_opposition_box_per90?: number | null;
  before_chances_created?: number | null;
  before_chances_created_per90?: number | null;
  before_accurate_passes?: number | null;
  before_accurate_passes_per90?: number | null;
  before_pass_accuracy?: number | null;
  before_accurate_long_balls?: number | null;
  before_accurate_long_balls_per90?: number | null;
  before_long_ball_accuracy?: number | null;
  before_successful_crosses?: number | null;
  before_successful_crosses_per90?: number | null;
  before_cross_accuracy?: number | null;
  before_dribbles?: number | null;
  before_dribbles_per90?: number | null;
  before_dribbles_success_rate?: number | null;
  before_tackles?: number | null;
  before_tackles_per90?: number | null;
  before_interceptions?: number | null;
  before_interceptions_per90?: number | null;
  before_recoveries?: number | null;
  before_recoveries_per90?: number | null;
  before_defensive_actions?: number | null;
  before_defensive_actions_per90?: number | null;
  before_duels_won?: number | null;
  before_duels_won_per90?: number | null;
  before_duels_won_pct?: number | null;
  before_aerials_won?: number | null;
  before_aerials_won_per90?: number | null;
  before_aerials_won_pct?: number | null;
  before_blocked_shots?: number | null;
  before_blocked_shots_per90?: number | null;
  before_clearances?: number | null;
  before_clearances_per90?: number | null;
  before_dribbled_past?: number | null;
  before_dribbled_past_per90?: number | null;
  before_clean_sheets?: number | null;
  before_clean_sheets_per90?: number | null;
  before_goals_conceded_while_on_pitch?: number | null;
  before_goals_conceded_while_on_pitch_per90?: number | null;
  before_xg_against?: number | null;
  before_xg_against_per90?: number | null;
  before_fouls_won?: number | null;
  before_fouls_won_per90?: number | null;
  before_dispossessed?: number | null;
  before_dispossessed_per90?: number | null;
  before_fouls_committed?: number | null;
  before_fouls_committed_per90?: number | null;
  before_yellow_cards?: number | null;
  before_yellow_cards_per90?: number | null;
  before_red_cards?: number | null;
  before_red_cards_per90?: number | null;
  [key: string]: unknown;
}

export interface FeatureContribution {
  feature: string;
  label: string;
  value: number;
}

export interface Prediction {
  player_id: string;
  team_id: string;
  minutes_ratio: number;
  starts_ratio: number;
  goal_contributions_per90: number;
  overall_score: number;
  score_band: "high" | "medium" | "low";
  tactical_fit: number;
  style_axes: { player: Record<string, number>; team: Record<string, number> };
  feature_contributions: FeatureContribution[];
  selected_features: string[];
  is_mock: boolean;
}

export interface Recommendation {
  rank: number;
  id: string;
  name: string;
  position?: string | null;
  nationality?: string | null;
  age?: number | null;
  similarity?: number | null;
  predicted_fit: number;
  goal_contributions_per90: number;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  sources?: RagSource[];
  generation_mode?: ChatGenerationMode;
  generation_model?: string | null;
  fallback_reason?: string | null;
}

export type ChatGenerationMode = "gemini" | "local_evidence_fallback";

export interface RagSource {
  id: string;
  kind: string;
  title: string;
  description: string;
  href?: string | null;
}

export interface StyleAxes {
  Passing: number;
  "Chance Creation": number;
  Dribbling: number;
  "Box Presence": number;
  "Defensive Contribution": number;
  Finishing: number;
}

// ─── Team Compatibility Engine ──────────────────────────────────────

export interface DimAlignment {
  dimension: string;
  player_projected: number;
  team_requirement: number;
  gap: number;
  match: "strong" | "moderate" | "weak";
  importance?: number;
  requirement_fit?: number;
}

export interface CompatibilityComponents {
  style_similarity: number;
  quality_score: number;
  adaptation_score: number;
  tactical_fit: number;
  style_fit: number;
  team_need_fit: number;
  readiness_score: number;
  data_confidence: number;
}

export interface CompatibilityScore {
  compatibility_score: number;
  verdict: string;
  components: CompatibilityComponents;
  player_style_vector: Record<string, number>;
  team_style_vector: Record<string, number>;
  dim_alignment: DimAlignment[];
  strengths: string[];
  weaknesses: string[];
  squad_context?: {
    candidate_role: string;
    candidate_already_observed_at_team: boolean;
    observed_attackers_total: number;
    comparable_role_players: number;
    reliable_comparable_role_players: number;
    depth_status: "thin" | "balanced" | "crowded";
    depth_label: string;
    candidate_role_quality: number;
    current_role_median_quality: number | null;
    current_role_best_quality: number | null;
    candidate_vs_median: number | null;
    squad_opportunity_score: number;
    role_players: Array<{
      player_id: string;
      player_name: string;
      role: string;
      role_compatibility: number;
      role_quality: number;
      before_minutes: number;
      data_confidence: number;
    }>;
    included_in_compatibility_score: false;
    coverage_note: string;
    context_availability: Record<string, boolean>;
  };
  player_profile?: {
    role: string | null;
    roles: string[];
    minutes: number;
    data_confidence: number;
    axes: Record<string, number>;
  };
  team_profile?: {
    role: string;
    requirements: Record<string, number>;
    demand_weights: Record<string, number>;
    need_weights: Record<string, number>;
    team_signals: Record<string, number>;
  };
  methodology?: {
    version: string;
    score_type: string;
    progression_is_proxy: boolean;
    score_weights?: Record<string, number>;
    readiness_definition?: string;
  };
}

export interface SimilarCompatPlayer {
  rank: number;
  id: string;
  name: string;
  position: string | null;
  nationality: string | null;
  age: number | null;
  similarity_score: number;
  similar_in: string[];
  different_in: string[];
  adaptation_score: number | null;
  current_team: string | null;
  role: string | null;
  minutes: number;
  data_confidence: number;
  comparison_confidence: number;
  raw_similarity_score: number;
  v2_1_similarity_score?: number;
  learned_model_score?: number | null;
  model_feature_coverage?: number | null;
  scoring_method?: "learned-v3" | "v2.1-fallback";
  learned_similar_features?: string[];
  learned_different_features?: string[];
  distance_similarity: number;
  shape_similarity: number;
  role_match: number;
  team_fit_score: number | null;
  market_value_eur: number | null;
  market_value_text: string | null;
  market_value_date: string | null;
  contract_end: string | null;
  value_assessment: ValueAssessment | null;
  style_percentiles: Record<string, number>;
  raw_style_percentiles: Record<string, number>;
}

export interface ValueAssessment {
  status:
    | "available"
    | "team_required"
    | "missing_market_value"
    | "missing_age"
    | "missing_fit_evidence";
  screening_score: number | null;
  sporting_case_score: number | null;
  team_fit_score: number | null;
  tactical_fit_score: number | null;
  role_quality_score: number | null;
  relative_cost_score: number | null;
  development_runway_score: number | null;
  market_value_percentile: number | null;
  price_band: "budget" | "mid_market" | "premium" | "top_market" | null;
  price_band_label: string | null;
  market_value_cohort_size: number;
  development_outlook: "long" | "medium" | "limited" | null;
  development_outlook_label: string | null;
  data_confidence: number | null;
  verdict: string;
  verdict_label: string;
  reasons: string[];
  comparison_basis: string;
  methodology: {
    version: string;
    score_type: string;
    sporting_case_weights: Record<string, number>;
    screening_weights: Record<string, number>;
    confidence_included_in_score: boolean;
    ranking_effect: string;
  };
  limitations: string[];
}

export interface SimilarityTargetProfile {
  id: string;
  name: string;
  position?: string | null;
  role: string | null;
  minutes: number;
  data_confidence: number;
  style_percentiles: Record<string, number>;
  raw_style_percentiles: Record<string, number>;
  cohort_size: number;
  market_value_eur?: number | null;
  market_value_text?: string | null;
  market_value_date?: string | null;
  contract_end?: string | null;
  learned_feature_coverage?: number | null;
  learned_normalization_scope?: string | null;
}

export type BudgetCurrency = "EUR" | "THB";

export interface SimilarityBudgetQuery {
  amount: number;
  currency: BudgetCurrency;
}

export interface SimilarityBudgetFilter {
  active: boolean;
  input_amount: number | null;
  input_currency: BudgetCurrency | null;
  max_market_value_eur: number | null;
  max_market_value_thb: number | null;
  eur_to_thb: number;
  candidate_pool_size: number;
  eligible_candidate_count: number;
  excluded_over_budget_count: number;
  excluded_missing_value_count: number;
  unknown_values_included: false;
  note: string;
}

export interface SimilarityReport {
  target: SimilarityTargetProfile;
  axes: string[];
  results: SimilarCompatPlayer[];
  budget_filter?: SimilarityBudgetFilter;
  methodology: {
    version: string;
    score_type?: string;
    progression_is_proxy?: boolean;
    position_cohort?: string;
    warning?: string;
    primary_engine?: string;
    learned_model_active?: boolean;
    model_features?: number;
    fallback_engine?: string;
    fallback_active?: boolean;
    fallback_reason?: string | null;
    value_screening_version?: string;
    value_screening_changes_similarity_ranking?: boolean;
    budget_filter_changes_similarity_score?: boolean;
  };
}
