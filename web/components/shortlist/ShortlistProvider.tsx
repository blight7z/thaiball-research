"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export const SHORTLIST_STORAGE_KEY = "ai-scout-shortlist-v1";

export type ShortlistStatus =
  | "discovered"
  | "review"
  | "shortlisted"
  | "rejected";

export interface ShortlistCandidate {
  id: string;
  name: string;
  position?: string | null;
  position_code?: string | null;
  age?: number | null;
  nationality?: string | null;
  new_team?: string | null;
  current_team?: string | null;
  old_club?: string | null;
  team?: string | null;
  new_league?: string | null;
  old_league?: string | null;
  league?: string | null;
  market_value_eur?: number | null;
  market_value_text?: string | null;
  before_minutes?: number | null;
  minutes?: number | null;
}

export interface ShortlistEntry {
  id: string;
  name: string;
  position: string | null;
  age: number | null;
  nationality: string | null;
  team: string | null;
  league: string | null;
  marketValue: string | null;
  marketValueEur: number | null;
  minutes: number | null;
  status: ShortlistStatus;
  note: string;
  addedAt: string;
}

interface ShortlistContextValue {
  entries: ShortlistEntry[];
  count: number;
  hydrated: boolean;
  addPlayer: (player: ShortlistCandidate) => void;
  removePlayer: (playerId: string) => void;
  updateEntry: (
    playerId: string,
    patch: Partial<Pick<ShortlistEntry, "status" | "note">>,
  ) => void;
  isSaved: (playerId: string) => boolean;
}

const ShortlistContext = createContext<ShortlistContextValue | null>(null);

const VALID_STATUSES: ShortlistStatus[] = [
  "discovered",
  "review",
  "shortlisted",
  "rejected",
];

function isNullableString(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isNullableNumber(value: unknown): value is number | null {
  return value === null || (typeof value === "number" && Number.isFinite(value));
}

function normalizeStoredEntry(value: unknown): ShortlistEntry | null {
  if (!value || typeof value !== "object") return null;

  const entry = value as Record<string, unknown>;
  if (typeof entry.id !== "string" || typeof entry.name !== "string") return null;

  const status = VALID_STATUSES.includes(entry.status as ShortlistStatus)
    ? (entry.status as ShortlistStatus)
    : "discovered";

  return {
    id: entry.id,
    name: entry.name,
    position: isNullableString(entry.position) ? entry.position : null,
    age: isNullableNumber(entry.age) ? entry.age : null,
    nationality: isNullableString(entry.nationality) ? entry.nationality : null,
    team: isNullableString(entry.team) ? entry.team : null,
    league: isNullableString(entry.league) ? entry.league : null,
    marketValue: isNullableString(entry.marketValue) ? entry.marketValue : null,
    marketValueEur: isNullableNumber(entry.marketValueEur) ? entry.marketValueEur : null,
    minutes: isNullableNumber(entry.minutes) ? entry.minutes : null,
    status,
    note: typeof entry.note === "string" ? entry.note : "",
    addedAt:
      typeof entry.addedAt === "string"
        ? entry.addedAt
        : new Date().toISOString(),
  };
}

function toShortlistEntry(player: ShortlistCandidate): ShortlistEntry {
  return {
    id: player.id,
    name: player.name,
    position: player.position_code || player.position || null,
    age: player.age ?? null,
    nationality: player.nationality ?? null,
    team:
      player.new_team ||
      player.current_team ||
      player.team ||
      player.old_club ||
      null,
    league: player.new_league || player.league || player.old_league || null,
    marketValue: player.market_value_text ?? null,
    marketValueEur: player.market_value_eur ?? null,
    minutes: player.before_minutes ?? player.minutes ?? null,
    status: "discovered",
    note: "",
    addedAt: new Date().toISOString(),
  };
}

export function ShortlistProvider({ children }: { children: ReactNode }) {
  const [entries, setEntries] = useState<ShortlistEntry[]>([]);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    const loadStoredEntries = window.setTimeout(() => {
      try {
        const raw = window.localStorage.getItem(SHORTLIST_STORAGE_KEY);
        const parsed: unknown = raw ? JSON.parse(raw) : [];
        const normalized = Array.isArray(parsed)
          ? parsed
              .map(normalizeStoredEntry)
              .filter((entry): entry is ShortlistEntry => entry !== null)
          : [];
        setEntries(normalized);
      } catch {
        setEntries([]);
      } finally {
        setHydrated(true);
      }
    }, 0);

    return () => window.clearTimeout(loadStoredEntries);
  }, []);

  useEffect(() => {
    if (!hydrated) return;

    try {
      window.localStorage.setItem(
        SHORTLIST_STORAGE_KEY,
        JSON.stringify(entries),
      );
    } catch {
      // The shortlist remains usable for this session if storage is unavailable.
    }
  }, [entries, hydrated]);

  useEffect(() => {
    const syncAcrossTabs = (event: StorageEvent) => {
      if (event.key !== SHORTLIST_STORAGE_KEY) return;

      try {
        const parsed: unknown = event.newValue ? JSON.parse(event.newValue) : [];
        const normalized = Array.isArray(parsed)
          ? parsed
              .map(normalizeStoredEntry)
              .filter((entry): entry is ShortlistEntry => entry !== null)
          : [];
        setEntries(normalized);
      } catch {
        // Ignore malformed data written by another tab.
      }
    };

    window.addEventListener("storage", syncAcrossTabs);
    return () => window.removeEventListener("storage", syncAcrossTabs);
  }, []);

  const addPlayer = useCallback((player: ShortlistCandidate) => {
    setEntries((current) => {
      if (current.some((entry) => entry.id === player.id)) return current;
      return [...current, toShortlistEntry(player)];
    });
  }, []);

  const removePlayer = useCallback((playerId: string) => {
    setEntries((current) =>
      current.filter((entry) => entry.id !== playerId),
    );
  }, []);

  const updateEntry = useCallback(
    (
      playerId: string,
      patch: Partial<Pick<ShortlistEntry, "status" | "note">>,
    ) => {
      setEntries((current) =>
        current.map((entry) =>
          entry.id === playerId ? { ...entry, ...patch } : entry,
        ),
      );
    },
    [],
  );

  const savedIds = useMemo(
    () => new Set(entries.map((entry) => entry.id)),
    [entries],
  );

  const value = useMemo<ShortlistContextValue>(
    () => ({
      entries,
      count: entries.length,
      hydrated,
      addPlayer,
      removePlayer,
      updateEntry,
      isSaved: (playerId: string) => savedIds.has(playerId),
    }),
    [
      entries,
      hydrated,
      addPlayer,
      removePlayer,
      updateEntry,
      savedIds,
    ],
  );

  return (
    <ShortlistContext.Provider value={value}>
      {children}
    </ShortlistContext.Provider>
  );
}

export function useShortlist() {
  const context = useContext(ShortlistContext);
  if (!context) {
    throw new Error("useShortlist must be used inside ShortlistProvider.");
  }
  return context;
}
