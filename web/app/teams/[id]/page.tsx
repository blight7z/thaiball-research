"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Users } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ServerLoading } from "@/components/ui/server-loading";
import { ExplanationPanel } from "@/components/ai/ExplanationPanel";
import { useLanguage, type LocalizedValue } from "@/components/i18n";
import { TeamLogo } from "@/components/teams/TeamLogo";
import { getTeam, getTeamPlayers, type TeamPlayer } from "@/lib/api";
import { normalizePosition } from "@/lib/positions";
import { EUR_TO_THB, formatMarketValueDual } from "@/lib/currency";
import { localizePreferredFoot, localizeQuotaStatus } from "@/lib/player-labels";
import type { Team } from "@/lib/types";

const TEAM_METRICS = [
  { key: "matches_played", label: { en: "Matches Played", th: "จำนวนนัด" } },
  { key: "average_possession", label: { en: "Avg Possession %", th: "ครองบอลเฉลี่ย %" }, dec: 1 },
  { key: "goals_per_match", label: { en: "Goals/Match", th: "ประตู/นัด" }, dec: 2 },
  { key: "goals_conceded_per_match", label: { en: "Goals Conceded/Match", th: "เสียประตู/นัด" }, dec: 2 },
  { key: "shots_on_target_per_match", label: { en: "SoT/Match", th: "ยิงตรงกรอบ/นัด" }, dec: 2 },
  { key: "accurate_passes_per_match", label: { en: "Acc. Passes/Match", th: "จ่ายบอลสำเร็จ/นัด" }, dec: 1 },
  { key: "accurate_crosses_per_match", label: { en: "Acc. Crosses/Match", th: "ครอสสำเร็จ/นัด" }, dec: 2 },
  { key: "tackles_per_match", label: { en: "Tackles/Match", th: "แท็กเกิล/นัด" }, dec: 2 },
  { key: "interceptions_per_match", label: { en: "Interceptions/Match", th: "ตัดบอล/นัด" }, dec: 2 },
  { key: "touches_in_opposition_box", label: { en: "Box Touches", th: "สัมผัสบอลในเขตโทษคู่แข่ง" } },
  { key: "big_chances", label: { en: "Big Chances", th: "โอกาสสำคัญ" } },
  { key: "big_chances_missed", label: { en: "Big Chances Missed", th: "พลาดโอกาสสำคัญ" } },
  { key: "expected_goals", label: { en: "xG", th: "ประตูคาดการณ์ (xG)" }, dec: 1 },
  { key: "clean_sheets", label: { en: "Clean Sheets", th: "คลีนชีต" } },
  { key: "saves_per_match", label: { en: "Saves/Match", th: "เซฟ/นัด" }, dec: 2 },
  { key: "fotmob_rating", label: { en: "FotMob Rating", th: "คะแนน FotMob" }, dec: 1 },
];

function fmt(value: unknown, decimals?: number): string {
  if (value == null) return "—";
  const n = Number(value);
  if (isNaN(n)) return "—";
  return decimals != null ? n.toFixed(decimals) : String(n);
}

