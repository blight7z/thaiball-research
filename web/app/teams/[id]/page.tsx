"use client";

import { useState, useEffect } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Users } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ExplanationPanel } from "@/components/ai/ExplanationPanel";
import { TeamLogo } from "@/components/teams/TeamLogo";
import { getTeam, getTeamPlayers, type TeamPlayer } from "@/lib/api";
import { normalizePosition } from "@/lib/positions";
import { formatMarketValueDual, MARKET_VALUE_RATE_NOTE } from "@/lib/currency";
import type { Team } from "@/lib/types";

const TEAM_METRICS = [
  { key: "matches_played", label: "Matches Played" },
  { key: "average_possession", label: "Avg Possession %", dec: 1 },
  { key: "goals_per_match", label: "Goals/Match", dec: 2 },
  { key: "goals_conceded_per_match", label: "Goals Conceded/Match", dec: 2 },
  { key: "shots_on_target_per_match", label: "SoT/Match", dec: 2 },
  { key: "accurate_passes_per_match", label: "Acc. Passes/Match", dec: 1 },
  { key: "accurate_crosses_per_match", label: "Acc. Crosses/Match", dec: 2 },
  { key: "tackles_per_match", label: "Tackles/Match", dec: 2 },
  { key: "interceptions_per_match", label: "Interceptions/Match", dec: 2 },
  { key: "touches_in_opposition_box", label: "Box Touches" },
  { key: "big_chances", label: "Big Chances" },
  { key: "big_chances_missed", label: "Big Chances Missed" },
  { key: "expected_goals", label: "xG", dec: 1 },
  { key: "clean_sheets", label: "Clean Sheets" },
  { key: "saves_per_match", label: "Saves/Match", dec: 2 },
  { key: "fotmob_rating", label: "FotMob Rating", dec: 1 },
];

function fmt(value: unknown, decimals?: number): string {
  if (value == null) return "—";
  const n = Number(value);
  if (isNaN(n)) return "—";
  return decimals != null ? n.toFixed(decimals) : String(n);
}

export default function TeamDetailPage() {
  const params = useParams();
  const id = params.id as string;
  const [team, setTeam] = useState<Team | null>(null);
  const [players, setPlayers] = useState<TeamPlayer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([getTeam(id), getTeamPlayers(id)])
      .then(([t, p]) => {
        setTeam(t);
        setPlayers(p);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center">
        <div className="h-6 w-6 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (error || !team) {
    return (
      <div className="p-6">
        <Link href="/teams" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Teams
        </Link>
        <div className="mt-6 text-red-400">{error || "Team not found"}</div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center gap-3">
        <Link href="/teams" className="text-sm text-blue-400 hover:underline flex items-center gap-1">
          <ArrowLeft className="h-3.5 w-3.5" /> Back
        </Link>
      </div>

      <div className="flex items-center gap-4">
        <TeamLogo
          name={team.name}
          logo={team.logo}
          color={team.color}
          size={64}
        />
        <div>
          <h1 className="text-2xl font-bold text-white">{team.name}</h1>
          <div className="flex gap-3 text-sm text-muted-foreground">
            {team.league && <span>{team.league}</span>}
            {team.season && <span>Season {team.season}</span>}
          </div>
        </div>
      </div>

      {/* Quick stat cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard label="Matches" value={team.matches_played} />
        <StatCard label="xG" value={team.expected_goals} dec={1} />
        <StatCard label="FotMob Rating" value={team.fotmob_rating} dec={1} />
        <StatCard label="Clean Sheets" value={team.clean_sheets} />
      </div>

      {/* Full metrics */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base font-medium text-slate-300">
            Team Metrics
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            Season statistics and performance indicators
          </p>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
            {TEAM_METRICS.map((m) => (
              <div
                key={m.key}
                className="bg-[#1e293b]/50 rounded-lg p-3 text-center"
              >
                <p className="text-xs text-muted-foreground mb-1">{m.label}</p>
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
          title="วิเคราะห์แท็กติกทีม"
          description="สรุปรูปแบบการเล่นจากสถิติทีมในฤดูกาลที่แสดง ไม่ใช่การทำนายผลการแข่งขัน"
        />
      )}

      {/* Player Roster */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base font-medium text-slate-300 flex items-center gap-2">
            <Users className="h-4 w-4" />
            Squad
            <span className="text-xs text-muted-foreground font-normal">
              {players.length} players in pool
            </span>
          </CardTitle>
          <p className="text-[10px] text-slate-500">{MARKET_VALUE_RATE_NOTE}</p>
        </CardHeader>
        <CardContent>
          {players.length === 0 ? (
            <p className="text-sm text-muted-foreground py-4">
              No players from this team in the scouting pool.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b border-slate-700">
                    <th className="pb-2 pr-3 font-medium">Player</th>
                    <th className="pb-2 px-3 font-medium">Position</th>
                    <th className="pb-2 px-3 font-medium">Age</th>
                    <th className="pb-2 px-3 font-medium">Nationality</th>
                    <th className="pb-2 px-3 font-medium">Foot</th>
                    <th className="pb-2 px-3 font-medium">Quota</th>
                    <th className="pb-2 pl-3 font-medium">Market Value</th>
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
                            from {p.old_club}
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
                        {p.preferred_foot || "—"}
                      </td>
                      <td className="py-2.5 px-3">
                        {p.quota_status ? (
                          <span className="text-xs px-2 py-0.5 rounded bg-slate-700 text-slate-200">
                            {p.quota_status}
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="py-2.5 pl-3 text-slate-300">
                        {formatMarketValueDual(p.market_value_eur, p.market_value_text)}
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
