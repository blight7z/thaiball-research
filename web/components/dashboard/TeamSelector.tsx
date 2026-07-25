"use client";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { Team } from "@/lib/types";

export function TeamSelector({
  teams,
  value,
  onChange,
}: {
  teams: Team[];
  value: string;
  onChange: (id: string) => void;
}) {
  const selected = teams.find((t) => t.id === value);
  return (
    <div className="space-y-1.5">
      <label className="text-xs font-semibold uppercase tracking-wide text-[var(--muted-foreground)]">
        Target Team
      </label>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger>
          <span className="flex items-center gap-2">
            {selected?.color && (
              <span className="h-3 w-3 rounded-full border border-white/20" style={{ background: selected.color }} />
            )}
            <SelectValue placeholder="Select a team" />
          </span>
        </SelectTrigger>
        <SelectContent>
          {teams.map((t) => (
            <SelectItem key={t.id} value={t.id}>
              <span className="flex items-center gap-2">
                <span className="h-3 w-3 rounded-full border border-white/20" style={{ background: t.color || "#334155" }} />
                {t.name}
              </span>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
