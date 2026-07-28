"use client";

import { Suspense, useState, useEffect, useRef } from "react";
import { useParams, usePathname, useSearchParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, FileText, Download } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { SimilarityBudgetFilter } from "@/components/dashboard/SimilarityBudgetFilter";
import { PlayerSeasonStatistics } from "@/components/players/PlayerSeasonStatistics";
import { ShortlistButton } from "@/components/shortlist/ShortlistButton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { getPlayer, getSimilarityReport, getTeams, getScoutingReport } from "@/lib/api";
import { formatMarketValueDual, MARKET_VALUE_RATE_NOTE } from "@/lib/currency";
import { normalizePosition } from "@/lib/positions";
import type {
  Player,
  SimilarCompatPlayer,
  SimilarityBudgetQuery,
  SimilarityReport,
} from "@/lib/types";

type Tab = "overview" | "similar" | "report";

function isTab(value: string | null): value is Tab {
  return value === "overview" || value === "similar" || value === "report";
}

interface ScoutingReportResponse {
  player_id: string;
  team_id: string | null;
  sections: { title: string; content: string }[];
  markdown: string;
  is_mock: boolean;
}

export default function PlayerDetailPage() {
  return (
    <Suspense fallback={<PlayerDetailLoading />}>
      <PlayerDetailContent />
    </Suspense>
  );
}

function PlayerDetailLoading() {
  return (
    <div className="flex items-center justify-center h-full">
      <div className="h-6 w-6 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
    </div>
  );
}

