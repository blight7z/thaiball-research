"use client";

import { useEffect, useId, useMemo, useState } from "react";
import { Check, ChevronsUpDown } from "lucide-react";

import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { getPlayerLeagues, getPlayerTeamOptions, type PlayerTeamOption } from "@/lib/api";
import { useLanguage } from "@/components/i18n";
import { cn } from "@/lib/utils";

interface LeagueTeamPickerProps {
  league?: string;
  team?: string;
  onLeagueChange: (league: string | undefined) => void;
  onTeamChange: (team: string | undefined) => void;
  leagueLabel?: string;
  teamLabel?: string;
  allowAllLeagues?: boolean;
}

export function LeagueTeamPicker({
  league,
  team,
  onLeagueChange,
  onTeamChange,
  leagueLabel,
  teamLabel,
  allowAllLeagues = true,
}: LeagueTeamPickerProps) {
  const { translate } = useLanguage();
  const resolvedLeagueLabel = leagueLabel ?? translate({ th: "ลีกปัจจุบัน", en: "Current League" });
  const resolvedTeamLabel = teamLabel ?? translate({ th: "กรองตามทีม", en: "Filter by Team" });
  const [leagues, setLeagues] = useState<{ name: string; count: number }[]>([]);
  const [teamOptions, setTeamOptions] = useState<PlayerTeamOption[]>([]);
  const [teamOpen, setTeamOpen] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const teamListId = useId();

  useEffect(() => {
    let active = true;

    Promise.all([getPlayerLeagues(), getPlayerTeamOptions()])
      .then(([leagueRows, teamRows]) => {
        if (!active) return;
        setLeagues(leagueRows);
        setTeamOptions(teamRows);
        setLoadError(false);
      })
      .catch(() => {
        if (!active) return;
        setLeagues([]);
        setTeamOptions([]);
        setLoadError(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const teamsInLeague = useMemo(
    () => teamOptions.filter((option) => option.league === league),
    [league, teamOptions],
  );

  const handleLeagueChange = (value: string) => {
    const nextLeague = value === "_all" ? undefined : value;
    setTeamOpen(false);
    onTeamChange(undefined);
    onLeagueChange(nextLeague);
  };

  return (
    <div className="space-y-3">
      <PickerField label={resolvedLeagueLabel}>
        <Select
          value={league || (allowAllLeagues ? "_all" : undefined)}
          onValueChange={handleLeagueChange}
          disabled={loading}
        >
          <SelectTrigger
            aria-label={resolvedLeagueLabel}
            className="h-9 text-xs bg-[#1e293b]/50 border-[var(--card-border)]"
          >
            <SelectValue
              placeholder={
                loading
                  ? translate({ th: "กำลังโหลดลีก…", en: "Loading leagues…" })
                  : translate({ th: "เลือกลีก…", en: "Select a league…" })
              }
            />
          </SelectTrigger>
          <SelectContent>
            {allowAllLeagues && (
              <SelectItem value="_all">{translate({ th: "ทุกลีก", en: "All leagues" })}</SelectItem>
            )}
            {leagues.map((option) => (
              <SelectItem key={option.name} value={option.name}>
                {option.name} ({option.count})
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </PickerField>

      <PickerField label={resolvedTeamLabel}>
        <Popover open={teamOpen} onOpenChange={setTeamOpen}>
          <PopoverTrigger asChild>
            <button
              type="button"
              role="combobox"
              aria-expanded={teamOpen}
              aria-controls={teamListId}
              aria-label={resolvedTeamLabel}
              disabled={loading || !league}
              className={cn(
                "flex h-9 w-full items-center justify-between rounded-md border border-[var(--card-border)] bg-[#1e293b]/50 px-3 text-left text-xs outline-none transition-colors",
                "focus:border-blue-500/50 focus:ring-1 focus:ring-blue-500/30",
                !team ? "text-slate-500" : "text-slate-200",
                (loading || !league) && "cursor-not-allowed opacity-50",
              )}
            >
              <span className="truncate">
                {team || (league
                  ? translate({ th: "พิมพ์หรือเลือกทีม…", en: "Type or select a team…" })
                  : translate({ th: "เลือกลีกก่อน", en: "Select a league first" }))}
              </span>
              <ChevronsUpDown className="ml-2 h-3.5 w-3.5 shrink-0 text-slate-500" />
            </button>
          </PopoverTrigger>
          <PopoverContent align="start" className="w-[var(--radix-popover-trigger-width)] p-0">
            <Command>
              <CommandInput placeholder={translate({ th: "พิมพ์ชื่อทีม…", en: "Type a team name…" })} />
              <CommandList id={teamListId}>
                <CommandEmpty>
                  {translate({ th: "ไม่พบทีมในลีกนี้", en: "No team found in this league." })}
                </CommandEmpty>
                <CommandGroup>
                  <CommandItem
                    value="all teams"
                    onSelect={() => {
                      onTeamChange(undefined);
                      setTeamOpen(false);
                    }}
                  >
                    <Check className={cn("mr-2 h-3.5 w-3.5", !team ? "opacity-100" : "opacity-0")} />
                    {translate({ th: "ทุกทีมในลีกนี้", en: "All teams in this league" })}
                  </CommandItem>
                  {teamsInLeague.map((option) => (
                    <CommandItem
                      key={`${option.league}:${option.name}`}
                      value={option.name}
                      onSelect={() => {
                        onTeamChange(option.name);
                        setTeamOpen(false);
                      }}
                    >
                      <Check className={cn("mr-2 h-3.5 w-3.5", team === option.name ? "opacity-100" : "opacity-0")} />
                      <span className="min-w-0 flex-1 truncate">{option.name}</span>
                      <span className="ml-2 text-[10px] tabular-nums text-slate-500">{option.count}</span>
                    </CommandItem>
                  ))}
                </CommandGroup>
              </CommandList>
            </Command>
          </PopoverContent>
        </Popover>
      </PickerField>

      {loadError && (
        <p className="text-[10px] text-amber-300">
          {translate({
            th: "ไม่สามารถโหลดตัวเลือกลีกและทีมได้",
            en: "League and team options could not be loaded.",
          })}
        </p>
      )}
    </div>
  );
}

function PickerField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <label className="text-xs font-medium text-slate-400">{label}</label>
      {children}
    </div>
  );
}
