import type {
  ChatGenerationMode,
  CompatibilityScore,
  Player,
  RagSource,
  SimilarityBudgetQuery,
  SimilarityReport,
  Team,
} from "@/lib/types";

// Production uses the same-origin Next.js proxy so the backend address can be
// supplied at runtime instead of being frozen into the browser bundle.
const API = (process.env.NEXT_PUBLIC_API_URL || "/api/backend").replace(/\/$/, "");
// Render Free can take longer than one minute to wake when the frontend and
// backend have both spun down. Keep retrying within a bounded overall window,
// but cap each individual request so one stalled proxy call cannot consume the
// entire wake-up budget.
const API_WAKE_WINDOW_MS = 150_000;
const API_ATTEMPT_TIMEOUT_MS = 30_000;
const WAKE_RETRY_DELAYS_MS = [0, 2_500, 5_000, 10_000, 15_000, 20_000, 25_000, 30_000];
const RETRYABLE_WAKE_STATUSES = new Set([502, 503, 504]);

function waitForRetry(delayMs: number) {
  return new Promise<void>((resolve) => window.setTimeout(resolve, delayMs));
}

async function fetchJSON<T>(path: string, init?: RequestInit): Promise<T> {
  const deadline = Date.now() + API_WAKE_WINDOW_MS;
  const callerSignal = init?.signal;
  let lastWakeError: unknown = null;

  for (let attempt = 0; attempt < WAKE_RETRY_DELAYS_MS.length; attempt += 1) {
    const delayMs = WAKE_RETRY_DELAYS_MS[attempt];
    const remainingBeforeDelay = deadline - Date.now();
    if (remainingBeforeDelay <= 0) break;
    if (delayMs > 0) {
      await waitForRetry(Math.min(delayMs, remainingBeforeDelay));
    }

    if (callerSignal?.aborted) {
      throw new DOMException("Request aborted", "AbortError");
    }

    const remainingMs = deadline - Date.now();
    if (remainingMs <= 0) break;
    const attemptController = new AbortController();
    const abortFromCaller = () => attemptController.abort();
    callerSignal?.addEventListener("abort", abortFromCaller, { once: true });
    const attemptTimeout = window.setTimeout(
      () => attemptController.abort(),
      Math.min(API_ATTEMPT_TIMEOUT_MS, remainingMs),
    );
    const hasAnotherAttempt = attempt < WAKE_RETRY_DELAYS_MS.length - 1;

    try {
      const res = await fetch(`${API}${path}`, {
        headers: { "Content-Type": "application/json" },
        ...init,
        signal: attemptController.signal,
      });
      if (res.ok) return res.json();

      const body = await res.text();
      const responseError = new Error(`API ${res.status}: ${body}`);
      if (
        RETRYABLE_WAKE_STATUSES.has(res.status)
        && hasAnotherAttempt
        && Date.now() < deadline
      ) {
        lastWakeError = responseError;
        continue;
      }
      throw responseError;
    } catch (error) {
      if (callerSignal?.aborted) throw error;
      const retryableNetworkError =
        error instanceof TypeError
        || (error instanceof DOMException && error.name === "AbortError");
      if (retryableNetworkError && hasAnotherAttempt && Date.now() < deadline) {
        lastWakeError = error;
        continue;
      }
      throw error;
    } finally {
      window.clearTimeout(attemptTimeout);
      callerSignal?.removeEventListener("abort", abortFromCaller);
    }
  }

  const suffix = lastWakeError instanceof Error ? ` (${lastWakeError.message})` : "";
  throw new Error(`API remained unavailable after the wake-up window${suffix}`);
}

// ─── Teams ────────────────────────────────────────────────────────────

export async function getTeams() {
  return fetchJSON<Team[]>("/teams");
}

export async function getTeam(id: string, language: "th" | "en" = "th") {
  const params = new URLSearchParams({ summary: "true", language });
  return fetchJSON<Team>(`/teams/${id}?${params}`);
}

export interface TeamPlayer {
  id: string;
  name: string;
  position: string | null;
  position_code?: string | null;
  all_positions: string | null;
  age: number | null;
  nationality: string | null;
  quota_status: string | null;
  preferred_foot: string | null;
  market_value_eur: number | null;
  market_value_text: string | null;
  old_club: string | null;
}

export async function getTeamPlayers(teamId: string) {
  return fetchJSON<TeamPlayer[]>(`/teams/${teamId}/players`);
}

// ─── Players ──────────────────────────────────────────────────────────

export async function searchPlayers(query?: string, position?: string, limit = 20) {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (position) params.set("position", position);
  params.set("limit", String(limit));
  return fetchJSON<Player[]>(`/players?${params}`);
}

