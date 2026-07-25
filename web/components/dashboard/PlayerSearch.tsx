"use client";

import * as React from "react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Command, CommandInput, CommandList, CommandEmpty, CommandGroup, CommandItem } from "@/components/ui/command";
import { Button } from "@/components/ui/button";
import { Check, ChevronsUpDown, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { searchPlayers } from "@/lib/api";
import { normalizePosition } from "@/lib/positions";
import type { Player } from "@/lib/types";

export function PlayerSearch({
  value,
  onChange,
}: {
  value: string | null;
  onChange: (id: string, player: Player) => void;
}) {
  const [open, setOpen] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const [results, setResults] = React.useState<Player[]>([]);
  const [selectedName, setSelectedName] = React.useState<string | null>(null);
  const debounceRef = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  React.useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    if (!query.trim()) {
      // Load a default list when opened empty.
      debounceRef.current = setTimeout(async () => {
        try {
          const r = await searchPlayers(undefined, undefined, 30);
          setResults(r);
        } catch {
          setResults([]);
        }
      }, 200);
      return;
    }
    debounceRef.current = setTimeout(async () => {
      try {
        const r = await searchPlayers(query, undefined, 30);
        setResults(r);
      } catch {
        setResults([]);
      }
    }, 250);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [query]);

  return (
    <div className="space-y-1.5">
      <label className="text-xs font-semibold uppercase tracking-wide text-[var(--muted-foreground)]">
        Search Player
      </label>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <Button
            variant="outline"
            role="combobox"
            aria-expanded={open}
            className="w-full justify-between font-normal"
          >
            {selectedName ? (
              <span className="flex items-center gap-2">
                <Search className="h-3.5 w-3.5 opacity-50" />
                {selectedName}
              </span>
            ) : (
              <span className="flex items-center gap-2 text-[var(--muted-foreground)]">
                <Search className="h-3.5 w-3.5" />
                Search player...
              </span>
            )}
            <ChevronsUpDown className="h-4 w-4 shrink-0 opacity-50" />
          </Button>
        </PopoverTrigger>
        <PopoverContent className="w-[var(--radix-popover-trigger-width)] p-0" align="start">
          <Command shouldFilter={false}>
            <CommandInput placeholder="Type a name..." value={query} onValueChange={setQuery} />
            <CommandList>
              <CommandEmpty>No players found.</CommandEmpty>
              <CommandGroup>
                {results.map((p) => (
                  <CommandItem
                    key={p.id}
                    value={p.id}
                    onSelect={() => {
                      onChange(p.id, p);
                      setSelectedName(`${p.name}${p.position ? ` (${normalizePosition(p.position)})` : ""}`);
                      setOpen(false);
                    }}
                  >
                    <Check
                      className={cn("mr-2 h-4 w-4", value === p.id ? "opacity-100" : "opacity-0")}
                    />
                    <span className="flex-1">{p.name}</span>
                    <span className="text-xs text-[var(--muted-foreground)]">
                      {normalizePosition(p.position)} · {p.nationality}
                    </span>
                  </CommandItem>
                ))}
              </CommandGroup>
            </CommandList>
          </Command>
        </PopoverContent>
      </Popover>
    </div>
  );
}
