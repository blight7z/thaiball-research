"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  Check,
  ClipboardList,
  GitCompareArrows,
  Search,
  Star,
  Trash2,
  Users,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  useShortlist,
  type ShortlistEntry,
  type ShortlistStatus,
} from "@/components/shortlist/ShortlistProvider";
import { getPlayer } from "@/lib/api";
import { formatMarketValueDual } from "@/lib/currency";
import type { Player } from "@/lib/types";

const MAX_COMPARISON_PLAYERS = 3;

const STATUS_OPTIONS: {
  value: ShortlistStatus;
  label: string;
  tone: string;
}[] = [
  {
    value: "discovered",
    label: "Discovered",
    tone: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  },
  {
    value: "review",
    label: "In review",
    tone: "border-blue-500/30 bg-blue-500/10 text-blue-300",
  },
  {
    value: "shortlisted",
    label: "Shortlisted",
    tone: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  },
  {
    value: "rejected",
    label: "Rejected",
    tone: "border-red-500/30 bg-red-500/10 text-red-300",
  },
];

const COMPARISON_METRICS: {
  key: keyof Player;
  label: string;
  decimals?: number;
}[] = [
  { key: "before_minutes", label: "Minutes" },
  { key: "before_matches", label: "Matches" },
  { key: "before_rating", label: "Rating", decimals: 2 },
  { key: "before_goals_per90", label: "Goals / 90", decimals: 2 },
  { key: "before_assists_per90", label: "Assists / 90", decimals: 2 },
  { key: "before_shots_per90", label: "Shots / 90", decimals: 2 },
  {
    key: "before_shots_on_target_per90",
    label: "Shots on target / 90",
    decimals: 2,
  },
  {
    key: "before_chances_created_per90",
    label: "Chances created / 90",
    decimals: 2,
  },
  { key: "before_dribbles_per90", label: "Dribbles / 90", decimals: 2 },
  {
    key: "before_touches_in_opposition_box_per90",
    label: "Box touches / 90",
    decimals: 2,
  },
  {
    key: "before_defensive_actions_per90",
    label: "Defensive actions / 90",
    decimals: 2,
  },
];

function statusMeta(status: ShortlistStatus) {
  return (
    STATUS_OPTIONS.find((option) => option.value === status) ??
    STATUS_OPTIONS[0]
  );
}

function formatValue(value: unknown, decimals?: number) {
  if (value === null || value === undefined || value === "") return "—";
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return decimals === undefined
    ? number.toLocaleString()
    : number.toFixed(decimals);
}

function playerContext(entry: ShortlistEntry) {
  return [entry.position, entry.team, entry.league].filter(Boolean).join(" · ");
}

