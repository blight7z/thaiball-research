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
import { useLanguage, type Language } from "@/components/i18n";
import { ExplanationPanel } from "@/components/ai/ExplanationPanel";
import { LeagueTeamPicker } from "@/components/players/LeagueTeamPicker";
import { ShortlistButton } from "@/components/shortlist/ShortlistButton";
import { formatMarketValueDual, MARKET_VALUE_RATE_NOTE } from "@/lib/currency";
import { localizePreferredFoot, localizeQuotaStatus } from "@/lib/player-labels";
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

const DIMENSION_LABELS: Record<string, Record<Language, string>> = {
  Finishing: { en: "Finishing", th: "การจบสกอร์" },
  Shooting: { en: "Shooting", th: "การยิง" },
  Creativity: { en: "Creativity", th: "การสร้างสรรค์เกม" },
  Passing: { en: "Passing", th: "การจ่ายบอล" },
  Progression: { en: "Progression", th: "การพาบอลขึ้นหน้า" },
  Dribbling: { en: "Dribbling", th: "การเลี้ยงบอล" },
  "Box Presence": { en: "Box Presence", th: "การเล่นในกรอบเขตโทษ" },
  Pressing: { en: "Pressing", th: "การเพรสซิ่ง" },
};

const METRIC_LABELS_TH: Record<string, string> = {
  Rating: "เรตติ้ง",
  Matches: "จำนวนนัด",
  Starts: "ตัวจริง",
  Minutes: "นาทีที่ลงเล่น",
  "Minutes / match": "นาทีต่อนัด",
  Goals: "ประตู",
  Assists: "แอสซิสต์",
  "G+A": "ประตู + แอสซิสต์",
  "Goal involvement": "การมีส่วนร่วมกับประตู",
  xG: "ประตูคาดหวัง (xG)",
  xGOT: "xG จากลูกยิงตรงกรอบ",
  "Non-penalty xG": "xG ไม่รวมจุดโทษ",
  npxG: "npxG",
  xA: "แอสซิสต์คาดหวัง (xA)",
  "Big chances created": "โอกาสสำคัญที่สร้าง",
  Shots: "การยิง",
  "Shots on target": "ยิงตรงกรอบ",
  "Headed shots": "ลูกโหม่ง",
  Touches: "การสัมผัสบอล",
  "Box touches": "สัมผัสบอลในกรอบ",
  "Chances created": "โอกาสที่สร้าง",
  "Accurate passes": "จ่ายบอลสำเร็จ",
  "Pass accuracy": "ความแม่นยำในการจ่าย",
  "Accurate long balls": "บอลยาวสำเร็จ",
  "Long-ball accuracy": "ความแม่นยำของบอลยาว",
  "Successful crosses": "เปิดบอลสำเร็จ",
  "Cross accuracy": "ความแม่นยำในการเปิดบอล",
  "Successful dribbles": "เลี้ยงบอลสำเร็จ",
  "Dribble success": "อัตราเลี้ยงบอลสำเร็จ",
  Tackles: "การเข้าสกัด",
  Interceptions: "การตัดบอล",
  Recoveries: "การแย่งบอลกลับ",
  "Defensive actions": "การเล่นเกมรับ",
  "Duels won": "ชนะการดวล",
  "Duel win rate": "อัตราชนะการดวล",
  "Aerials won": "ชนะลูกกลางอากาศ",
  "Aerial win rate": "อัตราชนะลูกกลางอากาศ",
  "Blocked shots": "บล็อกลูกยิง",
  Clearances: "การสกัดบอลทิ้ง",
  "Dribbled past": "ถูกเลี้ยงผ่าน",
  "Clean sheets": "คลีนชีต",
  "Goals conceded on pitch": "เสียประตูขณะอยู่ในสนาม",
  "Goals conceded": "ประตูที่เสีย",
  "xG against": "xG ที่เสียให้คู่แข่ง",
  "Fouls won": "เรียกฟาวล์",
  Dispossessed: "เสียการครองบอล",
  "Fouls committed": "ทำฟาวล์",
  "Yellow cards": "ใบเหลือง",
  "Red cards": "ใบแดง",
};

function localizeDimension(value: string, language: Language): string {
  return DIMENSION_LABELS[value]?.[language] ?? value;
}

function localizeMetric(value: string, language: Language): string {
  return language === "th" ? METRIC_LABELS_TH[value] ?? value : value;
}

function localizeValueVerdict(value: string, fallback: string, language: Language): string {
  if (language === "en") return fallback;
  const labels: Record<string, string> = {
    insufficient_evidence: "ต้องมีข้อมูลเพิ่มเติม",
    low_fit: "ความเข้ากันเชิงแท็กติกต่ำ",
    premium_review: "ควรตรวจสอบงบประมาณ",
    promising: "มีความคุ้มค่าน่าสนใจ",
    balanced: "ควรสเกาต์เพิ่มเติม",
    compare_alternatives: "ควรเปรียบเทียบตัวเลือกอื่น",
    insufficient_data: "ข้อมูลยังไม่เพียงพอ",
  };
  return labels[value] ?? fallback;
}

function localizePriceBand(value: string | null, fallback: string, language: Language): string {
  if (language === "en") return fallback;
  const labels: Record<string, string> = {
    budget: "ราคาค่อนข้างต่ำ",
    mid_market: "ราคาตลาดระดับกลาง",
    premium: "ราคาสูง",
    top_market: "ราคากลุ่มบน",
  };
  return value ? labels[value] ?? fallback : fallback;
}

function localizeMarketValue(
  marketValueEur: number | null | undefined,
  marketValueText: string | null | undefined,
  language: Language,
): string {
  return formatMarketValueDual(marketValueEur, marketValueText, language);
}

// ─── Score Gauge (large, from compatibility route) ─────────────────────────