function PlayerDetailContent() {
  const params = useParams();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const id = params.id as string;
  const requestedTab = searchParams.get("tab");
  const activeTab: Tab = isTab(requestedTab) ? requestedTab : "overview";

  const [player, setPlayer] = useState<Player | null>(null);
  const [similarityReport, setSimilarityReport] = useState<SimilarityReport | null>(null);
  const [similarityBudget, setSimilarityBudget] = useState<SimilarityBudgetQuery | null>(null);
  const [teams, setTeams] = useState<{ id: string; name: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [similarLoading, setSimilarLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const similarRequestRef = useRef<string | null>(null);
  const reportRequestRef = useRef<string | null>(null);

  // Shared target-team context for value screening and the scouting report.
  const [targetTeamId, setTargetTeamId] = useState<string>("");
  const [report, setReport] = useState<ScoutingReportResponse | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);

  useEffect(() => {
    getPlayer(id)
      .then((p) => setPlayer(p))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
    getTeams().then((rows) => setTeams(rows.map((team) => ({ id: team.id, name: team.name }))));
  }, [id]);

  useEffect(() => {
    const requestKey = `${id}:${targetTeamId}:${similarityBudget?.currency ?? "none"}:${similarityBudget?.amount ?? "none"}`;
    if (activeTab !== "similar" || similarRequestRef.current === requestKey) return;

    similarRequestRef.current = requestKey;
    setSimilarLoading(true);
    getSimilarityReport(id, 10, targetTeamId || undefined, similarityBudget)
      .then(setSimilarityReport)
      .catch(() => setSimilarityReport(null))
      .finally(() => setSimilarLoading(false));
  }, [activeTab, id, targetTeamId, similarityBudget]);

  useEffect(() => {
    if (activeTab !== "report") return;

    const requestKey = `${id}:${targetTeamId}`;
    if (reportRequestRef.current === requestKey) return;

    reportRequestRef.current = requestKey;
    setReportLoading(true);
    setReportError(null);
    getScoutingReport(id, targetTeamId || undefined)
      .then(setReport)
      .catch((err: unknown) => {
        setReportError(err instanceof Error ? err.message : "Failed to generate report.");
      })
      .finally(() => setReportLoading(false));
  }, [activeTab, id, targetTeamId]);

  const handleTabChange = (tab: Tab) => {
    if (tab === activeTab) return;

    const nextParams = new URLSearchParams(searchParams.toString());
    if (tab === "overview") {
      nextParams.delete("tab");
    } else {
      nextParams.set("tab", tab);
    }

    const query = nextParams.toString();
    window.history.pushState(null, "", query ? `${pathname}?${query}` : pathname);
  };

  const handleReportTeamChange = (teamId: string) => {
    setTargetTeamId(teamId === "__none__" ? "" : teamId);
    setReport(null);
  };

  const handleSimilarityBudget = (budget: SimilarityBudgetQuery | null) => {
    setSimilarityBudget(budget);
  };

  const similar: SimilarCompatPlayer[] = similarityReport?.results ?? [];

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="h-6 w-6 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (error || !player) {
    return (
      <div className="p-6">
        <Link href="/players" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Players
        </Link>
        <div className="mt-6 text-red-400">{error || "Player not found"}</div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center gap-3">
        <Link href="/players" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </Link>
      </div>

      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:gap-6">
        <div className="flex-1">
          <div className="flex items-center gap-3 mb-1">
            <h1 className="text-2xl font-bold text-white">{player.name}</h1>
            {player.position && (
              <Badge className="border border-[#1e293b] text-slate-300">{normalizePosition(player.position)}</Badge>
            )}
          </div>
          <div className="flex flex-wrap gap-4 text-sm text-muted-foreground">
            {player.age && <span>Age: {player.age}</span>}
            {player.preferred_foot && <span>Foot: {player.preferred_foot}</span>}
            {player.nationality && <span>Nationality: {player.nationality}</span>}
            {player.quota_status && <span>Quota: {player.quota_status}</span>}
            {player.height_cm && <span>Height: {player.height_cm} cm</span>}
            {(player.market_value_eur || player.market_value_text) && (
              <span>Value: {formatMarketValueDual(player.market_value_eur, player.market_value_text)}</span>
            )}
            {player.new_team && <span>Club: {player.new_team}</span>}
            {player.new_league && <span>League: {player.new_league}</span>}
            {player.old_club && player.old_club !== player.new_team && (
              <span>Previous Club: {player.old_club}</span>
            )}
          </div>
        </div>
        <ShortlistButton player={player} className="no-print w-full sm:w-auto" />
      </div>

      {/* Quick stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard
          label="Goals"
          value={player.before_goals}
          sub={player.before_goals_per90 ? `${Number(player.before_goals_per90).toFixed(2)}/90` : undefined}
        />
        <StatCard
          label="Assists"
          value={player.before_assists}
          sub={player.before_assists_per90 ? `${Number(player.before_assists_per90).toFixed(2)}/90` : undefined}
        />
        <StatCard
          label="Matches"
          value={player.before_matches}
          sub={player.before_minutes ? `${player.before_minutes} min` : undefined}
        />
        <StatCard label="Starts" value={player.before_started} sub="Previous season" />
      </div>

      {/* Tabs */}
      <div className="flex gap-1 border-b border-[var(--card-border)]">
        {(["overview", "similar", "report"] as const).map((t) => (
          <button
            key={t}
            onClick={() => handleTabChange(t)}
            className={`px-4 py-2 text-sm font-medium transition-colors flex items-center gap-1.5 ${
              activeTab === t
                ? "text-blue-400 border-b-2 border-blue-400"
                : "text-muted-foreground hover:text-slate-300"
            }`}
          >
            {t === "report" && <FileText className="h-3.5 w-3.5" />}
            {t === "overview" ? "Overview" : t === "similar" ? "Similar Players" : "รายงานสเกาต์ AI"}
          </button>
        ))}
      </div>

      {/* Tab content */}
      {activeTab === "overview" && (
        <PlayerSeasonStatistics player={player} />
      )}

      {activeTab === "similar" && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-base font-medium text-slate-300">
              Top Similar Players · Learned V3
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              ML ranking learned from 23 role-normalized features across adjacent seasons. The score is a similarity index, not a transfer-success probability.
            </p>
            <div className="mt-3 flex flex-col gap-2 rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/35 p-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-xs font-medium text-slate-300">Target team for value screening</p>
                <p className="text-[10px] text-slate-500">
                  Select a team to combine tactical alignment, role quality, relative price and age runway.
                </p>
              </div>
              <Select value={targetTeamId || "__none__"} onValueChange={handleReportTeamChange}>
                <SelectTrigger className="h-9 w-full text-sm sm:w-60">
                  <SelectValue placeholder="Price context only" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">Price context only</SelectItem>
                  {teams.map((team) => (
                    <SelectItem key={team.id} value={team.id}>
                      {team.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <SimilarityBudgetFilter
              active={similarityReport?.budget_filter}
              loading={similarLoading}
              onApply={(budget) => handleSimilarityBudget(budget)}
              onClear={() => handleSimilarityBudget(null)}
            />
            <p className="pt-1 text-[10px] leading-relaxed text-slate-500">
              Estimated values are dated snapshots, not asking prices. Value screening is a transparent
              decision-support index—not financial ROI or a prediction of transfer success. {MARKET_VALUE_RATE_NOTE}.
            </p>
          </CardHeader>
          <CardContent>
            {similarLoading ? (
              <div className="flex items-center justify-center py-10">
                <div className="h-5 w-5 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
              </div>
            ) : similar.length === 0 ? (
              <p className="text-center text-muted-foreground py-10">
                {similarityReport?.budget_filter?.active
                  ? "ไม่พบผู้เล่นที่มีข้อมูลราคาประเมินและอยู่ภายในงบนี้ ลองเพิ่มงบหรือล้างตัวกรอง"
                  : "No similar players found."}
              </p>
            ) : (
              <div className="space-y-2">
                {similar.map((s) => (
                  <div
                    key={s.id}
                    className="flex flex-wrap items-center gap-3 p-3 rounded-lg bg-[#1e293b]/30 hover:bg-[#1e293b]/50 transition-colors"
                  >
                    {/* Rank */}
                    <span className="text-lg font-bold text-slate-500 w-8 text-center">
                      {s.rank}
                    </span>

                    {/* Player info */}
                    <Link
                      href={`/players/${s.id}`}
                      className="flex-1 min-w-0 hover:text-blue-400 transition-colors"
                    >
                      <div className="font-medium text-slate-200 truncate">{s.name}</div>
                      <div className="text-xs text-muted-foreground">
                        {normalizePosition(s.position) || "?"} · {s.nationality || "?"}
                        {s.age ? ` · ${s.age} yrs` : ""}
                      </div>
                    </Link>

                    <div className="w-24 text-right">
                      <p className="text-sm font-semibold text-slate-200">
                        {formatMarketValueDual(s.market_value_eur, s.market_value_text)}
                      </p>
                      <p className="text-[10px] text-muted-foreground">
                        {s.value_assessment?.price_band_label ?? "Est. value"}
                      </p>
                    </div>

                    {/* Similarity bar */}
                    <div className="w-36">
                      <div className="flex items-center justify-between text-xs mb-1">
                        <span className="text-muted-foreground">
                          {s.scoring_method === "v2.1-fallback" ? "V2.1 fallback" : "ML Similarity"}
                        </span>
                        <span className={`font-semibold ${
                          s.similarity_score >= 90 ? "text-emerald-400" :
                          s.similarity_score >= 70 ? "text-blue-400" :
                          "text-amber-400"
                        }`}>
                          {s.similarity_score.toFixed(1)}/100
                        </span>
                      </div>
                      <Progress
                        value={s.similarity_score}
                        className="h-1.5"
                      />
                      {s.scoring_method === "learned-v3" && s.v2_1_similarity_score != null && (
                        <p className="mt-1 text-[10px] text-slate-500">
                          8-axis agreement {s.v2_1_similarity_score.toFixed(1)}/100
                        </p>
                      )}
                      {s.different_in.length > 0 && (
                        <p className="mt-0.5 text-[10px] leading-4 text-amber-300">
                          Visual gaps: {s.different_in.join(", ")}
                        </p>
                      )}
                    </div>

                    {/* Tactical alignment is only present when a team context is supplied. */}
                    {s.team_fit_score != null && (
                      <div className="w-20 text-center">
                        <span className={`text-sm font-semibold ${
                           s.team_fit_score >= 60 ? "text-emerald-400" :
                           s.team_fit_score >= 40 ? "text-amber-400" :
                          "text-red-400"
                        }`}>
                           {s.team_fit_score.toFixed(0)}
                        </span>
                        <p className="text-[10px] text-muted-foreground">Tactical</p>
                      </div>
                    )}

                    {s.value_assessment?.status === "available" && s.value_assessment.screening_score != null && (
                      <div className="w-40 rounded-lg border border-blue-500/20 bg-blue-500/[0.05] px-2.5 py-1.5 text-center">
                        <span className="text-sm font-semibold text-blue-300">
                          {s.value_assessment.screening_score.toFixed(0)}
                        </span>
                        <p className="text-[10px] leading-tight text-muted-foreground">
                          {s.value_assessment.verdict_label}
                        </p>
                      </div>
                    )}
                    {targetTeamId && s.value_assessment && s.value_assessment.status !== "available" && (
                      <div className="w-40 text-center text-[10px] text-amber-300">
                        {s.value_assessment.verdict_label}
                      </div>
                    )}

                    <ShortlistButton
                      player={s}
                      iconOnly
                      className="border-[var(--card-border)]"
                    />
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {activeTab === "report" && (
        <div className="space-y-4">
          {/* Team selector + generate */}
          <Card>
            <CardContent className="p-4">
              <div className="flex flex-col sm:flex-row sm:items-end gap-3 justify-between">
                <div className="space-y-2 flex-1 max-w-xs">
                  <label className="text-sm font-medium text-slate-300">
                    ทีมเป้าหมาย (ไม่บังคับ)
                  </label>
                  <Select value={targetTeamId || "__none__"} onValueChange={handleReportTeamChange}>
                    <SelectTrigger className="h-9 text-sm">
                      <SelectValue placeholder="รายงานภาพรวมโดยไม่ระบุทีม" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__none__">รายงานภาพรวมโดยไม่ระบุทีม</SelectItem>
                      {teams.map((t) => (
                        <SelectItem key={t.id} value={t.id}>
                          {t.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <p className="text-[11px] text-muted-foreground">
                   เมื่อเลือกทีม รายงานจะอ้างอิง Compatibility Index และไม่ทำนายผลสำเร็จหลังย้ายทีม
                </p>
              </div>
            </CardContent>
          </Card>

          {reportError && (
            <div className="rounded-lg bg-red-500/10 border border-red-500/20 p-3 text-sm text-red-400">
              {reportError}
            </div>
          )}

          {reportLoading && (
            <div className="flex items-center justify-center py-16">
              <div className="h-6 w-6 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
              <span className="ml-3 text-sm text-slate-400">
                กำลังสร้างรายงานสเกาต์ 9 หัวข้อ…
              </span>
            </div>
          )}

          {report && !reportLoading && (
            <>
              <div className="flex items-center justify-between">
                {report.is_mock ? (
                  <Badge className="bg-amber-600/20 text-amber-300 border-amber-500/30 text-xs">
                    รายงานจากหลักฐานในระบบ
                  </Badge>
                ) : (
                  <Badge className="bg-emerald-600/20 text-emerald-300 border-emerald-500/30 text-xs">
                    สร้างด้วย Gemini
                  </Badge>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => window.print()}
                  className="gap-1.5 text-xs"
                >
                  <Download className="h-3.5 w-3.5" /> ส่งออก PDF
                </Button>
              </div>

              {/* Section cards */}
              <div className="space-y-3">
                {report.sections.map(
                  (sec: { title: string; content: string }, i: number) => (
                    <Card key={i}>
                      <CardHeader className="pb-1.5">
                        <div className="flex items-center gap-2">
                          <span className="flex h-5 w-5 items-center justify-center rounded bg-blue-600/20 text-blue-300 text-[10px] font-bold">
                            {i + 1}
                          </span>
                          <CardTitle className="text-sm font-semibold text-slate-200">
                            {sec.title}
                          </CardTitle>
                        </div>
                      </CardHeader>
                      <CardContent>
                        <div className="text-sm text-slate-300 leading-relaxed">
                          {renderMarkdownInline(sec.content)}
                        </div>
                      </CardContent>
                    </Card>
                  ),
                )}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** Minimal inline-markdown renderer: bold + bullet lines + paragraphs. */
function renderMarkdownInline(text: string) {
  const lines = text.split("\n");
  return (
    <div className="space-y-1.5">
      {lines.map((line, i) => {
        const t = line.trim();
        if (!t) return null;
        if (t.startsWith("- ")) {
          return (
            <div key={i} className="flex gap-2">
              <span className="text-slate-500">•</span>
              <span>{renderBold(t.slice(2))}</span>
            </div>
          );
        }
        return <p key={i}>{renderBold(t)}</p>;
      })}
    </div>
  );
}

function renderBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, j) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={j} className="text-slate-100 font-semibold">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={j}>{part}</span>;
  });
}

function StatCard({ label, value, sub }: { label: string; value: unknown; sub?: string }) {
  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs text-muted-foreground mb-1">{label}</p>
        <p className="text-xl font-bold text-white">
          {value != null ? String(value) : "—"}
        </p>
        {sub && <p className="text-xs text-muted-foreground mt-0.5">{sub}</p>}
      </CardContent>
    </Card>
  );
}
