"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  THead,
  TBody,
  TR,
  TH,
  TD,
} from "@/components/ui/table";
import { normalizePosition } from "@/lib/positions";
import type { Recommendation } from "@/lib/types";

interface RecommendationsTableProps {
  recommendations: Recommendation[];
  onViewPlayer?: (id: string) => void;
  isLoading?: boolean;
}

function fitColor(fit: number) {
  if (fit >= 75) return "bg-emerald-500/20 text-emerald-300 border-emerald-500/30";
  if (fit >= 55) return "bg-amber-500/20 text-amber-300 border-amber-500/30";
  return "bg-red-500/20 text-red-300 border-red-500/30";
}

export function RecommendationsTable({
  recommendations,
  onViewPlayer,
  isLoading,
}: RecommendationsTableProps) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base font-medium text-slate-300">
          📋 Recommended Transfers
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          {recommendations.length > 0
            ? `Top ${recommendations.length} players ranked by predicted fit score`
            : "Select a team and optionally a reference player to see recommendations"}
        </p>
      </CardHeader>
      <CardContent>
        {isLoading && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground py-6 justify-center">
            <div className="h-4 w-4 border-2 border-blue-400 border-t-transparent rounded-full animate-spin" />
            Loading recommendations…
          </div>
        )}
        {!isLoading && recommendations.length === 0 && (
          <p className="text-sm text-muted-foreground py-6 text-center">
            No recommendations yet
          </p>
        )}
        {!isLoading && recommendations.length > 0 && (
          <div className="overflow-x-auto">
            <Table>
              <THead>
                <TR>
                  <TH className="w-12 text-center">#</TH>
                  <TH>Player</TH>
                  <TH className="text-center">Pos</TH>
                  <TH className="text-center">Age</TH>
                  <TH className="text-center">Similarity</TH>
                  <TH className="text-center">Fit Score</TH>
                  <TH className="text-center">G+A/90</TH>
                  <TH></TH>
                </TR>
              </THead>
              <TBody>
                {recommendations.map((r) => (
                  <TR key={r.id} className="hover:bg-white/[0.02] transition-colors">
                    <TD className="text-center text-muted-foreground">
                      {r.rank}
                    </TD>
                    <TD>
                      <div className="font-medium text-slate-200">
                        {r.name}
                      </div>
                      {r.nationality && (
                        <div className="text-xs text-muted-foreground">
                          {r.nationality}
                        </div>
                      )}
                    </TD>
                    <TD className="text-center">
                      <Badge className="border border-[#1e293b] text-slate-300 text-xs">
                        {normalizePosition(r.position) || "—"}
                      </Badge>
                    </TD>
                    <TD className="text-center text-slate-300">
                      {r.age ?? "—"}
                    </TD>
                    <TD className="text-center text-slate-400">
                      {r.similarity != null
                        ? `${(r.similarity * 100).toFixed(0)}%`
                        : "—"}
                    </TD>
                    <TD className="text-center">
                      <Badge className={fitColor(r.predicted_fit)}>
                        {r.predicted_fit.toFixed(0)}
                      </Badge>
                    </TD>
                    <TD className="text-center text-slate-300">
                      {r.goal_contributions_per90.toFixed(2)}
                    </TD>
                    <TD className="text-right">
                      {onViewPlayer && (
                        <button
                          onClick={() => onViewPlayer(r.id)}
                          className="text-xs text-blue-400 hover:text-blue-300 transition-colors"
                        >
                          View
                        </button>
                      )}
                    </TD>
                  </TR>
                ))}
              </TBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