export interface AdvancedSearchParams {
  q?: string;
  position?: string;
  nationality?: string;
  quota_status?: string;
  preferred_foot?: string;
  age_min?: number;
  age_max?: number;
  market_value_max?: number;
  league?: string;
  country?: string;
  new_team?: string;
  sort?: string;
  sort_dir?: string;
  page?: number;
  page_size?: number;
}

export interface PlayerSearchRow extends Player {
  goals_per90?: number | null;
}

export async function searchPlayersAdvanced(params: AdvancedSearchParams) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  return fetchJSON<{ total: number; page: number; page_size: number; results: PlayerSearchRow[] }>(
    `/players/search?${sp}`,
  );
}

export async function getPlayerLeagues() {
  return fetchJSON<{ name: string; count: number }[]>("/players/leagues");
}

export interface PlayerTeamOption {
  league: string;
  name: string;
  count: number;
}

export async function getPlayerTeamOptions() {
  return fetchJSON<PlayerTeamOption[]>("/players/team-options");
}

export async function getPlayer(id: string) {
  return fetchJSON<Player>(`/players/${id}`);
}

export async function getScoutingReport(
  playerId: string,
  teamId?: string,
  language: "th" | "en" = "th",
) {
  return fetchJSON<{
    player_id: string;
    team_id: string | null;
    sections: { title: string; content: string }[];
    markdown: string;
    is_mock: boolean;
  }>("/explain/report", {
    method: "POST",
    body: JSON.stringify({ player_id: playerId, team_id: teamId ?? null, language }),
  });
}

// ─── Chat (SSE) ────────────────────────────────────────────────────────

// Keep in sync with CHAT_HISTORY_WINDOW and CHAT_MESSAGE_MAX_CHARS in
// api/schemas.py.
export const CHAT_HISTORY_WINDOW = 12;
export const CHAT_MESSAGE_MAX_CHARS = 4000;

export function streamChat(
  messages: { role: string; content: string }[],
  teamId: string | undefined,
  onSources: (sources: RagSource[], ragVersion?: string) => void,
  onGeneration: (
    mode: ChatGenerationMode,
    model?: string | null,
    fallbackReason?: string | null,
  ) => void,
  onDelta: (text: string) => void,
  onDone: () => void,
  onError: (err: Error) => void,
) {
  const ctrl = new AbortController();
  const recentMessages = messages
    .filter((message) => message.content.trim())
    .slice(-CHAT_HISTORY_WINDOW);
  const run = async () => {
    try {
      // Make Chat follow the same cold-start path as the JSON endpoints. The
      // readiness request is evidence-only and never invokes Gemini itself.
      await fetchJSON<{ status: string }>("/ready", { signal: ctrl.signal });
      const res = await fetch(`${API}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ messages: recentMessages, team_id: teamId }),
        signal: ctrl.signal,
      });
      if (!res.ok || !res.body) throw new Error(`Chat ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";
        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const payload = line.slice(6).trim();
          if (payload === "[DONE]") { onDone(); return; }
          try {
            const {
              delta,
              sources,
              rag_version: ragVersion,
              generation_mode: generationMode,
              generation_model: generationModel,
              fallback_reason: fallbackReason,
            } = JSON.parse(payload);
            if (Array.isArray(sources)) onSources(sources, ragVersion);
            if (generationMode === "gemini" || generationMode === "local_evidence_fallback") {
              onGeneration(generationMode, generationModel, fallbackReason);
            }
            if (delta) onDelta(delta);
          } catch { /* skip malformed */ }
        }
      }
      onDone();
    } catch (error) {
      if (ctrl.signal.aborted) {
        onDone();
        return;
      }
      onError(error instanceof Error ? error : new Error(String(error)));
    }
  };
  void run();
  return ctrl;
}

// ─── Team Compatibility Engine ─────────────────────────────────────

export async function getCompatibilityScore(playerId: string, teamId: string) {
  return fetchJSON<CompatibilityScore>("/compatibility/score", {
    method: "POST",
    body: JSON.stringify({ player_id: playerId, team_id: teamId }),
  });
}

export async function getCompatibilityReport(
  playerId: string,
  teamId: string,
  language: "th" | "en" = "th",
) {
  return fetchJSON<{ markdown: string }>("/compatibility/report", {
    method: "POST",
    body: JSON.stringify({ player_id: playerId, team_id: teamId, language }),
  });
}

export async function getSimilarityReport(
  playerId: string,
  topK = 5,
  teamId?: string,
  budget?: SimilarityBudgetQuery | null,
) {
  const params = new URLSearchParams({ top_k: String(topK) });
  if (teamId) params.set("team_id", teamId);
  if (budget) {
    params.set("max_market_value", String(budget.amount));
    params.set("budget_currency", budget.currency);
  }
  return fetchJSON<SimilarityReport>(`/compatibility/similarity/${playerId}?${params}`);
}