export default function TeamDetailPage() {
  const { language, translate } = useLanguage();
  const params = useParams();
  const id = params.id as string;
  const [team, setTeam] = useState<Team | null>(null);
  const [players, setPlayers] = useState<TeamPlayer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getTeam(id, language), getTeamPlayers(id)])
      .then(([t, p]) => {
        setTeam(t);
        setPlayers(p);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [id, language]);

  if (loading) {
    return <ServerLoading className="min-h-[50vh]" />;
  }

  if (error || !team) {
    return (
      <div className="p-6">
        <Link href="/teams" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> {translate({ en: "Back to Teams", th: "กลับไปหน้าทีม" })}
        </Link>
        <div className="mt-6 text-red-400">
          {error
            ? translate({ en: "Team details could not be loaded.", th: "โหลดข้อมูลทีมไม่สำเร็จ" })
            : translate({ en: "Team not found", th: "ไม่พบทีม" })}
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center gap-3">
        <Link href="/teams" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> {translate({ en: "Back", th: "กลับ" })}
        </Link>
      </div>

      <div className="flex items-center gap-4">
        <TeamLogo
          name={team.name}
          code={team.short_code}
          color={team.color}
          size={64}
        />
        <div>
          <h1 className="text-2xl font-bold text-white">{team.name}</h1>
          <div className="flex gap-3 text-sm text-muted-foreground">
            {team.league && <span>{team.league}</span>}
            {team.season && <span>{translate({ en: `Season ${team.season}`, th: `ฤดูกาล ${team.season}` })}</span>}
          </div>
        </div>
      </div>

      {/* Quick stat cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard label={translate({ en: "Matches", th: "นัด" })} value={team.matches_played} />
        <StatCard label="xG" value={team.expected_goals} dec={1} />
        <StatCard label={translate({ en: "FotMob Rating", th: "คะแนน FotMob" })} value={team.fotmob_rating} dec={1} />
        <StatCard label={translate({ en: "Clean Sheets", th: "คลีนชีต" })} value={team.clean_sheets} />
      </div>

      {/* Full metrics */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base font-medium text-slate-300">
            {translate({ en: "Team Metrics", th: "สถิติทีม" })}
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            {translate({ en: "Season statistics and performance indicators", th: "สถิติฤดูกาลและตัวชี้วัดผลงาน" })}
          </p>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
            {TEAM_METRICS.map((m) => (
              <div
                key={m.key}
                className="bg-[#1e293b]/50 rounded-lg p-3 text-center"
              >
                <p className="text-xs text-muted-foreground mb-1">{translate(m.label as LocalizedValue)}</p>
                <p className="text-lg font-semibold text-slate-200">
                  {fmt(team[m.key as keyof Team], m.dec)}
                </p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Tactical Summary (from Gemini) */}
      {team.tactical_summary && (
        <ExplanationPanel
          markdown={team.tactical_summary}
          isLoading={false}
          title={translate({ en: "Team tactical analysis", th: "วิเคราะห์แท็กติกทีม" })}
          description={translate({
            en: "A playing-style summary based on the displayed season statistics, not a match-result prediction.",
            th: "สรุปรูปแบบการเล่นจากสถิติทีมในฤดูกาลที่แสดง ไม่ใช่การทำนายผลการแข่งขัน",
          })}
        />
      )}

      {/* Player Roster */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base font-medium text-slate-300 flex items-center gap-2">
            <Users className="h-4 w-4" />
            {translate({ en: "Squad", th: "รายชื่อนักเตะ" })}
            <span className="text-xs text-muted-foreground font-normal">
              {translate({ en: `${players.length} players in pool`, th: `${players.length} คนในฐานข้อมูล` })}
            </span>
          </CardTitle>
          <p className="text-[10px] text-slate-500">
            {translate({
              en: `Approximate display rate: €1 = ฿${EUR_TO_THB}`,
              th: `อัตราแสดงผลโดยประมาณ: €1 = ฿${EUR_TO_THB}`,
            })}
          </p>
        </CardHeader>
        <CardContent>
          {players.length === 0 ? (
            <p className="text-sm text-muted-foreground py-4">
              {translate({ en: "No players from this team in the scouting pool.", th: "ไม่พบนักเตะจากทีมนี้ในฐานข้อมูลสเกาต์" })}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-slate-700">
                    <th className="pb-2 pr-3 font-medium">{translate({ en: "Player", th: "นักเตะ" })}</th>
                    <th className="pb-2 px-3 font-medium">{translate({ en: "Position", th: "ตำแหน่ง" })}</th>
                    <th className="pb-2 px-3 font-medium">{translate({ en: "Age", th: "อายุ" })}</th>
                    <th className="pb-2 px-3 font-medium">{translate({ en: "Nationality", th: "สัญชาติ" })}</th>
                    <th className="pb-2 px-3 font-medium">{translate({ en: "Foot", th: "เท้าถนัด" })}</th>
                    <th className="pb-2 px-3 font-medium">{translate({ en: "Quota", th: "โควตา" })}</th>
                    <th className="pb-2 pl-3 font-medium">{translate({ en: "Market Value", th: "มูลค่าประเมิน" })}</th>
                  </tr>
                </thead>
                <tbody>
                  {players.map((p) => (
                    <tr
                      key={p.id}
                      className="border-b border-slate-800 hover:bg-slate-800/40 transition-colors"
                    >
                      <td className="py-2.5 pr-3">
                        <Link
                          href={`/players/${p.id}`}
                          className="font-medium text-blue-400 hover:text-blue-300 hover:underline"
                        >
                          {p.name}
                        </Link>
                        {p.old_club && (
                          <p className="text-[10px] text-muted-foreground">
                            {translate({ en: "from", th: "จาก" })} {p.old_club}
                          </p>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-slate-300">
                        {p.position_code || normalizePosition(p.position) || "—"}
                      </td>
                      <td className="py-2.5 px-3 text-slate-300">
                        {p.age ?? "—"}
                      </td>
                      <td className="py-2.5 px-3 text-slate-300">
                        {p.nationality || "—"}
                      </td>
                      <td className="py-2.5 px-3 text-slate-300">
                        {localizePreferredFoot(p.preferred_foot, language)}
                      </td>
                      <td className="py-2.5 px-3">
                        {p.quota_status ? (
                          <span className="text-xs px-2 py-0.5 rounded bg-slate-700 text-slate-200">
                            {localizeQuotaStatus(p.quota_status, language)}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="py-2.5 pl-3 text-slate-300">
                        {formatMarketValueDual(p.market_value_eur, p.market_value_text, language)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

    </div>
  );
}

function StatCard({ label, value, dec }: { label: string; value: unknown; dec?: number }) {
  return (
    <Card>
      <CardContent className="p-4">
        <p className="text-xs text-muted-foreground mb-1">{label}</p>
        <p className="text-xl font-bold text-white">
          {value != null ? (dec ? Number(value).toFixed(dec) : String(value)) : "—"}
        </p>
      </CardContent>
    </Card>
  );
}
