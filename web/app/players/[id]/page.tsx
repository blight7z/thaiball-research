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
import { useLanguage, type Language } from "@/components/i18n";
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
import {
  localizeDimensionLabel,
  localizePreferredFoot,
  localizeQuotaStatus,
} from "@/lib/player-labels";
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
  const { language, translate } = useLanguage();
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
      .catch(() => setError(translate({ th: "โหลดข้อมูลผู้เล่นไม่สำเร็จ", en: "Failed to load player data." })))
      .finally(() => setLoading(false));
    getTeams().then((rows) => setTeams(rows.map((team) => ({ id: team.id, name: team.name }))));
  }, [id, translate]);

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

    const requestKey = `${id}:${targetTeamId}:${language}`;
    if (reportRequestRef.current === requestKey) return;

    reportRequestRef.current = requestKey;
    setReportLoading(true);
    setReportError(null);
    getScoutingReport(id, targetTeamId || undefined, language)
      .then(setReport)
      .catch(() => {
        setReportError(
          translate({ th: "สร้างรายงานไม่สำเร็จ", en: "Failed to generate report." }),
        );
      })
      .finally(() => setReportLoading(false));
  }, [activeTab, id, language, targetTeamId, translate]);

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
          <ArrowLeft className="h-3.5 w-3.5" />
          {translate({ th: "กลับไปหน้าผู้เล่น", en: "Back to Players" })}
        </Link>
        <div className="mt-6 text-red-400">
          {error || translate({ th: "ไม่พบผู้เล่น", en: "Player not found" })}
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center gap-3">
        <Link href="/players" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" />
          {translate({ th: "กลับ", en: "Back" })}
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
            {player.age && <span>{translate({ th: "อายุ", en: "Age" })}: {player.age}</span>}
            {player.preferred_foot && (
              <span>
                {translate({ th: "เท้าถนัด", en: "Foot" })}:{" "}
                {localizePreferredFoot(player.preferred_foot, language)}
              </span>
            )}
            {player.nationality && <span>{translate({ th: "สัญชาติ", en: "Nationality" })}: {player.nationality}</span>}
            {player.quota_status && <span>{translate({ th: "โควตา", en: "Quota" })}: {localizeQuotaStatus(player.quota_status, language)}</span>}
            {player.height_cm && <span>{translate({ th: "ส่วนสูง", en: "Height" })}: {player.height_cm} {translate({ th: "ซม.", en: "cm" })}</span>}
            {(player.market_value_eur || player.market_value_text) && (
              <span>{translate({ th: "มูลค่า", en: "Value" })}: {formatMarketValueDual(player.market_value_eur, player.market_value_text, language)}</span>
            )}
            {player.new_team && <span>{translate({ th: "สโมสร", en: "Club" })}: {player.new_team}</span>}
            {player.new_league && <span>{translate({ th: "ลีก", en: "League" })}: {player.new_league}</span>}
            {player.old_club && player.old_club !== player.new_team && (
              <span>{translate({ th: "สโมสรก่อนหน้า", en: "Previous Club" })}: {player.old_club}</span>
            )}
          </div>
        </div>
        <ShortlistButton player={player} className="no-print w-full sm:w-auto" />
      </div>

      {/* Quick stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard
          label={translate({ th: "ประตู", en: "Goals" })}
          value={player.before_goals}
          sub={player.before_goals_per90 ? `${Number(player.before_goals_per90).toFixed(2)}/90` : undefined}
        />
        <StatCard
          label={translate({ th: "แอสซิสต์", en: "Assists" })}
          value={player.before_assists}
          sub={player.before_assists_per90 ? `${Number(player.before_assists_per90).toFixed(2)}/90` : undefined}
        />
        <StatCard
          label={translate({ th: "นัด", en: "Matches" })}
          value={player.before_matches}
          sub={player.before_minutes ? `${player.before_minutes} ${translate({ th: "นาที", en: "min" })}` : undefined}
        />
        <StatCard
          label={translate({ th: "ตัวจริง", en: "Starts" })}
          value={player.before_started}
          sub={translate({ th: "ฤดูกาลก่อนหน้า", en: "Previous season" })}
        />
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
            {t === "overview"
              ? translate({ th: "ภาพรวม", en: "Overview" })
              : t === "similar"
                ? translate({ th: "ผู้เล่นที่คล้ายกัน", en: "Similar Players" })
                : translate({ th: "รายงานสเกาต์ AI", en: "AI Scouting Report" })}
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
              {translate({
                th: "ผู้เล่นที่คล้ายกันมากที่สุด · Learned V3",
                en: "Top Similar Players · Learned V3",
              })}
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              {translate({
                th: "การจัดอันดับด้วย ML จากคุณลักษณะ 23 รายการที่ปรับตามบทบาทและเรียนรู้จากฤดูกาลต่อเนื่อง คะแนนนี้เป็นดัชนีความคล้าย ไม่ใช่โอกาสสำเร็จในการย้ายทีม",
                en: "ML ranking learned from 23 role-normalized features across adjacent seasons. The score is a similarity index, not a transfer-success probability.",
              })}
            </p>
            <div className="mt-3 flex flex-col gap-2 rounded-lg border border-[var(--card-border)] bg-[#0c0f1a]/35 p-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-xs font-medium text-slate-300">
                  {translate({ th: "ทีมเป้าหมายสำหรับประเมินความคุ้มค่า", en: "Target team for value screening" })}
                </p>
                <p className="text-[10px] text-slate-500">
                  {translate({
                    th: "เลือกทีมเพื่อพิจารณาความเข้ากับแท็กติก คุณภาพตามบทบาท ระดับราคา และโอกาสพัฒนาตามอายุร่วมกัน",
                    en: "Select a team to combine tactical alignment, role quality, relative price and age runway.",
                  })}
                </p>
              </div>
              <Select value={targetTeamId || "__none__"} onValueChange={handleReportTeamChange}>
                <SelectTrigger className="h-9 w-full text-sm sm:w-60">
                  <SelectValue placeholder={translate({ th: "ดูเฉพาะบริบทราคา", en: "Price context only" })} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">
                    {translate({ th: "ดูเฉพาะบริบทราคา", en: "Price context only" })}
                  </SelectItem>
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
              {language === "th"
                ? "มูลค่าที่แสดงเป็นค่าประเมิน ณ วันที่ระบุ ไม่ใช่ราคาขาย การประเมินความคุ้มค่าเป็นดัชนีช่วยตัดสินใจที่อธิบายได้ ไม่ใช่ผลตอบแทนทางการเงินหรือการทำนายความสำเร็จหลังย้ายทีม"
                : `Estimated values are dated snapshots, not asking prices. Value screening is a transparent decision-support index—not financial ROI or a prediction of transfer success. ${MARKET_VALUE_RATE_NOTE}.`}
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
                  ? translate({
                      th: "ไม่พบผู้เล่นที่มีข้อมูลราคาประเมินและอยู่ภายในงบนี้ ลองเพิ่มงบหรือล้างตัวกรอง",
                      en: "No players with an estimated value fit this budget. Try increasing or clearing the budget.",
                    })
                  : translate({ th: "ไม่พบผู้เล่นที่คล้ายกัน", en: "No similar players found." })}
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
                        {s.age
                          ? translate({ th: ` · ${s.age} ปี`, en: ` · ${s.age} yrs` })
                          : ""}
                      </div>
                    </Link>

                    <div className="w-24 text-right">
                      <p className="text-sm font-semibold text-slate-200">
                        {formatMarketValueDual(s.market_value_eur, s.market_value_text, language)}
                      </p>
                      <p className="text-[10px] text-muted-foreground">
                        {localizeValueLabel(
                          s.value_assessment?.price_band_label ??
                            translate({ th: "มูลค่าประเมิน", en: "Est. value" }),
                          language,
                        )}
                      </p>
                    </div>

                    {/* Similarity bar */}
                    <div className="w-36">
                      <div className="flex items-center justify-between text-xs mb-1">
                        <span className="text-muted-foreground">
                          {s.scoring_method === "v2.1-fallback"
                            ? translate({ th: "สำรอง V2.1", en: "V2.1 fallback" })
                            : translate({ th: "ความคล้ายจาก ML", en: "ML Similarity" })}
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
                          {translate({
                            th: `ความสอดคล้อง 8 แกน ${s.v2_1_similarity_score.toFixed(1)}/100`,
                            en: `8-axis agreement ${s.v2_1_similarity_score.toFixed(1)}/100`,
                          })}
                        </p>
                      )}
                      {s.different_in.length > 0 && (
                        <p className="mt-0.5 text-[10px] leading-4 text-amber-300">
                          {translate({ th: "จุดที่ต่างกัน", en: "Visual gaps" })}: {s.different_in.map((item) => localizeDimensionLabel(item, language)).join(", ")}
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
                        <p className="text-[10px] text-muted-foreground">
                          {translate({ th: "แท็กติก", en: "Tactical" })}
                        </p>
                      </div>
                    )}

                    {s.value_assessment?.status === "available" && s.value_assessment.screening_score != null && (
                      <div className="w-40 rounded-lg border border-blue-500/20 bg-blue-500/[0.05] px-2.5 py-1.5 text-center">
                        <span className="text-sm font-semibold text-blue-300">
                          {s.value_assessment.screening_score.toFixed(0)}
                        </span>
                        <p className="text-[10px] leading-tight text-muted-foreground">
                          {localizeValueLabel(s.value_assessment.verdict_label, language)}
                        </p>
                      </div>
                    )}
                    {targetTeamId && s.value_assessment && s.value_assessment.status !== "available" && (
                      <div className="w-40 text-center text-[10px] text-amber-300">
                        {localizeValueLabel(s.value_assessment.verdict_label, language)}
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
                    {translate({ th: "ทีมเป้าหมาย (ไม่บังคับ)", en: "Target team (optional)" })}
                  </label>
                  <Select value={targetTeamId || "__none__"} onValueChange={handleReportTeamChange}>
                    <SelectTrigger className="h-9 text-sm">
                      <SelectValue
                        placeholder={translate({
                          th: "รายงานภาพรวมโดยไม่ระบุทีม",
                          en: "General report without a target team",
                        })}
                      />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__none__">
                        {translate({
                          th: "รายงานภาพรวมโดยไม่ระบุทีม",
                          en: "General report without a target team",
                        })}
                      </SelectItem>
                      {teams.map((t) => (
                        <SelectItem key={t.id} value={t.id}>
                          {t.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <p className="text-[11px] text-muted-foreground">
                  {translate({
                    th: "เมื่อเลือกทีม รายงานจะอ้างอิง Compatibility Index และไม่ทำนายผลสำเร็จหลังย้ายทีม",
                    en: "When a team is selected, the report references the Compatibility Index and does not predict post-transfer success.",
                  })}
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
                {translate({
                  th: "กำลังสร้างรายงานสเกาต์ 9 หัวข้อ…",
                  en: "Generating the 9-section scouting report…",
                })}
              </span>
            </div>
          )}

          {report && !reportLoading && (
            <>
              <div className="flex items-center justify-between">
                {report.is_mock ? (
                  <Badge className="bg-amber-600/20 text-amber-300 border-amber-500/30 text-xs">
                    {translate({
                      th: "รายงานจากหลักฐานในระบบ",
                      en: "Evidence-based system report",
                    })}
                  </Badge>
                ) : (
                  <Badge className="bg-emerald-600/20 text-emerald-300 border-emerald-500/30 text-xs">
                    {translate({ th: "สร้างด้วย Gemini", en: "Generated with Gemini" })}
                  </Badge>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => window.print()}
                  className="gap-1.5 text-xs"
                >
                  <Download className="h-3.5 w-3.5" />
                  {translate({ th: "ส่งออก PDF", en: "Export PDF" })}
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

function localizeValueLabel(label: string, language: Language): string {
  if (language === "en") return label;

  const labels: Record<string, string> = {
    "Lower-priced": "ราคาค่อนข้างต่ำ",
    "Mid-market": "ราคาระดับกลาง",
    Premium: "ราคาสูง",
    "Top-market": "ราคาสูงสุดของตลาด",
    "Select a target team": "เลือกทีมเป้าหมาย",
    "Fit evidence unavailable": "ไม่มีข้อมูลความเหมาะสมเพียงพอ",
    "Market value unavailable": "ไม่มีข้อมูลมูลค่าตลาด",
    "Age evidence unavailable": "ไม่มีข้อมูลอายุเพียงพอ",
    "Needs more evidence": "ต้องการข้อมูลเพิ่มเติม",
    "Low tactical fit": "ความเข้ากับแท็กติกต่ำ",
    "Top-market — budget check": "ราคาสูงสุดของตลาด — ควรตรวจงบ",
    "Promising value": "มีแนวโน้มคุ้มค่า",
    "Strong fit, premium price": "เข้ากับทีมดี แต่ราคาสูง",
    "Worth further scouting": "ควรสเกาต์เพิ่มเติม",
    "Premium price — review cost": "ราคาสูง — ควรทบทวนต้นทุน",
    "Compare alternatives": "ควรเปรียบเทียบตัวเลือกอื่น",
  };

  return labels[label] ?? label;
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