function ScoreGauge({ score, verdict }: { score: number; verdict: string }) {
  const { translate } = useLanguage();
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
          {translate({ en: "TACTICAL ALIGNMENT", th: "ความเข้ากันเชิงแท็กติก" })}
        </text>
        <text x="100" y="104" textAnchor="middle" fill="white" fontSize="36" fontWeight="bold" fontFamily="inherit">
          {Math.round(score)}
        </text>
        <text x="100" y="127" textAnchor="middle" fill="#94a3b8" fontSize="13" fontFamily="inherit">
          / 100
        </text>
      </svg>
      <span style={{ color }} className="text-base font-semibold tracking-wide">
        {translate({
          en: verdict,
          th:
            verdict === "High Tactical Alignment" ? "ความเข้ากันเชิงแท็กติกสูง"
              : verdict === "Good Tactical Alignment" ? "ความเข้ากันเชิงแท็กติกค่อนข้างดี"
                : verdict === "Moderate Tactical Alignment" ? "ความเข้ากันเชิงแท็กติกปานกลาง"
                  : verdict === "Low Tactical Alignment" ? "ความเข้ากันเชิงแท็กติกต่ำ"
                    : verdict,
        })}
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
  const { translate } = useLanguage();
  const cfg = {
    strong: {
      cls: "bg-emerald-500/15 text-emerald-400 border-emerald-500/30",
      label: translate({ en: "Strong", th: "ดี" }),
    },
    moderate: {
      cls: "bg-amber-500/15 text-amber-400 border-amber-500/30",
      label: translate({ en: "Moderate", th: "ปานกลาง" }),
    },
    weak: {
      cls: "bg-red-500/15 text-red-400 border-red-500/30",
      label: translate({ en: "Weak", th: "ควรพิจารณา" }),
    },
  }[match];
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${cfg.cls}`}>
      {cfg.label}
    </span>
  );
}

// ─── Similar Player Card (from compatibility route) ────────────────────────

function displayDate(value?: string | null, locale = "en-GB"): string {
  if (!value) return "—";
  const parsed = new Date(`${value.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat(locale, {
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
  const { language, translate } = useLanguage();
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
              {player.role ?? player.position ?? translate({ en: "Attacker", th: "ผู้เล่นเกมรุก" })}
              {player.nationality ? ` · ${player.nationality}` : ""}
              {player.age ? ` · ${player.age} ${translate({ en: "years", th: "ปี" })}` : ""}
            </p>
          </div>
        </div>
        <div className="text-right shrink-0">
          <p className="text-base font-bold" style={{ color }}>{score.toFixed(1)}/100</p>
          <p className="text-[10px] text-slate-500">
            {player.scoring_method === "v2.1-fallback"
              ? translate({ en: "V2.1 fallback", th: "ใช้ V2.1 สำรอง" })
              : translate({ en: "ML similarity", th: "ความคล้ายจาก ML" })}
          </p>
        </div>
      </div>
      <div className="h-1 bg-[#0c0f1a] rounded-full overflow-hidden">
        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${Math.min(score, 100)}%`, backgroundColor: color }} />
      </div>
      {player.scoring_method === "learned-v3" && player.v2_1_similarity_score != null && (
        <div className="flex flex-wrap items-center justify-between gap-1 text-[10px]">
          <span className="text-slate-500">
            {translate({ en: "8-axis visual agreement", th: "ความสอดคล้องของกราฟ 8 แกน" })} {player.v2_1_similarity_score.toFixed(1)}/100
          </span>
          {player.different_in.length > 0 && (
            <span className="text-amber-300">
              {translate({ en: "Gaps", th: "จุดต่าง" })}: {player.different_in.map((item) => localizeDimension(item, language)).join(", ")}
            </span>
          )}
        </div>
      )}
      <div className="flex items-center justify-between text-[10px] text-slate-500">
        <span>{Math.round(player.minutes).toLocaleString()} {translate({ en: "minutes", th: "นาที" })}</span>
        <span>{translate({ en: "comparison confidence", th: "ความมั่นใจในการเปรียบเทียบ" })} {player.comparison_confidence.toFixed(0)}%</span>
      </div>
      <div className="flex items-center justify-between rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/45 px-3 py-2">
        <div>
          <p className="text-[10px] uppercase tracking-wide text-slate-500">
            {translate({ en: "Estimated market value", th: "มูลค่าตลาดโดยประมาณ" })}
          </p>
          <p className="text-sm font-semibold text-slate-100">
            {localizeMarketValue(player.market_value_eur, player.market_value_text, language)}
          </p>
        </div>
        {value?.price_band_label && (
          <span className="rounded-full border border-slate-600/70 bg-slate-800/70 px-2 py-0.5 text-[10px] text-slate-300">
            {localizePriceBand(value.price_band, value.price_band_label, language)}
          </span>
        )}
      </div>
      {value?.status === "available" && value.screening_score != null && (
        <div className="space-y-2 rounded-lg border border-blue-500/20 bg-blue-500/[0.04] p-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-[10px] uppercase tracking-wide text-slate-500">
                {translate({ en: "Relative value screen", th: "การประเมินความคุ้มค่าเบื้องต้น" })}
              </p>
              <p className="text-lg font-bold text-slate-100">
                {value.screening_score.toFixed(0)}
                <span className="text-xs font-normal text-slate-500">/100</span>
              </p>
            </div>
            <span className={`rounded-full border px-2 py-1 text-[10px] font-semibold ${valueVerdictClass(value.verdict)}`}>
              {localizeValueVerdict(value.verdict, value.verdict_label, language)}
            </span>
          </div>
          <div className="grid grid-cols-4 gap-1 text-center">
            {[
              [translate({ en: "Tactical", th: "แท็กติก" }), value.tactical_fit_score],
              [translate({ en: "Quality", th: "คุณภาพ" }), value.role_quality_score],
              [translate({ en: "Price", th: "ราคา" }), value.relative_cost_score],
              [translate({ en: "Runway", th: "ศักยภาพ" }), value.development_runway_score],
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
          {localizeValueVerdict(value.verdict, value.verdict_label, language)}
        </div>
      )}
      {player.similar_in.length > 0 && (
        <div className="space-y-1">
          <p className="text-[10px] text-slate-500 uppercase tracking-wide">
            {translate({ en: "Similar in", th: "คล้ายกันด้าน" })}
          </p>
          <div className="flex flex-wrap gap-1">
            {player.similar_in.slice(0, 4).map((t) => (
              <span key={t} className="rounded-full bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-400">
                {localizeDimension(t, language)}
              </span>
            ))}
          </div>
        </div>
      )}
      {player.different_in.length > 0 && (
        <div className="space-y-1">
          <p className="text-[10px] text-slate-500 uppercase tracking-wide">
            {translate({ en: "Different in", th: "ต่างกันด้าน" })}
          </p>
          <div className="flex flex-wrap gap-1">
            {player.different_in.slice(0, 3).map((t) => (
              <span key={t} className="rounded-full bg-red-500/10 border border-red-500/20 px-2 py-0.5 text-[10px] text-red-400">
                {localizeDimension(t, language)}
              </span>
            ))}
          </div>
        </div>
      )}
      {player.current_team && (
        <p className="text-[10px] text-slate-500">
          {translate({ en: "Current team", th: "ทีมปัจจุบัน" })}: <span className="text-slate-400">{player.current_team}</span>
        </p>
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
  const { language, translate } = useLanguage();
  const dateLocale = language === "th" ? "th-TH" : "en-GB";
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
      title: translate({ en: "Playing time", th: "เวลาลงเล่น" }),
      metrics: [
        { label: "Rating", value: displayStat(player.before_rating, 2) },
        { label: "Matches", value: displayStat(player.before_matches) },
        { label: "Starts", value: displayStat(player.before_started) },
        { label: "Minutes", value: displayStat(player.before_minutes) },
        { label: "Minutes / match", value: displayStat(player.before_minutes_per_match, 1) },
      ],
    },
    {
      title: translate({ en: "Attacking output & expected goals", th: "ผลงานเกมรุกและประตูคาดหวัง" }),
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
      title: translate({ en: "Shooting & box presence", th: "การยิงและการเล่นในกรอบ" }),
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
      title: translate({ en: "Passing, creation & carrying", th: "การจ่ายบอล สร้างสรรค์ และพาบอล" }),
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
      title: translate({ en: "Defending & duels", th: "เกมรับและการดวล" }),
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
      title: translate({ en: "Possession & discipline", th: "การครองบอลและวินัย" }),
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
              {club ?? translate({ en: "Unknown club", th: "ไม่ทราบสโมสร" })}
              {league ? ` · ${league}` : ""}
              {player.season ? ` · ${player.season}` : ""}
            </p>
            <div className="mt-3 flex flex-wrap gap-1.5">
              <Badge className="border-blue-500/25 bg-blue-500/10 text-[10px] text-blue-300">
                {player.position_code ?? player.position ?? translate({ en: "Unknown role", th: "ไม่ทราบตำแหน่ง" })}
              </Badge>
              {player.nationality && (
                <Badge className="border-slate-700 bg-transparent text-[10px] text-slate-300">
                  {player.nationality}
                </Badge>
              )}
              {player.age != null && (
                <Badge className="border-slate-700 bg-transparent text-[10px] text-slate-300">
                  {translate({ en: "Age", th: "อายุ" })} {displayStat(player.age)}
                </Badge>
              )}
            </div>
            {player.all_positions && (
              <p className="mt-2 text-[11px] text-slate-500">
                {translate({ en: "Positions", th: "ตำแหน่งที่เล่น" })}: {player.all_positions}
              </p>
            )}
          </div>

          <div className="rounded-xl border border-emerald-500/20 bg-emerald-500/[0.06] p-3 md:text-right">
            <p className="text-[10px] font-medium uppercase tracking-wider text-emerald-400/80">
              {translate({ en: "Estimated market value", th: "มูลค่าตลาดโดยประมาณ" })}
            </p>
            <p className="mt-1 text-2xl font-bold tracking-tight text-emerald-300">
              {localizeMarketValue(player.market_value_eur, player.market_value_text, language)}
            </p>
            <p className="mt-1 text-[10px] text-slate-500">
              {player.market_value_date
                ? `${translate({ en: "Valuation date", th: "วันที่ประเมิน" })} ${displayDate(player.market_value_date, dateLocale)}`
                : translate({ en: "Valuation date unavailable", th: "ไม่มีวันที่ประเมิน" })}
            </p>
            <p className="mt-1 text-[9px] text-slate-600">
              {translate({
                en: MARKET_VALUE_RATE_NOTE,
                th: "อัตราแสดงผลโดยประมาณ: €1 = ฿38",
              })}
            </p>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 pt-4">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
          {[
            [translate({ en: "Date of birth", th: "วันเกิด" }), displayDate(player.birth_date, dateLocale)],
            [translate({ en: "Height", th: "ส่วนสูง" }), player.height_cm != null ? `${displayStat(player.height_cm)} ${translate({ en: "cm", th: "ซม." })}` : "—"],
            [translate({ en: "Preferred foot", th: "เท้าข้างถนัด" }), localizePreferredFoot(player.preferred_foot, language)],
            [translate({ en: "Contract until", th: "สัญญาถึง" }), displayDate(player.contract_end, dateLocale)],
            [translate({ en: "Source country", th: "ประเทศต้นทาง" }), player.old_country ?? player.source_country ?? "—"],
            [translate({ en: "Quota status", th: "สถานะโควตา" }), localizeQuotaStatus(player.quota_status, language)],
          ].map(([label, value]) => (
            <div key={label} className="rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/40 px-3 py-2.5">
              <p className="text-[9px] uppercase tracking-wide text-slate-500">{label}</p>
              <p className="mt-1 truncate text-xs font-medium text-slate-300" title={value}>{value}</p>
            </div>
          ))}
        </div>

        <details open className="group overflow-hidden rounded-xl border border-[var(--card-border)] bg-[#0c0f1a]/25">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-sm font-semibold text-slate-200 transition-colors hover:bg-white/[0.03]">
            <span>{translate({ en: "Full season statistics", th: "สถิติเต็มฤดูกาล" })}</span>
            <span className="flex items-center gap-2 text-[10px] font-normal text-slate-500">
              {metricCount} {translate({ en: "metrics", th: "รายการ" })} · {player.season ?? translate({ en: "season unavailable", th: "ไม่มีข้อมูลฤดูกาล" })}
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
                      {group.metrics.length} {translate({ en: "metrics", th: "รายการ" })}
                    </span>
                  </div>

                  <div className="grid grid-cols-[minmax(0,1fr)_92px_82px] border-b border-white/[0.05] bg-[#0c0f1a]/45 px-4 py-2 text-[9px] font-medium uppercase tracking-wider text-slate-600 sm:grid-cols-[minmax(0,1fr)_130px_110px]">
                    <span>{translate({ en: "Metric", th: "ตัวชี้วัด" })}</span>
                    <span className="text-right">{translate({ en: "Season / rate", th: "ฤดูกาล / อัตรา" })}</span>
                    <span className="text-right">{translate({ en: "Per 90", th: "ต่อ 90 นาที" })}</span>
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
                          {localizeMetric(row.label, language)}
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
          {translate({
            en: "Season totals and per-90 rates come from the latest available source snapshot. A dash means that metric was not supplied for this player.",
            th: "ยอดรวมฤดูกาลและอัตราต่อ 90 นาทีมาจากข้อมูลล่าสุดที่มี เครื่องหมายขีดหมายถึงไม่มีข้อมูลตัวชี้วัดนั้นสำหรับผู้เล่นรายนี้",
          })}
        </p>

        {error && (
          <div className="rounded-lg border border-amber-500/20 bg-amber-500/[0.06] px-3 py-2 text-[10px] text-amber-300">
            {translate({
              en: "Full profile could not be loaded. Showing the available search data.",
              th: "โหลดโปรไฟล์ฉบับเต็มไม่ได้ จึงแสดงข้อมูลการค้นหาที่มีอยู่",
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const { language, translate } = useLanguage();
  type ResultTab = "overview" | "profile" | "tactical" | "similar" | "report";
  // shared data
  const [teams, setTeams] = useState<Team[]>([]);
  const [teamsLoading, setTeamsLoading] = useState(true);
  const [teamsLoadError, setTeamsLoadError] = useState(false);
  const [teamsRetryToken, setTeamsRetryToken] = useState(0);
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
  const reportRequestRef = useRef<string | null>(null);

  useEffect(() => {
    getTeams()
      .then(setTeams)
      .catch(() => {
        setTeams([]);
        setTeamsLoadError(true);
      })
      .finally(() => setTeamsLoading(false));
  }, [teamsRetryToken]);

  const selectedPlayerId = selectedPlayer?.id ?? null;

  useEffect(() => {
    if (!selectedPlayerId) return;

    let active = true;

    getPlayer(selectedPlayerId)
      .then((player) => {
        if (active) setSelectedPlayerDetail(player);
      })
      .catch(() => {
        if (!active) return;
        setPlayerDetailError(
          translate({ en: "Failed to load player profile.", th: "โหลดโปรไฟล์ผู้เล่นไม่สำเร็จ" }),
        );
      })
      .finally(() => {
        if (active) setPlayerDetailLoading(false);
      });

    return () => {
      active = false;
    };
  }, [language, selectedPlayerId, translate]);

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
      setSetupError(translate({
        en: "Select a player before running the analysis.",
        th: "กรุณาเลือกผู้เล่นก่อนเริ่มวิเคราะห์",
      }));
      return;
    }
    if (!selectedTeam) {
      setSetupError(translate({
        en: "Choose the target Thai League team in the first field above.",
        th: "กรุณาเลือกทีมไทยลีกเป้าหมายในช่องแรก",
      }));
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

    } catch {
      setError(
        translate({ en: "Failed to compute compatibility score.", th: "คำนวณคะแนนความเข้ากันไม่สำเร็จ" }),
      );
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
  };

  useEffect(() => {
    if (activeTab !== "report" || !selectedPlayerId || !selectedTeam) return;

    const requestKey = `${selectedPlayerId}:${selectedTeam}:${language}`;
    if (reportRequestRef.current === requestKey) return;
    reportRequestRef.current = requestKey;

    let active = true;
    setExplanation(null);
    setIsExplaining(true);
    setExplainError(null);
    getCompatibilityReport(selectedPlayerId, selectedTeam, language)
      .then((result) => {
        if (active) setExplanation(result.markdown);
      })
      .catch(() => {
        if (active) {
          setExplainError(
            translate({ en: "Failed to build report.", th: "สร้างรายงานไม่สำเร็จ" }),
          );
        }
      })
      .finally(() => {
        if (active) setIsExplaining(false);
      });

    return () => {
      active = false;
    };
  }, [activeTab, language, selectedPlayerId, selectedTeam, translate]);

  const radarData = compatibility?.dim_alignment.map((d) => ({
    dimension: (() => {
      const localized = localizeDimension(d.dimension, language);
      return localized.length > 18 ? `${localized.substring(0, 16)}…` : localized;
    })(),
    Player: Math.round(d.player_projected),
    Threshold: Math.round(d.team_requirement),
  })) ?? [];

  const similarPlayers: SimilarCompatPlayer[] = similarityReport?.results ?? [];
  const selectedTeamName = teams.find((team) => team.id === selectedTeam)?.name
    ?? translate({ en: "Selected team", th: "ทีมที่เลือก" });
  const playerRole = compatibility?.player_profile?.role
    ?? translate({ en: "attacker", th: "ผู้เล่นเกมรุก" });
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
          <h1 className="text-2xl font-bold text-white tracking-tight">
            {translate({ en: "Team Compatibility Engine", th: "ระบบวิเคราะห์ความเข้ากันกับทีม" })}
          </h1>
          <p className="text-sm text-[var(--muted-foreground)] mt-0.5">
            {translate({
              en: "Analyse how well a player fits a team's tactical identity",
              th: "วิเคราะห์ว่าผู้เล่นเข้ากับรูปแบบแท็กติกของทีมเพียงใด",
            })}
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
                {translate({ en: "Analysis Setup", th: "ตั้งค่าการวิเคราะห์" })}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {teamsLoading && <ServerLoading compact />}
              {teamsLoadError && (
                <div
                  role="alert"
                  className="rounded-lg border border-amber-500/25 bg-amber-500/5 p-3 text-sm"
                >
                  <p className="font-medium text-amber-200">
                    {translate({
                      en: "The data server is not ready yet.",
                      th: "เซิร์ฟเวอร์ข้อมูลยังไม่พร้อมใช้งาน",
                    })}
                  </p>
                  <p className="mt-1 text-xs text-slate-400">
                    {translate({
                      en: "No data was deleted. The free server may still be waking up.",
                      th: "ข้อมูลไม่ได้ถูกลบ เซิร์ฟเวอร์ฟรีอาจยังกำลังเริ่มทำงาน",
                    })}
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      setTeamsLoading(true);
                      setTeamsLoadError(false);
                      setTeamsRetryToken((value) => value + 1);
                    }}
                    className="mt-2 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
                  >
                    {translate({ en: "Try again", th: "ลองโหลดอีกครั้ง" })}
                  </button>
                </div>
              )}

              {/* Target Team */}
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-slate-400 uppercase tracking-wide">
                  {translate({ en: "Select Team", th: "เลือกทีมเป้าหมาย" })}
                </label>
                <Select
                  value={selectedTeam ?? ""}
                  onValueChange={(v) => {
                    setSelectedTeam(v);
                    setSetupError(null);
                  }}
                  disabled={teamsLoading || teamsLoadError}
                >
                  <SelectTrigger
                    aria-label={translate({ en: "Target team", th: "ทีมเป้าหมาย" })}
                    className="h-10 text-sm bg-[#1e293b]/50 border-[var(--card-border)]"
                  >
                    <SelectValue placeholder={translate({ en: "Choose a team…", th: "เลือกทีม…" })} />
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
                <label className="text-xs font-medium text-slate-400 uppercase tracking-wide">
                  {translate({ en: "Search Player", th: "ค้นหาผู้เล่น" })}
                </label>
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-500 pointer-events-none" />
                  <input
                    type="text"
                    value={playerQuery}
                    onChange={(e) => handlePlayerSearch(e.target.value)}
                    onFocus={() => playerResults.length > 0 && setShowDropdown(true)}
                    placeholder={translate({ en: "Search by name…", th: "ค้นหาด้วยชื่อ…" })}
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
                              {p.nationality ?? "—"}{p.age ? ` · ${p.age} ${translate({ en: "years", th: "ปี" })}` : ""}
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
                <span className="text-[10px] text-slate-500 uppercase tracking-wider">
                  {translate({ en: "or browse by team", th: "หรือเลือกผู้เล่นตามทีม" })}
                </span>
                <div className="flex-1 h-px bg-[var(--card-border)]" />
              </div>

              {/* Browse player from a source team */}
              <div className="space-y-2">
                <LeagueTeamPicker
                  league={browseLeague || undefined}
                  team={browseTeam || undefined}
                  onLeagueChange={handleBrowseLeagueChange}
                  onTeamChange={handleBrowseTeamChange}
                  leagueLabel={translate({ en: "Player League", th: "ลีกของผู้เล่น" })}
                  teamLabel={translate({ en: "Player Team", th: "ทีมของผู้เล่น" })}
                  allowAllLeagues={false}
                />

                {browseTeam && (
                  teamPlayersLoading ? (
                    <div className="flex items-center justify-center py-4">
                      <div className="h-4 w-4 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
                    </div>
                  ) : teamPlayers.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-2">
                      {translate({ en: "No players found.", th: "ไม่พบผู้เล่น" })}
                    </p>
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
                              {p.nationality ?? "—"}{p.age ? ` · ${p.age} ${translate({ en: "years", th: "ปี" })}` : ""}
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
                    {translate({ en: "Analysing…", th: "กำลังวิเคราะห์…" })}
                  </>
                ) : (
                  <>
                    <Target className="h-4 w-4" />
                    {translate({ en: "Analyse Compatibility", th: "วิเคราะห์ความเข้ากัน" })}
                  </>
                )}
              </Button>

              <p className={`text-[11px] leading-relaxed ${
                selectedPlayer && selectedTeam ? "text-emerald-400" : "text-slate-500"
              }`}>
                {selectedPlayer && selectedTeam
                  ? translate({
                      en: `Ready to analyse ${selectedPlayer.name} for ${selectedTeamName}.`,
                      th: `พร้อมวิเคราะห์ ${selectedPlayer.name} สำหรับ ${selectedTeamName}`,
                    })
                  : selectedPlayer
                    ? translate({
                        en: "Player selected. Choose the target team above to continue.",
                        th: "เลือกผู้เล่นแล้ว กรุณาเลือกทีมเป้าหมายด้านบนเพื่อดำเนินการต่อ",
                      })
                    : translate({
                        en: "Choose a target team and a player to run compatibility analysis.",
                        th: "เลือกทีมเป้าหมายและผู้เล่นเพื่อเริ่มวิเคราะห์ความเข้ากัน",
                      })}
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
          {loading && (
            <Spinner label={translate({
              en: "Computing compatibility score…",
              th: "กำลังคำนวณคะแนนความเข้ากัน…",
            })} />
          )}

          {!loading && !compatibility && !error && (
            <div className="flex flex-col items-center justify-center h-full min-h-[400px] text-center space-y-4 rounded-xl border border-dashed border-[var(--card-border)] bg-[var(--card)]/30 p-12">
              <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-blue-600/10 border border-blue-500/20">
                <Target className="h-7 w-7 text-blue-400/60" />
              </div>
              <div>
                <p className="text-slate-300 font-medium">
                  {translate({ en: "Select a team and player to begin", th: "เลือกทีมและผู้เล่นเพื่อเริ่มต้น" })}
                </p>
                <p className="text-sm text-slate-500 mt-1">
                  {translate({
                    en: "The engine will compare a role profile with the team's tactical requirements",
                    th: "ระบบจะเปรียบเทียบโปรไฟล์ตามบทบาทกับความต้องการเชิงแท็กติกของทีม",
                  })}
                </p>
              </div>
              <div className="flex items-center gap-2 text-xs text-slate-600">
                <ChevronRight className="h-3.5 w-3.5" />
                {translate({
                  en: "Role-aware percentiles · transparent requirement gaps · data confidence",
                  th: "เปอร์เซ็นไทล์ตามบทบาท · แสดงช่องว่างอย่างโปร่งใส · ระดับความมั่นใจของข้อมูล",
                })}
              </div>
            </div>
          )}

          {compatibility && !loading && (
            <div className="space-y-5">

              <div className="flex gap-1 overflow-x-auto rounded-xl border border-[var(--card-border)] bg-[var(--card)] p-1.5">
                {([
                  ["overview", translate({ en: "Overview", th: "ภาพรวม" })],
                  ["profile", translate({ en: "Player Profile", th: "โปรไฟล์ผู้เล่น" })],
                  ["tactical", translate({ en: "Tactical Alignment", th: "ความเข้ากันเชิงแท็กติก" })],
                  ["similar", translate({ en: "Similar Players", th: "ผู้เล่นที่คล้ายกัน" })],
                  ["report", translate({ en: "Report", th: "รายงาน" })],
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
                        {translate({
                          en: "Tactical scouting index — not a transfer-success probability",
                          th: "ดัชนีช่วยสเกาต์ด้านแท็กติก — ไม่ใช่ความน่าจะเป็นของความสำเร็จในการย้ายทีม",
                        })}
                      </p>
                    </div>
                    <div className="space-y-4">
                      <div>
                        <p className="text-xs font-semibold text-slate-400 uppercase tracking-wide">
                          {translate({ en: "Supporting Context", th: "ข้อมูลประกอบ" })}
                        </p>
                        <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
                          {translate({
                            en: "Tactical Requirement Fit is the headline score. The radar and role requirements explain how it was calculated.",
                            th: "คะแนนหลักคือความเข้ากันกับความต้องการเชิงแท็กติก โดยกราฟเรดาร์และรายการความต้องการตามบทบาทช่วยอธิบายที่มาของคะแนน",
                          })}
                        </p>
                      </div>
                      <ComponentBar
                        label={translate({ en: "Role Quality", th: "คุณภาพตามบทบาท" })}
                        value={compatibility.components.quality_score}
                        weight={translate({ en: "context only", th: "ข้อมูลประกอบ" })}
                        color="#8b5cf6"
                      />
                      <ComponentBar
                        label={translate({ en: "Sample Reliability", th: "ความน่าเชื่อถือของตัวอย่าง" })}
                        value={compatibility.components.readiness_score}
                        weight={translate({ en: "not scored", th: "ไม่คิดคะแนน" })}
                        color="#06b6d4"
                      />
                      <div className="flex items-center justify-between border-t border-[var(--card-border)] pt-3 text-xs">
                        <span className="text-slate-500">
                          {translate({ en: "Data Confidence (not scored)", th: "ความมั่นใจของข้อมูล (ไม่คิดคะแนน)" })}
                        </span>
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
                      {translate({ en: "Role Fit Profile", th: "โปรไฟล์ความเหมาะสมตามบทบาท" })}
                    </CardTitle>
                    <p className="text-xs text-[var(--muted-foreground)]">
                      {translate({
                        en: `Blue is ${selectedPlayer?.name}'s percentile; orange is the ${selectedTeamName} threshold for ${playerRole}`,
                        th: `สีน้ำเงินคือเปอร์เซ็นไทล์ของ ${selectedPlayer?.name} ส่วนสีส้มคือเกณฑ์ของ ${selectedTeamName} สำหรับบทบาท ${playerRole}`,
                      })}
                    </p>
                    <div className="flex flex-wrap gap-2 pt-2">
                      <Badge className="bg-emerald-500/10 border-emerald-500/20 text-emerald-400 text-[11px]">
                        {translate({
                          en: `${metThresholdCount}/8 thresholds met`,
                          th: `ผ่านเกณฑ์ ${metThresholdCount}/8 ด้าน`,
                        })}
                      </Badge>
                      {majorGapCount > 0 && (
                        <Badge className="bg-amber-500/10 border-amber-500/20 text-amber-400 text-[11px]">
                          {translate({
                            en: `${majorGapCount} major ${majorGapCount === 1 ? "gap" : "gaps"}`,
                            th: `ช่องว่างสำคัญ ${majorGapCount} ด้าน`,
                          })}
                        </Badge>
                      )}
                    </div>
                  </CardHeader>
                  <CardContent className="pt-2">
                    <div
                      className="min-w-0 w-full"
                      role="img"
                      aria-label={translate({
                        en: `${selectedPlayer?.name} percentile profile compared with the ${selectedTeamName} ${playerRole} role threshold`,
                        th: `เปรียบเทียบโปรไฟล์เปอร์เซ็นไทล์ของ ${selectedPlayer?.name} กับเกณฑ์บทบาท ${playerRole} ของ ${selectedTeamName}`,
                      })}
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
                          <Radar
                            name={translate({ en: "Player percentile", th: "เปอร์เซ็นไทล์ผู้เล่น" })}
                            dataKey="Player"
                            stroke="#3b82f6"
                            fill="#3b82f6"
                            fillOpacity={0.22}
                            strokeWidth={2}
                          />
                          <Radar
                            name={translate({ en: "Role threshold", th: "เกณฑ์ตามบทบาท" })}
                            dataKey="Threshold"
                            stroke="#f97316"
                            fill="#f97316"
                            fillOpacity={0.10}
                            strokeWidth={2}
                          />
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
                      {translate({
                        en: "The lines do not need to overlap. Blue above orange meets the role threshold; high-priority axes affect the score more.",
                        th: "เส้นไม่จำเป็นต้องทับกัน หากสีน้ำเงินสูงกว่าสีส้มแปลว่าผ่านเกณฑ์ตามบทบาท และแกนที่มีความสำคัญสูงจะส่งผลต่อคะแนนมากกว่า",
                      })}
                    </p>
                  </CardContent>
                </Card>

                <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                      <TrendingUp className="h-4 w-4 text-blue-400" />
                      {translate({ en: "Role Requirements", th: "ความต้องการตามบทบาท" })}
                    </CardTitle>
                    <p className="text-xs text-[var(--muted-foreground)]">
                      {translate({
                        en: "Sorted by importance. Lower-priority gaps affect the score less.",
                        th: "เรียงตามความสำคัญ ช่องว่างในด้านที่มีลำดับต่ำจะกระทบคะแนนน้อยกว่า",
                      })}
                    </p>
                  </CardHeader>
                  <CardContent className="p-0">
                    <ul
                      className="divide-y divide-[var(--card-border)]"
                      aria-label={translate({ en: "Role requirement comparison", th: "การเปรียบเทียบความต้องการตามบทบาท" })}
                    >
                      {orderedDimensions.map((dim) => {
                        const gapColor =
                          dim.match === "strong" ? "text-emerald-400"
                            : dim.match === "moderate" ? "text-amber-400"
                              : "text-red-400";
                        return (
                          <li key={dim.dimension} className="px-4 py-3 hover:bg-[#1e293b]/30 transition-colors">
                            <div className="flex min-w-0 items-start justify-between gap-3">
                              <div className="min-w-0">
                                <p className="text-xs font-medium text-slate-300">
                                  {localizeDimension(dim.dimension, language)}
                                </p>
                                <p className="text-[11px] text-slate-600">
                                  {translate({ en: "Priority", th: "ความสำคัญ" })} {(dim.importance ?? 0).toFixed(0)}%
                                </p>
                              </div>
                              <div className="flex shrink-0 items-center gap-2">
                                <span className={`font-mono text-[10px] ${gapColor}`}>
                                  {dim.gap >= 0 ? "+" : ""}{dim.gap.toFixed(1)}
                                </span>
                                <MatchBadge match={dim.match as "strong" | "moderate" | "weak"} />
                              </div>
                            </div>

                            <div className="mt-3 grid min-w-0 grid-cols-2 gap-4">
                              <div className="min-w-0">
                                <div className="mb-1.5 flex items-center justify-between gap-2">
                                  <span className="text-[10px] font-medium uppercase tracking-wide text-slate-500">
                                    {translate({ en: "Player", th: "ผู้เล่น" })}
                                  </span>
                                  <span className="shrink-0 font-mono text-xs text-slate-300">{dim.player_projected.toFixed(0)}</span>
                                </div>
                                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#0c0f1a]">
                                  <div className="h-full rounded-full bg-blue-500" style={{ width: `${dim.player_projected}%` }} />
                                </div>
                              </div>
                              <div className="min-w-0">
                                <div className="mb-1.5 flex items-center justify-between gap-2">
                                  <span className="text-[10px] font-medium uppercase tracking-wide text-slate-500">
                                    {translate({ en: "Target", th: "เป้าหมาย" })}
                                  </span>
                                  <span className="shrink-0 font-mono text-xs text-slate-300">{dim.team_requirement.toFixed(0)}</span>
                                </div>
                                <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#0c0f1a]">
                                  <div className="h-full rounded-full bg-orange-500" style={{ width: `${dim.team_requirement}%` }} />
                                </div>
                              </div>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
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
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {translate({ en: "Best matched qualities", th: "คุณสมบัติที่เข้ากันที่สุด" })}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {compatibility.strengths.length === 0 ? (
                        <span className="text-xs text-slate-500">
                          {translate({ en: "No clear strength", th: "ยังไม่พบจุดเด่นที่ชัดเจน" })}
                        </span>
                      ) : compatibility.strengths.map((strength) => (
                        <Badge key={strength} className="bg-emerald-500/10 border-emerald-500/20 text-emerald-400 text-[11px]">
                          {localizeDimension(strength, language)}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <div className="md:border-l md:border-[var(--card-border)] md:pl-6">
                    <p className="text-xs font-semibold text-amber-400 flex items-center gap-2 mb-2">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      {translate({ en: "Areas to review", th: "ด้านที่ควรพิจารณา" })}
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {compatibility.weaknesses.length === 0 ? (
                        <span className="text-xs text-slate-500">
                          {translate({ en: "No major gap", th: "ไม่พบช่องว่างสำคัญ" })}
                        </span>
                      ) : compatibility.weaknesses.map((weakness) => (
                        <Badge key={weakness} className="bg-amber-500/10 border-amber-500/20 text-amber-400 text-[11px]">
                          {localizeDimension(weakness, language)}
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
                          {translate({ en: "Current Squad Context", th: "บริบทขุมกำลังปัจจุบัน" })}
                        </CardTitle>
                        <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                          {translate({
                            en: `Observed competition for the ${compatibility.squad_context.candidate_role} role. This does not change the compatibility score.`,
                            th: `ภาพการแข่งขันภายในทีมสำหรับบทบาท ${compatibility.squad_context.candidate_role} ข้อมูลนี้ไม่เปลี่ยนคะแนนความเข้ากัน`,
                          })}
                        </p>
                      </div>
                      <Badge className={`text-[10px] ${
                        compatibility.squad_context.depth_status === "thin"
                          ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-400"
                          : compatibility.squad_context.depth_status === "balanced"
                            ? "bg-amber-500/10 border-amber-500/20 text-amber-400"
                            : "bg-red-500/10 border-red-500/20 text-red-400"
                      }`}>
                        {translate({
                          en: compatibility.squad_context.depth_label,
                          th:
                            compatibility.squad_context.depth_status === "thin"
                              ? "ขุมกำลังในบทบาทนี้ค่อนข้างบาง"
                              : compatibility.squad_context.depth_status === "balanced"
                                ? "ขุมกำลังในบทบาทนี้สมดุล"
                                : "การแข่งขันในบทบาทนี้สูง",
                        })}
                      </Badge>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">
                          {translate({ en: "Observed role players", th: "ผู้เล่นในบทบาทที่พบ" })}
                        </p>
                        <p className="mt-1 font-mono text-xl font-semibold text-slate-200">{compatibility.squad_context.comparable_role_players}</p>
                      </div>
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">
                          {translate({ en: "Established (450+ min)", th: "มีข้อมูลเพียงพอ (450+ นาที)" })}
                        </p>
                        <p className="mt-1 font-mono text-xl font-semibold text-slate-200">{compatibility.squad_context.reliable_comparable_role_players}</p>
                      </div>
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">
                          {translate({ en: "Candidate vs median", th: "ผู้เล่นเทียบค่ามัธยฐาน" })}
                        </p>
                        <p className={`mt-1 font-mono text-xl font-semibold ${(compatibility.squad_context.candidate_vs_median ?? 0) >= 0 ? "text-emerald-400" : "text-amber-400"}`}>
                          {compatibility.squad_context.candidate_vs_median === null
                            ? "n/a"
                            : `${compatibility.squad_context.candidate_vs_median >= 0 ? "+" : ""}${compatibility.squad_context.candidate_vs_median.toFixed(1)}`}
                        </p>
                      </div>
                      <div className="rounded-lg border border-[var(--card-border)] bg-[#1e293b]/30 p-3">
                        <p className="text-[11px] text-slate-500">
                          {translate({ en: "Opportunity context", th: "บริบทของโอกาส" })}
                        </p>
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
                      {translate({
                        en: compatibility.squad_context.coverage_note,
                        th: "ข้อมูลนี้อ้างอิงจากผู้เล่นเกมรุกที่พบในชุดข้อมูล และไม่ใช่รายชื่อผู้เล่นที่ลงทะเบียนอย่างเป็นทางการหรือครบถ้วน",
                      })}
                    </p>
                  </CardContent>
                </Card>
              )}

              {activeTab === "report" && (
                <ExplanationPanel
                  markdown={explanation}
                  isLoading={isExplaining}
                  error={explainError}
                  title={translate({ en: "Compatibility Report", th: "รายงานความเข้ากัน" })}
                  description={translate({
                    en: "A summary of the score, matched qualities, gaps, and Compatibility Index limitations",
                    th: "สรุปคะแนน จุดที่เข้ากัน ช่องว่าง และข้อจำกัดจาก Compatibility Index",
                  })}
                />
              )}

              {activeTab === "similar" && (
              <Card className="bg-[var(--card)] border border-[var(--card-border)] rounded-xl">
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm font-semibold text-slate-300 flex items-center gap-2">
                    <Users className="h-4 w-4 text-blue-400" />
                    {translate({ en: "Similar Players · Learned V3", th: "ผู้เล่นที่คล้ายกัน · Learned V3" })}
                  </CardTitle>
                  <p className="text-xs text-[var(--muted-foreground)]">
                    {translate({
                      en: `ML ranking from 23 role-normalized features for players most similar to ${selectedPlayer?.name}`,
                      th: `จัดอันดับผู้เล่นที่คล้าย ${selectedPlayer?.name} ด้วย ML จาก 23 ฟีเจอร์ที่ปรับตามบทบาท`,
                    })}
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
                    {translate({
                      en: "Estimated values are dated snapshots, not asking prices. The value screen is an explainable decision-support index—not a financial ROI or transfer-success prediction.",
                      th: "มูลค่าประเมินเป็นข้อมูล ณ วันที่บันทึก ไม่ใช่ราคาที่สโมสรตั้งขาย การประเมินความคุ้มค่าเป็นดัชนีช่วยตัดสินใจที่อธิบายได้ ไม่ใช่การคาดการณ์ผลตอบแทนทางการเงินหรือความสำเร็จของการย้ายทีม",
                    })}
                  </p>
                </CardHeader>
                <CardContent>
                  {loadingSimilar ? (
                    <div className="flex items-center gap-3 py-6 justify-center">
                      <div className="h-5 w-5 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
                      <span className="text-sm text-slate-500">
                        {translate({ en: "Finding similar players…", th: "กำลังค้นหาผู้เล่นที่คล้ายกัน…" })}
                      </span>
                    </div>
                  ) : similarPlayers.length === 0 ? (
                    <p className="text-sm text-slate-500 py-4 text-center">
                      {similarityReport?.budget_filter?.active
                        ? translate({
                            en: "No players with an estimated value were found within this budget. Try increasing the budget or clearing the filter.",
                            th: "ไม่พบผู้เล่นที่มีข้อมูลราคาประเมินและอยู่ภายในงบนี้ ลองเพิ่มงบหรือล้างตัวกรอง",
                          })
                        : translate({ en: "No similar players found.", th: "ไม่พบผู้เล่นที่คล้ายกัน" })}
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
