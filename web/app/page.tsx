"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import {
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  Radar,
  ResponsiveContainer,
  Legend,
  Tooltip,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ServerLoading } from "@/components/ui/server-loading";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { SimilarPlayersRadar } from "@/components/dashboard/SimilarPlayersRadar";
import { SimilarityBudgetFilter } from "@/components/dashboard/SimilarityBudgetFilter";
import { ExplanationPanel } from "@/components/ai/ExplanationPanel";
import { LeagueTeamPicker } from "@/components/players/LeagueTeamPicker";
import { ShortlistButton } from "@/components/shortlist/ShortlistButton";
import { formatMarketValueDual, MARKET_VALUE_RATE_NOTE } from "@/lib/currency";
import {
  getTeams,
  getPlayer,
  searchPlayers,
  searchPlayersAdvanced,
  getCompatibilityScore,
  getCompatibilityReport,
  getSimilarityReport,
  type PlayerSearchRow,
} from "@/lib/api";
import type {
  Team,
  Player,
  CompatibilityScore,
  SimilarCompatPlayer,
  SimilarityBudgetQuery,
  SimilarityReport,
} from "@/lib/types";
import {
  Target,
  Search,
  TrendingUp,
  AlertTriangle,
  CheckCircle2,
  Users,
  Activity,
  ChevronRight,
  Info,
} from "lucide-react";

// ─── Score Gauge (large, from compatibility route) ─────────────────────────

function ScoreGauge({ score, verdict }: { score: number; verdict: string }) {
  const radius = 80;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (score / 100) * circumference;
  const color =
    score >= 78
      ? "#10b981"
      : score >= 62
        ? "#3b82f6"
        : score >= 48
          ? "#f59e0b"
          : "#ef4444";

  return (
    <div className="flex flex-col items-center gap-1">
      <svg width="200" height="200" viewBox="0 0 200 200">
        <defs>
          <filter id="glow">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        <circle cx="100" cy="100" r={radius} fill="none" stroke="#1e293b" strokeWidth="16" />
        <circle
          cx="100" cy="100" r={radius}
          fill="none" stroke={color} strokeWidth="16"
          strokeDasharray={circumference}
          strokeDashoffset={strokeDashoffset}
          strokeLinecap="round"
          transform="rotate(-90 100 100)"
          style={{ transition: "stroke-dashoffset 1.2s cubic-bezier(0.4,0,0.2,1)" }}
        />
        <circle
          cx="100" cy="100" r={radius}
          fill="none" stroke={color} strokeWidth="2"
          strokeDasharray={circumference}
          strokeDashoffset={strokeDashoffset}
          strokeLinecap="round"
          transform="rotate(-90 100 100)"
          opacity="0.3"
          filter="url(#glow)"
          style={{ transition: "stroke-dashoffset 1.2s cubic-bezier(0.4,0,0.2,1)" }}
        />
        <text x="100" y="66" textAnchor="middle" fill="#94a3b8" fontSize="9" fontWeight="600" fontFamily="inherit" letterSpacing="0.8">
          TACTICAL ALIGNMENT
        </text>
        <text x="100" y="104" textAnchor="middle" fill="white" fontSize="36" fontWeight="bold" fontFamily="inherit">
          {Math.round(score)}
        </text>
        <text x="100" y="127" textAnchor="middle" fill="#94a3b8" fontSize="13" fontFamily="inherit">
          / 100
        </text>
      </svg>
      <span style={{ color }} className="text-base font-semibold tracking-wide">
        {verdict}
      </span>
    </div>
  );
}

// ─── Component Bar ─────────────────────────────────────────────────────────

function ComponentBar({ label, value, weight, color }: { label: string; value: number; weight: string; color: string }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-slate-300 font-medium">{label}</span>
        <div className="flex items-center gap-2">
          <span className="text-slate-500 text-[10px]">{weight}</span>
          <span className="font-semibold" style={{ color }}>{value.toFixed(1)}</span>
        </div>
      </div>
      <div className="h-1.5 bg-[#1e293b] rounded-full overflow-hidden">
        <div className="h-full rounded-full transition-all duration-1000 ease-out" style={{ width: `${value}%`, backgroundColor: color }} />
      </div>
    </div>
  );
}

// ─── Match Badge ───────────────────────────────────────────────────────────

