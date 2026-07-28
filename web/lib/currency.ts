export const EUR_TO_THB = 38;

function compactNumber(value: number, locale: "th" | "en" = "en"): string {
  return new Intl.NumberFormat(locale === "th" ? "th-TH" : "en", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

function compactEuro(value: number, locale: "th" | "en" = "en"): string {
  return new Intl.NumberFormat(locale === "th" ? "th-TH" : "en", {
    style: "currency",
    currency: "EUR",
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

function parseEuroText(value?: string | null): number | null {
  if (!value) return null;
  const match = value.trim().replace(/,/g, "").match(/€?\s*([0-9]+(?:\.[0-9]+)?)\s*([kmb])?/i);
  if (!match) return null;

  const amount = Number(match[1]);
  if (!Number.isFinite(amount)) return null;

  const suffix = match[2]?.toLowerCase();
  const multiplier = suffix === "k"
    ? 1_000
    : suffix === "m"
      ? 1_000_000
      : suffix === "b"
        ? 1_000_000_000
        : 1;

  return amount * multiplier;
}

export function resolveMarketValueEur(
  marketValueEur?: number | null,
  marketValueText?: string | null,
): number | null {
  if (typeof marketValueEur === "number" && Number.isFinite(marketValueEur) && marketValueEur > 0) {
    return marketValueEur;
  }
  return parseEuroText(marketValueText);
}

export function formatMarketValueDual(
  marketValueEur?: number | null,
  marketValueText?: string | null,
  language: "th" | "en" = "en",
): string {
  const eur = resolveMarketValueEur(marketValueEur, marketValueText);
  if (eur == null) return marketValueText || (language === "th" ? "ไม่มีข้อมูล" : "Unavailable");

  const euroLabel = marketValueText || compactEuro(eur, language);
  const bahtLabel = `฿${compactNumber(eur * EUR_TO_THB, language)}`;
  return `${euroLabel} · ≈${bahtLabel}`;
}

export const MARKET_VALUE_RATE_NOTE = `Approximate display rate: €1 = ฿${EUR_TO_THB}`;

export function marketValueRateNote(language: "th" | "en"): string {
  return language === "th"
    ? `อัตราโดยประมาณสำหรับการแสดงผล: €1 = ฿${EUR_TO_THB}`
    : MARKET_VALUE_RATE_NOTE;
}
