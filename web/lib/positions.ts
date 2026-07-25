/**
 * Canonical position normalizer — mirrors api/core/positions.py.
 *
 * Use `normalizePosition()` wherever a position is displayed in the UI.
 * The backend also sends `position_code` in API responses, so most
 * components can just read that field directly. This function is kept
 * as a fallback for places that only have the raw string.
 */

const MAP: Record<string, string> = {
  // Strikers / forwards
  striker: "ST",
  forward: "ST",
  "centre-forward": "ST",
  "centre forward": "ST",
  "center-forward": "ST",
  "center forward": "ST",
  st: "ST",
  // Second strikers
  "second striker": "SS",
  ss: "SS",
  // Left side
  "left winger": "LW",
  "left midfielder": "LW",
  lw: "LW",
  "left midfield": "LW",
  // Right side
  "right winger": "RW",
  "right midfielder": "RW",
  rw: "RW",
  "right midfield": "RW",
  // Attacking midfielders
  "attacking midfielder": "AM",
  "attacking midfield": "AM",
  midfielder: "AM",
  amf: "AM",
  am: "AM",
  "attacking mid": "AM",
  // Central midfielders
  "central midfielder": "CM",
  "central mid": "CM",
  cm: "CM",
};

/** Standard short-code positions shown in filter chips. */
export const ALL_POSITIONS = ["ST", "SS", "LW", "RW", "AM", "CM"] as const;

/** Short code → full display label (for tooltips). */
export const POSITION_DISPLAY: Record<string, string> = {
  ST: "Striker",
  SS: "Second Striker",
  LW: "Left Winger",
  RW: "Right Winger",
  AM: "Attacking Midfielder",
  CM: "Central Midfielder",
};

/**
 * Normalize a raw position string to a short code.
 * Unknown positions are returned as-is.
 */
export function normalizePosition(pos?: string | null): string {
  if (!pos) return "—";
  return MAP[pos.toLowerCase().trim()] ?? pos.trim();
}