function MatchBadge({ match }: { match: "strong" | "moderate" | "weak" }) {
  const cfg = {
    strong: { cls: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30", label: "Strong" },
    moderate: { cls: "bg-amber-500/15 text-amber-400 border-amber-500/30", label: "Moderate" },
    weak: { cls: "bg-red-500/15 text-red-400 border-red-500/30", label: "Weak" },
  }[match];
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${cfg.cls}`}>
      {cfg.label}
    </span>
  );
}

// ─── Similar Player Card (from compatibility route) ────────────────────────

function displayDate(value?: string | null): string {
  if (!value) return "—";
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

function displayStat(value?: number | null, digits = 0): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return value.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function displayPercent(value?: number | null): string {
  const formatted = displayStat(value, 1);
  return formatted === "—" ? formatted : `${formatted}%`;
}

function valueVerdictClass(verdict?: string): string {
  if (verdict === "promising") {
    return "border-emerald-500/30 bg-emerald-500/10 text-emerald-300";
  }
  if (verdict === "premium_review") {
    return "border-amber-500/30 bg-amber-500/10 text-amber-300";
  }
  if (verdict === "low_fit" || verdict === "insufficient_evidence") {
    return "border-red-500/30 bg-red-500/10 text-red-300";
  }
  return "border-blue-500/30 bg-blue-500/10 text-blue-300";
}

function SimilarPlayerCard({ player, rank }: { player: SimilarCompatPlayer; rank: number }) {
  const score = player.similarity_score;
  const value = player.value_assessment;
  const color = score >= 78 ? "#10b981" : score >= 62 ? "#3b82f6" : score >= 48 ? "#f59e0b" : "#ef4444";
  return (
    <div className="rounded-xl bg-[#1e293b]/30 border border-[var(--card-border)] hover:border-blue-500/30 hover:bg-[#1e293b]/50 transition-all duration-200 p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-600/20 text-blue-300 text-xs font-bold shrink-0">
            {rank}
          </span>
          <div>
            <p className="text-sm font-semibold text-slate-100">{player.name}</p>
            <p className="text-[11px] text-[var(--muted-foreground)]">
              {player.role ?? player.position ?? "Attacker"}
              {player.nationality ? ` · ${player.nationality}` : ""}
              {player.age ? ` · ${player.age}y` : ""}
            </p>
          </div>
        </div>
        <div className="text-right shrink-0">
          <p className="text-base font-bold" style={{ color }}>{score.toFixed(1)}/100</p>
          <p className="text-[10px] text-slate-500">
            {player.scoring_method === "v2.1-fallback" ? "V2.1 fallback" : "ML similarity"}
          </p>
        </div>
      </div>
      <div className="h-1 bg-[#0c0f1a] rounded-full overflow-hidden">
        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${Math.min(score, 100)}%`, backgroundColor: color }} />
      </div>
      {player.scoring_method === "learned-v3" && player.v2_1_similarity_score != null && (
        <div className="flex flex-wrap items-center justify-between gap-1 text-[10px]">
          <span className="text-slate-500">
            8-axis visual agreement {player.v2_1_similarity_score.toFixed(1)}/100
          </span>
          {player.different_in.length > 0 && (
            <span className="text-amber-300">
              Gaps: {player.different_in.join(", ")}
            </span>
          )}
        </div>
      )}
      <div className="flex items-center justify-between text-[10px] text-slate-500">
        <span>{Math.round(player.minutes).toLocaleString()} minutes</span>
        <span>comparison confidence {player.comparison_confidence.toFixed(0)}%</span>
      </div>
      <div className="flex items-center justify-between rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/45 px-3 py-2">
        <div>
          <p className="text-[10px] uppercase tracking-wide text-slate-500">Estimated market value</p>
          <p className="text-sm font-semibold text-slate-100">
            {formatMarketValueDual(player.market_value_eur, player.market_value_text)}
          </p>
        </div>
        {value?.price_band_label && (
          <span className="rounded-full border border-slate-600/70 bg-slate-800/70 px-2 py-0.5 text-[10px] text-slate-300">
            {value.price_band_label}
          </span>
        )}
      </div>
      {value?.status === "available" && value.screening_score != null && (
        <div className="space-y-2 rounded-lg border border-blue-500/20 bg-blue-500/[0.04] p-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-[10px] uppercase tracking-wide text-slate-500">Relative value screen</p>
              <p className="text-lg font-bold text-slate-100">
                {value.screening_score.toFixed(0)}
                <span className="text-xs font-normal text-slate-500">/100</span>
              </p>
            </div>
            <span className={`rounded-full border px-2 py-1 text-[10px] font-semibold ${valueVerdictClass(value.verdict)}`}>
              {value.verdict_label}
            </span>
          </div>
          <div className="grid grid-cols-4 gap-1 text-center">
            {[
              ["Tactical", value.tactical_fit_score],
              ["Quality", value.role_quality_score],
              ["Price", value.relative_cost_score],
              ["Runway", value.development_runway_score],
            ].map(([label, metric]) => (
              <div key={String(label)} className="rounded-md bg-[#0c0f1a]/55 px-1 py-1.5">
                <p className="text-[9px] text-slate-500">{label}</p>
                <p className="text-[11px] font-semibold text-slate-300">
                  {typeof metric === "number" ? metric.toFixed(0) : "—"}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
      {value && value.status !== "available" && value.status !== "team_required" && (
        <div className="rounded-lg border border-amber-500/20 bg-amber-500/[0.05] px-3 py-2 text-[11px] text-amber-200">
          {value.verdict_label}
        </div>
      )}
      {player.similar_in.length > 0 && (
        <div className="space-y-1">
          <p className="text-[10px] text-slate-500 uppercase tracking-wide">Similar in</p>
          <div className="flex flex-wrap gap-1">
            {player.similar_in.slice(0, 4).map((t) => (
              <span key={t} className="rounded-full bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-400">{t}</span>
            ))}
          </div>
        </div>
      )}
      {player.different_in.length > 0 && (
        <div className="space-y-1">
          <p className="text-[10px] text-slate-500 uppercase tracking-wide">Different in</p>
          <div className="flex flex-wrap gap-1">
            {player.different_in.slice(0, 3).map((t) => (
              <span key={t} className="rounded-full bg-red-500/10 border border-red-500/20 px-2 py-0.5 text-[10px] text-red-400">{t}</span>
            ))}
          </div>
        </div>
      )}
      {player.current_team && (
        <p className="text-[10px] text-slate-500">Current team: <span className="text-slate-400">{player.current_team}</span></p>
      )}
      <div className="flex justify-end border-t border-[var(--card-border)] pt-3">
        <ShortlistButton player={player} compact />
      </div>
    </div>
  );
}

// ─── Spinner ───────────────────────────────────────────────────────────────

function Spinner({ label = "Analysing…" }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-20 gap-4">
      <div className="relative">
        <div className="h-12 w-12 rounded-full border-2 border-blue-500/20" />
        <div className="absolute inset-0 h-12 w-12 rounded-full border-2 border-blue-400 border-t-transparent animate-spin" />
      </div>
      <span className="text-sm text-slate-400">{label}</span>
    </div>
  );
}

// ─── Main Page ─────────────────────────────────────────────────────────────

type SeasonMetric = {
  label: string;
  value: string;
};

type SeasonStatRow = {
  label: string;
  seasonValue?: string;
  per90Value?: string;
};

function buildSeasonStatRows(metrics: SeasonMetric[]): SeasonStatRow[] {
  const rows: SeasonStatRow[] = [];
  const rowByLabel = new Map<string, SeasonStatRow>();

  metrics.forEach((metric) => {
    const isPer90 = metric.label.endsWith(" /90");
    const baseLabel = isPer90 ? metric.label.slice(0, -4) : metric.label;
    let row = rowByLabel.get(baseLabel);

    if (!row) {
      row = { label: baseLabel };
      rowByLabel.set(baseLabel, row);
      rows.push(row);
    }

    if (isPer90) {
      row.per90Value = metric.value;
    } else {
      row.seasonValue = metric.value;
    }
  });

  return rows;
}

function PlayerSnapshotCard({
  player,
  loading,
  error,
}: {
  player: Player;
  loading: boolean;
  error: string | null;
}) {
  const club = player.old_club ?? player.new_team;
  const league = player.old_league ?? player.new_league;
  const hasGoalRate =
    typeof player.before_goals_per90 === "number" ||
    typeof player.before_assists_per90 === "number";
  const goalContributionsPer90 = hasGoalRate
    ? (player.before_goals_per90 ?? 0) + (player.before_assists_per90 ?? 0)
    : null;
  const statGroups: Array<{
    title: string;
    metrics: Array<{ label: string; value: string }>;
  }> = [
    {
      title: "Playing time",
      metrics: [
        { label: "Rating", value: displayStat(player.before_rating, 2) },
        { label: "Matches", value: displayStat(player.before_matches) },
        { label: "Starts", value: displayStat(player.before_started) },
        { label: "Minutes", value: displayStat(player.before_minutes) },
        { label: "Minutes / match", value: displayStat(player.before_minutes_per_match, 1) },
      ],
    },
    {
      title: "Attacking output & expected goals",
      metrics: [
        { label: "Goals", value: displayStat(player.before_goals) },
        { label: "Goals /90", value: displayStat(player.before_goals_per90, 2) },
        { label: "Assists", value: displayStat(player.before_assists) },
        { label: "Assists /90", value: displayStat(player.before_assists_per90, 2) },
        { label: "G+A /90", value: displayStat(goalContributionsPer90, 2) },
        { label: "Goal involvement /90", value: displayStat(player.before_goal_involvement, 2) },
        { label: "xG", value: displayStat(player.before_xg, 2) },
        { label: "xG /90", value: displayStat(player.before_xg_per90, 2) },
        { label: "xGOT", value: displayStat(player.before_xgot, 2) },
        { label: "xGOT /90", value: displayStat(player.before_xgot_per90, 2) },
        { label: "Non-penalty xG", value: displayStat(player.before_npxg, 2) },
        { label: "npxG /90", value: displayStat(player.before_npxg_per90, 2) },
        { label: "xA", value: displayStat(player.before_xa, 2) },
        { label: "xA /90", value: displayStat(player.before_xa_per90, 2) },
        { label: "Big chances created", value: displayStat(player.before_big_chances_created) },
        { label: "Big chances created /90", value: displayStat(player.before_big_chances_created_per90, 2) },
      ],
    },
    {
      title: "Shooting & box presence",
      metrics: [
        { label: "Shots", value: displayStat(player.before_shots) },
        { label: "Shots /90", value: displayStat(player.before_shots_per90, 2) },
        { label: "Shots on target", value: displayStat(player.before_shots_on_target) },
        { label: "Shots on target /90", value: displayStat(player.before_shots_on_target_per90, 2) },
        { label: "Headed shots", value: displayStat(player.before_headed_shots) },
        { label: "Headed shots /90", value: displayStat(player.before_headed_shots_per90, 2) },
        { label: "Touches", value: displayStat(player.before_touches) },
        { label: "Touches /90", value: displayStat(player.before_touches_per90, 2) },
        { label: "Box touches", value: displayStat(player.before_touches_in_opposition_box) },
        { label: "Box touches /90", value: displayStat(player.before_touches_in_opposition_box_per90, 2) },
      ],
    },
    {
      title: "Passing, creation & carrying",
      metrics: [
        { label: "Chances created", value: displayStat(player.before_chances_created) },
        { label: "Chances created /90", value: displayStat(player.before_chances_created_per90, 2) },
        { label: "Accurate passes", value: displayStat(player.before_accurate_passes) },
        { label: "Accurate passes /90", value: displayStat(player.before_accurate_passes_per90, 2) },
        { label: "Pass accuracy", value: displayPercent(player.before_pass_accuracy) },
        { label: "Accurate long balls", value: displayStat(player.before_accurate_long_balls) },
        { label: "Accurate long balls /90", value: displayStat(player.before_accurate_long_balls_per90, 2) },
        { label: "Long-ball accuracy", value: displayPercent(player.before_long_ball_accuracy) },
        { label: "Successful crosses", value: displayStat(player.before_successful_crosses) },
        { label: "Successful crosses /90", value: displayStat(player.before_successful_crosses_per90, 2) },
        { label: "Cross accuracy", value: displayPercent(player.before_cross_accuracy) },
        { label: "Successful dribbles", value: displayStat(player.before_dribbles) },
        { label: "Successful dribbles /90", value: displayStat(player.before_dribbles_per90, 2) },
        { label: "Dribble success", value: displayPercent(player.before_dribbles_success_rate) },
      ],
    },
    {
      title: "Defending & duels",
      metrics: [
        { label: "Tackles", value: displayStat(player.before_tackles) },
        { label: "Tackles /90", value: displayStat(player.before_tackles_per90, 2) },
        { label: "Interceptions", value: displayStat(player.before_interceptions) },
        { label: "Interceptions /90", value: displayStat(player.before_interceptions_per90, 2) },
        { label: "Recoveries", value: displayStat(player.before_recoveries) },
        { label: "Recoveries /90", value: displayStat(player.before_recoveries_per90, 2) },
        { label: "Defensive actions", value: displayStat(player.before_defensive_actions) },
        { label: "Defensive actions /90", value: displayStat(player.before_defensive_actions_per90, 2) },
        { label: "Duels won", value: displayStat(player.before_duels_won) },
        { label: "Duels won /90", value: displayStat(player.before_duels_won_per90, 2) },
        { label: "Duel win rate", value: displayPercent(player.before_duels_won_pct) },
        { label: "Aerials won", value: displayStat(player.before_aerials_won) },
        { label: "Aerials won /90", value: displayStat(player.before_aerials_won_per90, 2) },
        { label: "Aerial win rate", value: displayPercent(player.before_aerials_won_pct) },
        { label: "Blocked shots", value: displayStat(player.before_blocked_shots) },
        { label: "Blocked shots /90", value: displayStat(player.before_blocked_shots_per90, 2) },
        { label: "Clearances", value: displayStat(player.before_clearances) },
        { label: "Clearances /90", value: displayStat(player.before_clearances_per90, 2) },
        { label: "Dribbled past", value: displayStat(player.before_dribbled_past) },
        { label: "Dribbled past /90", value: displayStat(player.before_dribbled_past_per90, 2) },
        { label: "Clean sheets", value: displayStat(player.before_clean_sheets) },
        { label: "Clean sheets /90", value: displayStat(player.before_clean_sheets_per90, 2) },
        { label: "Goals conceded on pitch", value: displayStat(player.before_goals_conceded_while_on_pitch) },
        { label: "Goals conceded /90", value: displayStat(player.before_goals_conceded_while_on_pitch_per90, 2) },
        { label: "xG against", value: displayStat(player.before_xg_against, 2) },
        { label: "xG against /90", value: displayStat(player.before_xg_against_per90, 2) },
      ],
    },
    {
      title: "Possession & discipline",
      metrics: [
        { label: "Fouls won", value: displayStat(player.before_fouls_won) },
        { label: "Fouls won /90", value: displayStat(player.before_fouls_won_per90, 2) },
        { label: "Dispossessed", value: displayStat(player.before_dispossessed) },
        { label: "Dispossessed /90", value: displayStat(player.before_dispossessed_per90, 2) },
        { label: "Fouls committed", value: displayStat(player.before_fouls_committed) },
        { label: "Fouls committed /90", value: displayStat(player.before_fouls_committed_per90, 2) },
        { label: "Yellow cards", value: displayStat(player.before_yellow_cards) },
        { label: "Yellow cards /90", value: displayStat(player.before_yellow_cards_per90, 2) },
        { label: "Red cards", value: displayStat(player.before_red_cards) },
        { label: "Red cards /90", value: displayStat(player.before_red_cards_per90, 2) },
      ],
    },
  ];
  const metricCount = statGroups.reduce((total, group) => total + group.metrics.length, 0);

  return (
    <Card className="overflow-hidden rounded-xl border border-[var(--card-border)] bg-[var(--card)]">
      <div className="h-0.5 w-full bg-blue-500" />
      <CardHeader className="border-b border-[var(--card-border)] pb-4">
        <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_220px] md:items-start">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <CardTitle className="truncate text-xl font-semibold text-slate-100">
                {player.name}
              </CardTitle>
              {loading && (
                <div className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-blue-400 border-t-transparent" />
              )}
            </div>
            <p className="mt-1 text-sm text-slate-400">
              {club ?? "Unknown club"}
              {league ? ` · ${league}` : ""}
              {player.season ? ` · ${player.season}` : ""}
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Badge className="border-blue-500/25 bg-blue-500/10 text-[10px] text-blue-300">
                {player.position_code ?? player.position ?? "Unknown role"}
              </Badge>
              {player.nationality && (
                <Badge className="border-slate-700 bg-transparent text-[10px] text-slate-300">
                  {player.nationality}
                </Badge>
              )}
              {player.age != null && (
                <Badge className="border-slate-700 bg-transparent text-[10px] text-slate-300">
                  Age {displayStat(player.age)}
                </Badge>
              )}
            </div>
            {player.all_positions && (
              <p className="mt-2 text-[11px] text-slate-500">
                Positions: {player.all_positions}
              </p>
            )}
          </div>

          <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] p-3 md:text-right">
            <p className="text-[10px] font-medium uppercase tracking-wider text-emerald-400/80">
              Estimated market value
            </p>
            <p className="mt-1 text-2xl font-bold tracking-tight text-emerald-300">
              {formatMarketValueDual(player.market_value_eur, player.market_value_text)}
            </p>
            <p className="mt-1 text-[10px] text-slate-500">
              {player.market_value_date
                ? `Valuation date ${displayDate(player.market_value_date)}`
                : "Valuation date unavailable"}
            </p>
            <p className="mt-1 text-[9px] text-slate-600">{MARKET_VALUE_RATE_NOTE}</p>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 pt-4">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
          {[
            ["Date of birth", displayDate(player.birth_date)],
            ["Height", player.height_cm != null ? `${displayStat(player.height_cm)} cm` : "—"],
            ["Preferred foot", player.preferred_foot ?? "—"],
            ["Contract until", displayDate(player.contract_end)],
            ["Source country", player.old_country ?? player.source_country ?? "—"],
            ["Quota status", player.quota_status ?? "—"],
          ].map(([label, value]) => (
            <div key={label} className="rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/40 px-3 py-2.5">
              <p className="text-[9px] uppercase tracking-wide text-slate-500">{label}</p>
              <p className="mt-1 truncate text-xs font-medium text-slate-300" title={value}>{value}</p>
            </div>
          ))}
        </div>

        <details open className="group overflow-hidden rounded-xl border border-[var(--card-border)] bg-[#0c0f1a]/25">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-sm font-semibold text-slate-200 transition-colors hover:bg-white/[0.03]">
            <span>Full season statistics</span>
            <span className="flex items-center gap-2 text-[10px] font-normal text-slate-500">
              {metricCount} metrics · {player.season ?? "season unavailable"}
              <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
            </span>
          </summary>
          <div className="space-y-3 border-t border-[var(--card-border)] p-3">
            {statGroups.map((group, groupIndex) => {
              const rows = buildSeasonStatRows(group.metrics);

              return (
                <section
                  key={group.title}
                  className="overflow-hidden rounded-lg border border-[var(--card-border)] bg-[#111827]/60"
                >
                  <div className="flex items-center justify-between gap-3 border-b border-white/[0.06] bg-white/[0.015] px-4 py-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-blue-500/10 text-[10px] font-bold text-blue-300">
                        {String(groupIndex + 1).padStart(2, "0")}
                      </span>
                      <h3 className="truncate text-[11px] font-semibold uppercase tracking-wider text-blue-300">
                        {group.title}
                      </h3>
                    </div>
                    <span className="shrink-0 text-[10px] text-slate-600">
                      {group.metrics.length} metrics
                    </span>
                  </div>

                  <div className="grid grid-cols-[minmax(0,1fr)_92px_82px] border-b border-white/[0.05] bg-[#0c0f1a]/45 px-4 py-2 text-[9px] font-medium uppercase tracking-wider text-slate-600 sm:grid-cols-[minmax(0,1fr)_130px_110px]">
                    <span>Metric</span>
                    <span className="text-right">Season / rate</span>
                    <span className="text-right">Per 90</span>
                  </div>

                  <div className="divide-y divide-white/[0.045]">
                    {rows.map((row, rowIndex) => (
                      <div
                        key={row.label}
                        className={`grid grid-cols-[minmax(0,1fr)_92px_82px] items-center px-4 py-2.5 text-xs transition-colors hover:bg-white/[0.025] sm:grid-cols-[minmax(0,1fr)_130px_110px] ${
                          rowIndex % 2 === 1 ? "bg-white/[0.01]" : ""
                        }`}
                      >
                        <span className="min-w-0 truncate pr-3 text-[11px] text-slate-400" title={row.label}>
                          {row.label}
                        </span>
                        <span className="text-right font-semibold tabular-nums text-slate-200">
                          {row.seasonValue ?? "—"}
                        </span>
                        <span className="text-right font-semibold tabular-nums text-blue-300">
                          {row.per90Value ?? "—"}
                        </span>
                      </div>
                    ))}
                  </div>
                </section>
              );
            })}
          </div>
        </details>

        <p className="text-[10px] text-slate-600">
          Season totals and per-90 rates come from the latest available source snapshot. A dash means that metric was not supplied for this player.
        </p>

        {error && (
          <div className="rounded-lg border border-amber-500/20 bg-amber-500/[0.06] px-3 py-2 text-[10px] text-amber-300">
            Full profile could not be loaded. Showing the available search data.
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  type ResultTab = "overview" | "profile" | "tactical" | "similar" | "report";
  // shared data
  const [teams, setTeams] = useState<Team[]>([]);
  const [teamsLoading, setTeamsLoading] = useState(true);
  const [selectedTeam, setSelectedTeam] = useState<string | null>(null);
  const [selectedPlayer, setSelectedPlayer] = useState<Player | null>(null);
  const [selectedPlayerDetail, setSelectedPlayerDetail] = useState<Player | null>(null);
  const [playerDetailLoading, setPlayerDetailLoading] = useState(false);
  const [playerDetailError, setPlayerDetailError] = useState<string | null>(null);
  const [playerQuery, setPlayerQuery] = useState("");
  const [playerResults, setPlayerResults] = useState<Player[]>([]);
  const [showDropdown, setShowDropdown] = useState(false);
  const [teamPlayers, setTeamPlayers] = useState<PlayerSearchRow[]>([]);
  const [teamPlayersLoading, setTeamPlayersLoading] = useState(false);
  const [browseLeague, setBrowseLeague] = useState("");
  const [browseTeam, setBrowseTeam] = useState("");

  // compatibility (main)
  const [compatibility, setCompatibility] = useState<CompatibilityScore | null>(null);
  const [similarityReport, setSimilarityReport] = useState<SimilarityReport | null>(null);
  const [similarityBudget, setSimilarityBudget] = useState<SimilarityBudgetQuery | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingSimilar, setLoadingSimilar] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [setupError, setSetupError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<ResultTab>("overview");
  const [explanation, setExplanation] = useState<string | null>(null);
  const [isExplaining, setIsExplaining] = useState(false);
  const [explainError, setExplainError] = useState<string | null>(null);

  const searchRef = useRef<HTMLDivElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const browseRequestRef = useRef(0);

  useEffect(() => {
    getTeams()
      .then(setTeams)
      .catch(() => setTeams([]))
      .finally(() => setTeamsLoading(false));
  }, []);

  const selectedPlayerId = selectedPlayer?.id ?? null;

  useEffect(() => {
    if (!selectedPlayerId) return;

    let active = true;

    getPlayer(selectedPlayerId)
      .then((player) => {
        if (active) setSelectedPlayerDetail(player);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setPlayerDetailError(err instanceof Error ? err.message : "Failed to load player profile.");
      })
      .finally(() => {
        if (active) setPlayerDetailLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedPlayerId]);

  const handleSelectPlayer = (player: Player) => {
    setSelectedPlayer(player);
    setSelectedPlayerDetail(null);
    setPlayerDetailLoading(true);
    setPlayerDetailError(null);
    setPlayerQuery(player.name);
    setShowDropdown(false);
    setSetupError(null);
    setSimilarityBudget(null);
    setSimilarityReport(null);
  };

  const handleBrowseLeagueChange = (league: string | undefined) => {
    browseRequestRef.current += 1;
    setBrowseLeague(league ?? "");
    setBrowseTeam("");
    setTeamPlayers([]);
    setTeamPlayersLoading(false);
  };

  const handleBrowseTeamChange = (team: string | undefined) => {
    const requestId = browseRequestRef.current + 1;
    browseRequestRef.current = requestId;
    setBrowseTeam(team ?? "");
    setTeamPlayers([]);
    if (!team || !browseLeague) {
      setTeamPlayersLoading(false);
      return;
    }
    setTeamPlayersLoading(true);
    searchPlayersAdvanced({
      league: browseLeague,
      new_team: team,
      page: 1,
      page_size: 200,
    })
      .then((response) => {
        if (browseRequestRef.current === requestId) setTeamPlayers(response.results);
      })
      .catch(() => {
        if (browseRequestRef.current === requestId) setTeamPlayers([]);
      })
      .finally(() => {
        if (browseRequestRef.current === requestId) setTeamPlayersLoading(false);
      });
  };

  const handlePlayerSearch = useCallback((q: string) => {
    setPlayerQuery(q);
    setSelectedPlayer(null);
    setSelectedPlayerDetail(null);
    setPlayerDetailLoading(false);
    setPlayerDetailError(null);
    setSetupError(null);
    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (!q.trim()) { setPlayerResults([]); setShowDropdown(false); return; }
    debounceRef.current = setTimeout(async () => {
      const results = await searchPlayers(q, undefined, 10);
      setPlayerResults(results);
      setShowDropdown(true);
    }, 300);
  }, []);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) setShowDropdown(false);
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const handleAnalyze = async () => {
    if (!selectedPlayer) {
      setSetupError("Select a player before running the analysis.");
      return;
    }
    if (!selectedTeam) {
      setSetupError("Choose the target Thai League team in the first field above.");
      return;
    }
    setSetupError(null);
    setLoading(true); setError(null);
    setCompatibility(null); setSimilarityReport(null);
    setExplanation(null); setExplainError(null); setActiveTab("overview");

    try {
      // 1. Compatibility — main result, shown first
      const compatData = await getCompatibilityScore(selectedPlayer.id, selectedTeam);
      setCompatibility(compatData);

      // 2. Similar players — background
      setLoadingSimilar(true);
      getSimilarityReport(selectedPlayer.id, 10, selectedTeam, similarityBudget)
        .then(setSimilarityReport).catch(() => {}).finally(() => setLoadingSimilar(false));

    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to compute compatibility score.");
    } finally {
      setLoading(false);
    }
  };

  const applySimilarityBudget = (budget: SimilarityBudgetQuery | null) => {
    if (!selectedPlayer) return;
    setSimilarityBudget(budget);
    setLoadingSimilar(true);
    getSimilarityReport(selectedPlayer.id, 10, selectedTeam ?? undefined, budget)
      .then(setSimilarityReport)
      .catch(() => setSimilarityReport(null))
      .finally(() => setLoadingSimilar(false));
  };

  const handleTabChange = (tab: ResultTab) => {
    setActiveTab(tab);
    if (
      tab === "report"
      && !explanation
      && !isExplaining
      && selectedPlayer
      && selectedTeam
    ) {
      setIsExplaining(true);
      setExplainError(null);
      getCompatibilityReport(selectedPlayer.id, selectedTeam)
        .then((result) => setExplanation(result.markdown))
        .catch((err: unknown) => {
          setExplainError(err instanceof Error ? err.message : "Failed to build report.");
        })
        .finally(() => setIsExplaining(false));
    }
  };

  const radarData = compatibility?.dim_alignment.map((d) => ({
    dimension: d.dimension.length > 14 ? d.dimension.substring(0, 12) + "…" : d.dimension,
    Player: Math.round(d.player_projected),
    Threshold: Math.round(d.team_requirement),
  })) ?? [];

  const similarPlayers: SimilarCompatPlayer[] = similarityReport?.results ?? [];
  const selectedTeamName = teams.find((team) => team.id === selectedTeam)?.name ?? "Selected team";
  const playerRole = compatibility?.player_profile?.role ?? "attacker";
  const orderedDimensions = compatibility
    ? [...compatibility.dim_alignment].sort((a, b) => (b.importance ?? 0) - (a.importance ?? 0))
    : [];
  const metThresholdCount = compatibility?.dim_alignment.filter((dim) => dim.match === "strong").length ?? 0;
  const majorGapCount = compatibility?.dim_alignment.filter((dim) => dim.match === "weak").length ?? 0;

  const scoreColor = !compatibility
    ? "#3b82f6"
    : compatibility.compatibility_score >= 78
      ? "#10b981"
      : compatibility.compatibility_score >= 62
        ? "#3b82f6"
        : compatibility.compatibility_score >= 48
          ? "#f59e0b"
          : "#ef4444";

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* ── Page Header ─────────────────────────────────────────────── */}
      <div className="flex items-start gap-4">
        <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-600/15 border border-blue-500/20 shrink-0">
          <Target className="h-5 w-5 text-blue-400" />
        </div>
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">Team Compatibility Engine</h1>
          <p className="text-sm text-[var(--muted-foreground)] mt-0.5">
            Analyse how well a player fits a team&apos;s tactical identity
          </p>
        </div>
      </div>

      {/* ── Main Grid ───────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 xl:grid-cols-[340px_1fr] gap-6">

        {/* ── Left Panel — Selection ──────────────────────────────────── */}
        <div className="space-y-4">
          <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                <Target className="h-4 w-4 text-blue-400" />
                Analysis Setup
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {teamsLoading && <ServerLoading compact />}

              {/* Target Team */}
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-400 uppercase tracking-wide">Select Team</label>
                <Select
                  value={selectedTeam ?? ""}
                  onValueChange={(v) => {
                    setSelectedTeam(v);
                    setSetupError(null);
                  }}
                  disabled={teamsLoading}
                >
                  <SelectTrigger aria-label="Target team" className="h-10 text-sm bg-[#1e293b]/50 border-[var(--card-border)]">
                    <SelectValue placeholder="Choose a team…" />
                  </SelectTrigger>
                  <SelectContent>
                    {teams.map((t) => (
                      <SelectItem key={t.id} value={t.id}>{t.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Player search */}
              <div className="space-y-1.5" ref={searchRef}>
                <label className="text-xs font-medium text-slate-400 uppercase tracking-wide">Search Player</label>
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-500 pointer-events-none" />
                  <input
                    type="text"
                    value={playerQuery}
                    onChange={(e) => handlePlayerSearch(e.target.value)}
                    onFocus={() => playerResults.length > 0 && setShowDropdown(true)}
                    placeholder="Search by name…"
                    className="w-full h-10 pl-9 pr-3 rounded-lg text-sm bg-[#1e293b]/50 border border-[var(--card-border)] text-slate-200 placeholder:text-slate-500 outline-none focus:border-blue-500/50 focus:ring-1 focus:ring-blue-500/30 transition-colors"
                  />
                  {showDropdown && playerResults.length > 0 && (
                    <div className="absolute z-50 mt-1 w-full rounded-lg border border-[var(--card-border)] bg-[#111827] shadow-xl overflow-hidden">
                      {playerResults.map((p) => (
                        <button
                          key={p.id}
                          onClick={() => handleSelectPlayer(p)}
                          className="w-full flex items-center gap-3 px-3 py-2.5 hover:bg-[#1e293b] transition-colors text-left"
                        >
                          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-blue-600/15 text-blue-300 text-[10px] font-bold shrink-0">
                            {(p.position_code ?? p.position ?? "?").substring(0, 3).toUpperCase()}
                          </span>
                          <div>
                            <p className="text-sm text-slate-200 font-medium">{p.name}</p>
                            <p className="text-[10px] text-slate-500">
                              {p.nationality ?? "—"}{p.age ? ` · ${p.age}y` : ""}
                            </p>
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
                {selectedPlayer && (
                  <div className="flex items-center gap-2 mt-1 px-1">
                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                    <span className="text-xs text-emerald-400 truncate">{selectedPlayer.name}</span>
                  </div>
                )}
              </div>

              {/* Divider */}
              <div className="flex items-center gap-3">
                <div className="flex-1 h-px bg-[var(--card-border)]" />
                <span className="text-[10px] text-slate-500 uppercase tracking-wider">or browse by team</span>
                <div className="flex-1 h-px bg-[var(--card-border)]" />
              </div>

              {/* Browse player from a source team */}
              <div className="space-y-2">
                <LeagueTeamPicker
                  league={browseLeague || undefined}
                  team={browseTeam || undefined}
                  onLeagueChange={handleBrowseLeagueChange}
                  onTeamChange={handleBrowseTeamChange}
                  leagueLabel="Player League"
                  teamLabel="Player Team"
                  allowAllLeagues={false}
                />

                {browseTeam && (
                  teamPlayersLoading ? (
                    <div className="flex items-center justify-center py-4">
                      <div className="h-4 w-4 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
                    </div>
                  ) : teamPlayers.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-2">No players found.</p>
                  ) : (
                    <div className="max-h-48 overflow-y-auto rounded-lg border border-[var(--card-border)] bg-[#111827]/60 divide-y divide-[var(--card-border)]">
                      {teamPlayers.map((p) => (
                        <button
                          key={p.id}
                          onClick={() => handleSelectPlayer({ ...p })}
                          className={`w-full flex items-center gap-3 px-3 py-2 hover:bg-[#1e293b] transition-colors text-left ${
                            selectedPlayer?.id === p.id ? "bg-blue-600/10 border-l-2 border-l-blue-400" : ""
                          }`}
                        >
                          <span className="flex h-6 w-6 items-center justify-center rounded bg-blue-600/15 text-blue-300 text-[9px] font-bold shrink-0">
                            {(p.position_code ?? p.position ?? "?").substring(0, 3).toUpperCase()}
                          </span>
                          <div className="flex-1 min-w-0">
                            <p className="text-xs text-slate-200 font-medium truncate">{p.name}</p>
                            <p className="text-[10px] text-slate-500">
                              {p.nationality ?? "—"}{p.age ? ` · ${p.age}y` : ""}
                            </p>
                          </div>
                          {selectedPlayer?.id === p.id && (
                            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                          )}
                        </button>
                      ))}
                    </div>
                  )
                )}
              </div>

              {/* Analyze button */}
              <Button
                onClick={handleAnalyze}
                disabled={loading}
                className="w-full h-10 bg-blue-600 hover:bg-blue-500 text-white font-semibold text-sm rounded-lg disabled:opacity-40 disabled:cursor-not-allowed transition-colors gap-2"
              >
                {loading ? (
                  <>
                    <div className="h-4 w-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    Analysing…
                  </>
                ) : (
                  <>
                    <Target className="h-4 w-4" />
                    Analyse Compatibility
                  </>
                )}
              </Button>

              <p className={`text-[11px] leading-relaxed ${
                selectedPlayer && selectedTeam ? "text-emerald-400" : "text-slate-500"
              }`}>
                {selectedPlayer && selectedTeam
                  ? `Ready to analyse ${selectedPlayer.name} for ${selectedTeamName}.`
                  : selectedPlayer
                    ? "Player selected. Choose the target team above to continue."
                    : "Choose a target team and a player to run compatibility analysis."}
              </p>

              {setupError && (
                <div role="alert" className="rounded-lg bg-amber-500/10 border border-amber-500/20 p-3 text-xs text-amber-300 flex items-start gap-2">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  {setupError}
                </div>
              )}

              {error && (
                <div className="rounded-lg bg-red-500/10 border border-red-500/20 p-3 text-xs text-red-400 flex items-start gap-2">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  {error}
                </div>
              )}
            </CardContent>
          </Card>

        </div>

        {/* ── Right Panel — Results ──────────────────────────────────── */}
        <div className="space-y-5">
          {loading && <Spinner label="Computing compatibility score…" />}

          {!loading && !compatibility && !error && (
            <div className="flex flex-col items-center justify-center h-full min-h-[400px] text-center space-y-4 rounded-xl border border-dashed border-[var(--card-border)] bg-[var(--card)]/30 p-12">
              <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-blue-600/10 border border-blue-500/20">
                <Target className="h-7 w-7 text-blue-400/60" />
              </div>
              <div>
                <p className="text-slate-300 font-medium">Select a team and player to begin</p>
                <p className="text-sm text-slate-500 mt-1">
                  The engine will compare a role profile with the team&apos;s tactical requirements
                </p>
              </div>
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <ChevronRight className="h-3.5 w-3.5" />
                Role-aware percentiles · transparent requirement gaps · data confidence
              </div>
            </div>
          )}

          {compatibility && !loading && (
            <div className="space-y-5">

              <div className="flex gap-1 overflow-x-auto rounded-xl border border-[var(--card-border)] bg-[var(--card)] p-1.5">
                {([
                  ["overview", "Overview"],
                  ["profile", "Player Profile"],
                  ["tactical", "Tactical Alignment"],
                  ["similar", "Similar Players"],
                  ["report", "Report"],
                ] as const).map(([tab, label]) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => handleTabChange(tab)}
                    className={`whitespace-nowrap rounded-lg px-4 py-2 text-xs font-medium transition-colors ${
                      activeTab === tab
                        ? "bg-blue-600/20 text-blue-300"
                        : "text-slate-500 hover:bg-white/[0.04] hover:text-slate-300"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {activeTab === "profile" && selectedPlayer && (
              <PlayerSnapshotCard
                player={selectedPlayerDetail ?? selectedPlayer}
                loading={playerDetailLoading}
                error={playerDetailError}
              />
              )}

              {/* Section 1: Score Hero */}
              {activeTab === "overview" && (
              <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl overflow-hidden">
                <div className="h-0.5 w-full" style={{ backgroundColor: scoreColor }} />
                <CardContent className="p-6">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-8 items-center">
                    <div className="flex flex-col items-center justify-center gap-1">
                      <ScoreGauge
                        score={Math.round(compatibility.compatibility_score)}
                        verdict={compatibility.verdict}
                      />
                      <p className="text-center text-[11px] text-slate-500">
                        Tactical scouting index — not a transfer-success probability
                      </p>
                    </div>
                    <div className="space-y-4">
                      <div>
                        <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide">Supporting Context</p>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
                          Tactical Requirement Fit is the headline score. The radar and Dimension Alignment table explain how it was calculated.
                        </p>
                      </div>
                      <ComponentBar label="Role Quality" value={compatibility.components.quality_score} weight="context only" color="#8b5cf6" />
                      <ComponentBar label="Sample Reliability" value={compatibility.components.readiness_score} weight="not scored" color="#06b6d4" />
                      <div className="flex items-center justify-between border-t border-[var(--card-border)] pt-3 text-xs">
                        <span className="text-slate-500">Data Confidence (not scored)</span>
                        <span className="font-mono text-slate-300">{compatibility.components.data_confidence.toFixed(0)}%</span>
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
              )}

              {/* Section 2: Radar + Dim Alignment side by side */}
              {activeTab === "tactical" && (
              <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
                <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                  <CardHeader className="pb-0">
                    <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                      <Activity className="h-4 w-4 text-blue-400" />
                      Role Fit Profile
                    </CardTitle>
                    <p className="text-xs text-[var(--muted-foreground)]">
                      Blue is {selectedPlayer?.name}&apos;s percentile; orange is the {selectedTeamName} threshold for {playerRole}
                    </p>
                    <div className="flex flex-wrap gap-2 pt-2">
                      <Badge className="bg-emerald-500/10 border-emerald-500/20 text-emerald-400 text-[11px]">
                        {metThresholdCount}/8 thresholds met
                      </Badge>
                      {majorGapCount > 0 && (
                        <Badge className="bg-amber-500/10 border-amber-500/20 text-amber-400 text-[11px]">
                          {majorGapCount} major {majorGapCount === 1 ? "gap" : "gaps"}
                        </Badge>
                      )}
                    </div>
                  </CardHeader>
                  <CardContent className="pt-2">
                    <div
                      className="min-w-0 w-full"
                      role="img"
                      aria-label={`${selectedPlayer?.name} percentile profile compared with the ${selectedTeamName} ${playerRole} role threshold`}
                    >
                      <ResponsiveContainer
                        width="100%"
                        height={300}
                        minWidth={0}
                        initialDimension={{ width: 520, height: 300 }}
                      >
                        <RadarChart data={radarData} margin={{ top: 10, right: 30, bottom: 10, left: 30 }}>
                          <PolarGrid stroke="#1e293b" />
                          <PolarAngleAxis dataKey="dimension" tick={{ fill: "#94a3b8", fontSize: 11 }} />
                          <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
                          <Radar name="Player percentile" dataKey="Player" stroke="#3b82f6" fill="#3b82f6" fillOpacity={0.22} strokeWidth={2} />
                          <Radar name="Role threshold" dataKey="Threshold" stroke="#f97316" fill="#f97316" fillOpacity={0.10} strokeWidth={2} />
                          <Tooltip
                            contentStyle={{ background: "#111827", border: "1px solid #1e293b", borderRadius: 8, fontSize: 12 }}
                            itemStyle={{ color: "#e2e8f0" }}
                            labelStyle={{ color: "#94a3b8" }}
                          />
                          <Legend wrapperStyle={{ fontSize: "12px", color: "#94a3b8" }} />
                        </RadarChart>
                      </ResponsiveContainer>
                    </div>
                    <p className="text-[11px] text-slate-500 text-center">
                      The lines do not need to overlap. Blue above orange meets the role threshold; high-priority axes affect the score more.
                    </p>
                  </CardContent>
                </Card>

                <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                      <TrendingUp className="h-4 w-4 text-blue-400" />
                      Role Requirements
                    </CardTitle>
                    <p className="text-xs text-[var(--muted-foreground)]">
                      Sorted by importance. Lower-priority gaps affect the score less.
                    </p>
                  </CardHeader>
                  <CardContent className="p-0">
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-[var(--card-border)]">
                            <th className="text-left px-4 py-2.5 text-slate-500 font-medium w-[28%]">Dimension</th>
                            <th className="text-left px-4 py-2.5 text-slate-500 font-medium w-[27%]">Player</th>
                            <th className="text-left px-4 py-2.5 text-slate-500 font-medium w-[27%]">Target</th>
                            <th className="text-right px-4 py-2.5 text-slate-500 font-medium w-[18%]">Match</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--card-border)]">
                          {orderedDimensions.map((dim) => {
                            const gapColor =
                              dim.match === "strong" ? "text-emerald-400"
                                : dim.match === "moderate" ? "text-amber-400"
                                  : "text-red-400";
                            return (
                              <tr key={dim.dimension} className="hover:bg-[#1e293b]/30 transition-colors">
                                <td className="px-4 py-2.5">
                                  <p className="text-slate-300 font-medium">{dim.dimension}</p>
                                  <p className="text-[11px] text-slate-600">Priority {(dim.importance ?? 0).toFixed(0)}%</p>
                                </td>
                                <td className="px-4 py-3">
                                  <div className="flex items-center gap-2">
                                    <div className="flex-1 h-1.5 bg-[#0c0f1a] rounded-full overflow-hidden min-w-[60px]">
                                      <div className="h-full bg-blue-500 rounded-full" style={{ width: `${dim.player_projected}%` }} />
                                    </div>
                                    <span className="text-slate-300 font-mono w-8 text-right">{dim.player_projected.toFixed(0)}</span>
                                  </div>
                                </td>
                                <td className="px-4 py-3">
                                  <div className="flex items-center gap-2">
                                    <div className="flex-1 h-1.5 bg-[#0c0f1a] rounded-full overflow-hidden min-w-[60px]">
                                      <div className="h-full bg-orange-500 rounded-full" style={{ width: `${dim.team_requirement}%` }} />
                                    </div>
                                    <span className="text-slate-300 font-mono w-8 text-right">{dim.team_requirement.toFixed(0)}</span>
                                  </div>
                                </td>
                                <td className="px-4 py-3">
                                  <div className="flex items-center justify-end gap-2">
                                    <span className={`font-mono text-[10px] ${gapColor}`}>
                                      {dim.gap >= 0 ? "+" : ""}{dim.gap.toFixed(1)}
                                    </span>
                                    <MatchBadge match={dim.match as "strong" | "moderate" | "weak"} />
                                  </div>
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </CardContent>
                </Card>
              </div>
              )}

              {/* Section 3: Compact fit summary */}
              {activeTab === "overview" && (
              <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                <CardContent className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4 md:gap-6">
                  <div>
                    <p className="text-xs font-semibold text-emerald-400 flex items-center gap-2 mb-2">
                      <CheckCircle2 className="h-3.5 w-3.5" /> Best matched qualities
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {compatibility.strengths.length === 0 ? (
                        <span className="text-xs text-slate-500">No clear strength</span>
                      ) : compatibility.strengths.map((strength) => (
                        <Badge key={strength} className="bg-emerald-500/10 border-emerald-500/20 text-emerald-400 text-[11px]">
                          {strength}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <div className="md:border-l md:border-[var(--card-border)] md:pl-6">
                    <p className="text-xs font-semibold text-amber-400 flex items-center gap-2 mb-2">
                      <AlertTriangle className="h-3.5 w-3.5" /> Areas to review
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {compatibility.weaknesses.length === 0 ? (
                        <span className="text-xs text-slate-500">No major gap</span>
                      ) : compatibility.weaknesses.map((weakness) => (
                        <Badge key={weakness} className="bg-amber-500/10 border-amber-500/20 text-amber-400 text-[11px]">
                          {weakness}
                        </Badge>
                      ))}
                    </div>
                  </div>
                </CardContent>
              </Card>
              )}

              {activeTab === "overview" && compatibility.squad_context && (
                <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                  <CardHeader className="pb-2">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                          <Users className="h-4 w-4 text-cyan-400" />
                          Current Squad Context
                        </CardTitle>
                        <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                          Observed competition for the {compatibility.squad_context.candidate_role} role. This does not change the compatibility score.
                        </p>
                      </div>
                      <Badge className={`text-[10px] ${
                        compatibility.squad_context.depth_status === "thin"
                          ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-400"
                          : compatibility.squad_context.depth_status === "balanced"
                            ? "bg-amber-500/10 border-amber-500/20 text-amber-400"
                            : "bg-red-500/10 border-red-500/20 text-red-400"
                      }`}>
                        {compatibility.squad_context.depth_label}
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">Observed role players</p>
                        <p className="mt-1 font-mono text-xl font-semibold text-slate-200">{compatibility.squad_context.comparable_role_players}</p>
                      </div>
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">Established (450+ min)</p>
                        <p className="mt-1 font-mono text-xl font-semibold text-slate-200">{compatibility.squad_context.reliable_comparable_role_players}</p>
                      </div>
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">Candidate vs median</p>
                        <p className={`mt-1 font-mono text-xl font-semibold ${(compatibility.squad_context.candidate_vs_median ?? 0) >= 0 ? "text-emerald-400" : "text-amber-400"}`}>
                          {compatibility.squad_context.candidate_vs_median === null
                            ? "n/a"
                            : `${compatibility.squad_context.candidate_vs_median >= 0 ? "+" : ""}${compatibility.squad_context.candidate_vs_median.toFixed(1)}`}
                        </p>
                      </div>
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">Opportunity context</p>
                        <p className="mt-1 font-mono text-xl font-semibold text-cyan-400">{compatibility.squad_context.squad_opportunity_score.toFixed(0)}</p>
                      </div>
                    </div>
                    {compatibility.squad_context.role_players.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {compatibility.squad_context.role_players.slice(0, 4).map((row) => (
                          <span key={row.player_id} className="rounded-md border border-[var(--card-border)] bg-[#0c0f1a]/60 px-2.5 py-1.5 text-[11px] text-slate-400">
                            {row.player_name} <span className="font-mono text-slate-500">{row.role_quality.toFixed(0)}</span>
                          </span>
                        ))}
                      </div>
                    )}
                    <p className="flex items-start gap-2 text-[11px] text-slate-600">
                      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      {compatibility.squad_context.coverage_note}
                    </p>
                  </CardContent>
                </Card>
              )}

              {activeTab === "report" && (
                <ExplanationPanel
                  markdown={explanation}
                  isLoading={isExplaining}
                  error={explainError}
                  title="รายงานความเข้ากัน"
                  description="สรุปคะแนน จุดที่เข้ากัน ช่องว่าง และข้อจำกัดจาก Compatibility Index"
                />
              )}

              {activeTab === "similar" && (
              <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                    <Users className="h-4 w-4 text-blue-400" />
                    Similar Players · Learned V3
                  </CardTitle>
                  <p className="text-xs text-[var(--muted-foreground)]">
                    ML ranking from 23 role-normalized features for players most similar to {selectedPlayer?.name}
                  </p>
                  <div className="mt-3">
                    <SimilarityBudgetFilter
                      key={selectedPlayer?.id ?? "similarity-budget"}
                      active={similarityReport?.budget_filter}
                      loading={loadingSimilar}
                      onApply={(budget) => applySimilarityBudget(budget)}
                      onClear={() => applySimilarityBudget(null)}
                    />
                  </div>
                  <p className="mt-1 text-[10px] leading-relaxed text-slate-500">
                    Estimated values are dated snapshots, not asking prices. The value screen is an explainable
                    decision-support index—not a financial ROI or transfer-success prediction.
                  </p>
                </CardHeader>
                <CardContent>
                  {loadingSimilar ? (
                    <div className="flex items-center gap-3 py-6 justify-center">
                      <div className="h-5 w-5 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
                      <span className="text-sm text-slate-500">Finding similar players…</span>
                    </div>
                  ) : similarPlayers.length === 0 ? (
                    <p className="text-sm text-slate-500 py-4 text-center">
                      {similarityReport?.budget_filter?.active
                        ? "ไม่พบผู้เล่นที่มีข้อมูลราคาประเมินและอยู่ภายในงบนี้ ลองเพิ่มงบหรือล้างตัวกรอง"
                        : "No similar players found."}
                    </p>
                  ) : (
                    <div className="space-y-6">
                      {similarityReport && <SimilarPlayersRadar report={similarityReport} />}
                      <div className="grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-3 gap-3">
                        {similarPlayers.map((p, i) => (
                          <SimilarPlayerCard key={p.id} player={p} rank={i + 1} />
                        ))}
                      </div>
                    </div>
                  )}
                </CardContent>
              </Card>
              )}

            </div>
          )}
        </div>
      </div>
    </div>
  );
}
