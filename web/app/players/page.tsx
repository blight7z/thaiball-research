"use client";

import { useState, useEffect, useCallback, useRef } from "react";
import Link from "next/link";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ServerLoading } from "@/components/ui/server-loading";
import {
  Table,
  THead,
  TBody,
  TR,
  TH,
  TD,
} from "@/components/ui/table";
import { FilterPanel } from "@/components/players/FilterPanel";
import { ShortlistButton } from "@/components/shortlist/ShortlistButton";
import {
  searchPlayersAdvanced,
  type AdvancedSearchParams,
  type PlayerSearchRow,
} from "@/lib/api";
import { normalizePosition } from "@/lib/positions";
import { formatMarketValueDual } from "@/lib/currency";
import { Eye, Users } from "lucide-react";

const PAGE_SIZE = 25;

export default function PlayersPage() {
  const [filters, setFilters] = useState<Record<string, string | number | undefined>>({});
  const [results, setResults] = useState<PlayerSearchRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const debounceRef = useRef<NodeJS.Timeout | null>(null);

  const hasActiveFilters = Object.values(filters).some(
    (v) => v !== undefined && v !== null && v !== "" && v !== 0,
  );

  const onChange = useCallback((key: string, value: string | number | undefined) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
    setPage(1); // reset page on any filter change
  }, []);

  const onReset = useCallback(() => {
    setFilters({});
    setPage(1);
  }, []);

  // Debounced fetch
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      setLoading(true);
      const params = {
        ...filters,
        page,
        page_size: PAGE_SIZE,
      } as AdvancedSearchParams;
      searchPlayersAdvanced(params)
        .then((data) => {
          setResults(data.results || []);
          setTotal(data.total || 0);
        })
        .catch(() => {
          setResults([]);
          setTotal(0);
        })
        .finally(() => setLoading(false));
    }, 300);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [filters, page]);

  const totalPages = Math.ceil(total / PAGE_SIZE);

  return (
    <div className="p-6 space-y-6 max-w-7xl mx-auto">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Player Pool</h1>
          <p className="text-sm text-muted-foreground mt-1">
            {loading ? "Searching…" : `${total} players found`}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        {/* Left: filters */}
        <div className="space-y-4">
          {/* Quick search */}
          <input
            type="text"
            value={(filters.q as string) || ""}
            onChange={(e) => onChange("q", e.target.value || undefined)}
            placeholder="Quick search…"
            className="w-full bg-[#1e293b] border border-[#1e293b] rounded-lg px-3 py-2 text-sm text-slate-200 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-blue-500/50"
          />
          <FilterPanel
            filters={filters}
            onChange={onChange}
            onReset={onReset}
            hasActiveFilters={hasActiveFilters}
          />
        </div>

        {/* Right: results */}
        <Card className="min-w-0">
          <CardContent className="p-0">
            {loading ? (
              <ServerLoading />
            ) : results.length === 0 ? (
              <div className="text-center py-16 text-muted-foreground">
                No players match your filters.
              </div>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <Table>
                    <THead>
                      <TR>
                        <TH>Player</TH>
                        <TH className="text-center">Pos</TH>
                        <TH className="text-center">Foot</TH>
                        <TH className="text-center">Age</TH>
                        <TH className="text-center">Quota</TH>
                        <TH className="text-center">G/90</TH>
                        <TH className="text-center">Value</TH>
                        <TH></TH>
                      </TR>
                    </THead>
                    <TBody>
                      {results.map((p) => (
                        <TR
                          key={p.id}
                          className="hover:bg-white/[0.02] transition-colors"
                        >
                          <TD>
                            <div className="font-medium text-slate-200">
                              {p.name}
                            </div>
                            <div className="text-xs text-muted-foreground">
                              {[p.new_team, p.new_league].filter(Boolean).join(" · ") ||
                                [p.old_club, p.old_league].filter(Boolean).join(" · ")}
                            </div>
                          </TD>
                          <TD className="text-center">
                            <Badge className="border border-[#1e293b] text-slate-300 text-xs">
                              {p.position_code || normalizePosition(p.position) || "?"}
                            </Badge>
                          </TD>
                          <TD className="text-center text-xs text-slate-400">
                            {p.preferred_foot || "—"}
                          </TD>
                          <TD className="text-center text-slate-300">
                            {p.age ?? "—"}
                          </TD>
                          <TD className="text-center">
                            <Badge
                              className={
                                p.quota_status === "thai"
                                  ? "border border-emerald-500/30 text-emerald-300"
                                  : p.quota_status === "asean"
                                  ? "border border-blue-500/30 text-blue-300"
                                  : "border border-amber-500/30 text-amber-300"
                              }
                            >
                              {p.quota_status || "—"}
                            </Badge>
                          </TD>
                          <TD className="text-center text-slate-300">
                            {p.goals_per90 != null ? p.goals_per90.toFixed(2) : "—"}
                          </TD>
                          <TD className="text-center text-xs text-slate-400">
                            {formatMarketValueDual(p.market_value_eur, p.market_value_text)}
                          </TD>
                          <TD className="text-right">
                            <div className="flex items-center justify-end gap-1">
                              <ShortlistButton
                                player={p}
                                iconOnly
                                className="border-0 bg-transparent text-slate-400 hover:bg-white/[0.05] hover:text-amber-300"
                              />
                              <Link
                                href={`/players/${p.id}`}
                                className="p-1.5 rounded hover:bg-white/[0.05] text-slate-400 hover:text-blue-400 transition-colors"
                                title="View profile"
                                aria-label={`View ${p.name} profile`}
                              >
                                <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                              </Link>
                              <Link
                                href={`/players/${p.id}?tab=similar`}
                                className="p-1.5 rounded hover:bg-white/[0.05] text-slate-400 hover:text-blue-400 transition-colors"
                                title="Similar players"
                                aria-label={`Find players similar to ${p.name}`}
                              >
                                <Users className="h-3.5 w-3.5" aria-hidden="true" />
                              </Link>
                            </div>
                          </TD>
                        </TR>
                      ))}
                    </TBody>
                  </Table>
                </div>

                {/* Pagination */}
                {totalPages > 1 && (
                  <div className="flex items-center justify-between border-t border-[var(--card-border)] px-4 py-3">
                    <span className="text-xs text-muted-foreground">
                      Page {page} of {totalPages}
                    </span>
                    <div className="flex gap-1">
                      <button
                        disabled={page <= 1}
                        onClick={() => setPage(page - 1)}
                        className="px-3 py-1 text-xs rounded border border-[var(--card-border)] text-slate-300 hover:bg-white/[0.05] disabled:opacity-30 disabled:cursor-not-allowed"
                      >
                        Previous
                      </button>
                      <button
                        disabled={page >= totalPages}
                        onClick={() => setPage(page + 1)}
                        className="px-3 py-1 text-xs rounded border border-[var(--card-border)] text-slate-300 hover:bg-white/[0.05] disabled:opacity-30 disabled:cursor-not-allowed"
                      >
                        Next
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