export default function ShortlistPage() {
  const {
    entries,
    hydrated,
    removePlayer,
    updateEntry,
  } = useShortlist();
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [comparisonResult, setComparisonResult] = useState<{
    key: string;
    players: Record<string, Player>;
    error: string | null;
  }>({ key: "", players: {}, error: null });

  const selectedKey = selectedIds
    .filter((id) => entries.some((entry) => entry.id === id))
    .join("|");

  useEffect(() => {
    if (!selectedKey) return;

    let cancelled = false;
    const ids = selectedKey.split("|");

    Promise.allSettled(ids.map((id) => getPlayer(id)))
      .then((results) => {
        if (cancelled) return;

        const loaded: Record<string, Player> = {};
        results.forEach((result, index) => {
          if (result.status === "fulfilled") {
            loaded[ids[index]] = result.value;
          }
        });

        const failedCount = results.length - Object.keys(loaded).length;
        setComparisonResult({
          key: selectedKey,
          players: loaded,
          error:
            failedCount > 0
              ? `${failedCount} player${failedCount === 1 ? "" : "s"} could not be loaded. Try again or change the selection.`
              : null,
        });
      });

    return () => {
      cancelled = true;
    };
  }, [selectedKey]);

  const activeSelectedIds = useMemo(
    () => (selectedKey ? selectedKey.split("|") : []),
    [selectedKey],
  );

  const selectedEntries = useMemo(
    () =>
      activeSelectedIds
        .map((id) => entries.find((entry) => entry.id === id))
        .filter((entry): entry is ShortlistEntry => Boolean(entry)),
    [entries, activeSelectedIds],
  );

  const toggleComparison = (playerId: string) => {
    setSelectedIds((current) => {
      const available = current.filter((id) =>
        entries.some((entry) => entry.id === id),
      );
      if (available.includes(playerId)) {
        return available.filter((id) => id !== playerId);
      }
      if (available.length >= MAX_COMPARISON_PLAYERS) return available;
      return [...available, playerId];
    });
  };

  const comparisonLoading =
    activeSelectedIds.length > 0 && comparisonResult.key !== selectedKey;
  const comparisonPlayers =
    comparisonResult.key === selectedKey ? comparisonResult.players : {};
  const comparisonError =
    comparisonResult.key === selectedKey ? comparisonResult.error : null;

  if (!hydrated) {
    return (
      <div className="flex min-h-[55vh] items-center justify-center">
        <div
          className="h-7 w-7 animate-spin rounded-full border-2 border-blue-400 border-t-transparent"
          aria-label="Loading shortlist"
        />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="mb-2 flex items-center gap-2 text-sm font-medium text-blue-400">
            <ClipboardList className="h-4 w-4" />
            Recruitment workspace
          </div>
          <h1 className="text-2xl font-bold text-white">Scouting shortlist</h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--muted-foreground)]">
            Move candidates from discovery to a final decision, keep analyst
            notes, and compare up to three players in one view.
          </p>
        </div>
        <Link
          href="/players"
          className="inline-flex h-9 w-full items-center justify-center gap-2 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] transition-colors hover:bg-blue-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)] sm:w-auto"
        >
          <Search className="h-4 w-4" />
          Find players
        </Link>
      </header>

      <section
        className="grid gap-3 sm:grid-cols-3"
        aria-label="Scouting workflow"
      >
        <WorkflowStep
          number="1"
          icon={<Search className="h-4 w-4" />}
          title="Discover"
          description="Save candidates from search or player profiles."
        />
        <WorkflowStep
          number="2"
          icon={<GitCompareArrows className="h-4 w-4" />}
          title="Review"
          description="Compare evidence and record analyst notes."
        />
        <WorkflowStep
          number="3"
          icon={<Check className="h-4 w-4" />}
          title="Decide"
          description="Promote the strongest candidates to Shortlisted."
        />
      </section>

      {entries.length === 0 ? (
        <Card className="border-dashed">
          <CardContent className="flex flex-col items-center px-6 py-16 text-center">
            <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-blue-500/10 text-blue-400">
              <Star className="h-6 w-6" />
            </div>
            <h2 className="text-lg font-semibold text-slate-100">
              No players saved yet
            </h2>
            <p className="mt-2 max-w-md text-sm text-[var(--muted-foreground)]">
              Add players from the player pool, a profile, or a similarity
              result. Your shortlist is stored only in this browser.
            </p>
            <Link
              href="/players"
              className="mt-5 inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)] transition-colors hover:bg-blue-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ring)]"
            >
              Browse player pool
              <ArrowRight className="h-4 w-4" />
            </Link>
          </CardContent>
        </Card>
      ) : (
        <>
          <Card>
            <CardHeader className="border-b border-[var(--card-border)] pb-4">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <CardTitle className="text-base font-semibold text-slate-100">
                    Candidates
                  </CardTitle>
                  <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                    {entries.length} saved · {activeSelectedIds.length}/
                    {MAX_COMPARISON_PLAYERS} selected for comparison
                  </p>
                </div>
                <p className="text-xs text-[var(--muted-foreground)]">
                  Saved locally in this browser
                </p>
              </div>
            </CardHeader>
            <CardContent className="divide-y divide-[var(--card-border)] p-0">
              {entries.map((entry) => {
                const selected = activeSelectedIds.includes(entry.id);
                const comparisonFull =
                  activeSelectedIds.length >= MAX_COMPARISON_PLAYERS &&
                  !selected;
                const status = statusMeta(entry.status);

                return (
                  <article
                    key={entry.id}
                    className="grid gap-4 p-4 md:grid-cols-[minmax(190px,1.2fr)_160px_minmax(220px,1.5fr)_auto] md:items-center"
                  >
                    <div className="min-w-0">
                      <div className="flex items-start gap-3">
                        <button
                          type="button"
                          disabled={comparisonFull}
                          aria-pressed={selected}
                          aria-label={`${
                            selected ? "Remove" : "Add"
                          } ${entry.name} ${
                            selected ? "from" : "to"
                          } comparison`}
                          title={
                            comparisonFull
                              ? "You can compare up to three players"
                              : undefined
                          }
                          onClick={() => toggleComparison(entry.id)}
                          className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border transition-colors ${
                            selected
                              ? "border-blue-500 bg-blue-500 text-white"
                              : "border-slate-600 bg-transparent text-transparent hover:border-blue-400"
                          } disabled:cursor-not-allowed disabled:opacity-35`}
                        >
                          <Check className="h-3.5 w-3.5" />
                        </button>
                        <div className="min-w-0">
                          <Link
                            href={`/players/${entry.id}`}
                            className="font-semibold text-slate-100 transition-colors hover:text-blue-400"
                          >
                            {entry.name}
                          </Link>
                          <p className="mt-0.5 truncate text-xs text-[var(--muted-foreground)]">
                            {playerContext(entry) || "Player context unavailable"}
                          </p>
                          <div className="mt-2 flex flex-wrap gap-2 text-[11px] text-slate-400">
                            {entry.age != null && <span>Age {entry.age}</span>}
                            {entry.nationality && (
                              <span>{entry.nationality}</span>
                            )}
                            {entry.minutes != null && (
                              <span>
                                {entry.minutes.toLocaleString()} previous-season
                                min
                              </span>
                            )}
                            {(entry.marketValueEur || entry.marketValue) && (
                              <span>
                                {formatMarketValueDual(entry.marketValueEur, entry.marketValue)}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>

                    <label className="block">
                      <span className="sr-only">
                        Recruitment status for {entry.name}
                      </span>
                      <select
                        value={entry.status}
                        onChange={(event) =>
                          updateEntry(entry.id, {
                            status: event.target.value as ShortlistStatus,
                          })
                        }
                        className={`h-9 w-full rounded-lg border px-2.5 text-xs font-medium outline-none transition-colors focus:ring-2 focus:ring-blue-500/40 ${status.tone}`}
                      >
                        {STATUS_OPTIONS.map((option) => (
                          <option
                            key={option.value}
                            value={option.value}
                            className="bg-[#111827] text-slate-200"
                          >
                            {option.label}
                          </option>
                        ))}
                      </select>
                    </label>

                    <label className="block">
                      <span className="sr-only">
                        Analyst note for {entry.name}
                      </span>
                      <textarea
                        value={entry.note}
                        onChange={(event) =>
                          updateEntry(entry.id, { note: event.target.value })
                        }
                        rows={2}
                        maxLength={600}
                        placeholder="Add evidence, risks, or next action…"
                        className="min-h-16 w-full resize-y rounded-lg border border-[var(--card-border)] bg-[#0c1322] px-3 py-2 text-sm text-slate-200 outline-none transition-colors placeholder:text-slate-600 focus:border-blue-500/60 focus:ring-2 focus:ring-blue-500/20"
                      />
                    </label>

                    <button
                      type="button"
                      onClick={() => removePlayer(entry.id)}
                      aria-label={`Remove ${entry.name} from shortlist`}
                      title="Remove from shortlist"
                      className="flex h-9 w-9 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-red-500/10 hover:text-red-400"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </article>
                );
              })}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="border-b border-[var(--card-border)] pb-4">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <CardTitle className="flex items-center gap-2 text-base font-semibold text-slate-100">
                    <GitCompareArrows className="h-4 w-4 text-blue-400" />
                    Side-by-side comparison
                  </CardTitle>
                  <p className="mt-1 text-xs text-[var(--muted-foreground)]">
                    Select up to three candidates above. Per-90 output describes
                    player style and production; run team compatibility
                    separately before making a recruitment decision.
                  </p>
                </div>
                <Badge className="w-fit border border-blue-500/25 bg-blue-500/10 text-blue-300">
                  {activeSelectedIds.length}/{MAX_COMPARISON_PLAYERS} selected
                </Badge>
              </div>
            </CardHeader>
            <CardContent className="p-0">
              {activeSelectedIds.length === 0 ? (
                <div className="flex flex-col items-center px-6 py-12 text-center text-[var(--muted-foreground)]">
                  <Users className="mb-3 h-7 w-7 text-slate-600" />
                  <p className="text-sm">
                    Tick two or three candidates to compare their evidence.
                  </p>
                </div>
              ) : comparisonLoading ? (
                <div className="flex items-center justify-center gap-3 py-12">
                  <div className="h-5 w-5 animate-spin rounded-full border-2 border-blue-400 border-t-transparent" />
                  <span className="text-sm text-slate-400">
                    Loading comparison…
                  </span>
                </div>
              ) : (
                <>
                  {comparisonError && (
                    <div
                      role="alert"
                      className="border-b border-red-500/20 bg-red-500/5 px-4 py-3 text-sm text-red-300"
                    >
                      {comparisonError}
                    </div>
                  )}
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[720px] text-left text-sm">
                      <thead>
                        <tr className="border-b border-[var(--card-border)]">
                          <th className="w-52 px-4 py-4 text-xs font-medium uppercase tracking-wide text-slate-500">
                            Metric
                          </th>
                          {selectedEntries.map((entry) => {
                            const player = comparisonPlayers[entry.id];
                            return (
                              <th
                                key={entry.id}
                                className="min-w-44 px-4 py-4 align-top"
                              >
                                <Link
                                  href={`/players/${entry.id}`}
                                  className="font-semibold text-slate-100 transition-colors hover:text-blue-400"
                                >
                                  {entry.name}
                                </Link>
                                <p className="mt-1 text-xs font-normal text-[var(--muted-foreground)]">
                                  {[
                                    player?.position_code ||
                                      player?.position ||
                                      entry.position,
                                    player?.new_team ||
                                      player?.old_club ||
                                      entry.team,
                                  ]
                                    .filter(Boolean)
                                    .join(" · ") || "Context unavailable"}
                                </p>
                              </th>
                            );
                          })}
                        </tr>
                      </thead>
                      <tbody>
                        {COMPARISON_METRICS.map((metric) => (
                          <tr
                            key={metric.key}
                            className="border-b border-[var(--card-border)] last:border-0"
                          >
                            <th className="px-4 py-3 text-xs font-medium text-slate-400">
                              {metric.label}
                            </th>
                            {selectedEntries.map((entry) => (
                              <td
                                key={entry.id}
                                className="px-4 py-3 font-medium tabular-nums text-slate-200"
                              >
                                {formatValue(
                                  comparisonPlayers[entry.id]?.[metric.key],
                                  metric.decimals,
                                )}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="border-t border-[var(--card-border)] px-4 py-3 text-[11px] leading-relaxed text-slate-500">
                    Data context: previous-season totals and per-90 statistics
                    from each player profile. Compare minutes before trusting
                    rate statistics from small samples.
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}

function WorkflowStep({
  number,
  icon,
  title,
  description,
}: {
  number: string;
  icon: React.ReactNode;
  title: string;
  description: string;
}) {
  return (
    <div className="flex items-start gap-3 rounded-xl border border-[var(--card-border)] bg-[var(--card)] p-4">
      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-500/10 text-blue-400">
        {icon}
      </div>
      <div>
        <p className="text-sm font-semibold text-slate-200">
          <span className="mr-1.5 text-blue-400">{number}.</span>
          {title}
        </p>
        <p className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
          {description}
        </p>
      </div>
    </div>
  );
}
