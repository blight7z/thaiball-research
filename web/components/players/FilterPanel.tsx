"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { LeagueTeamPicker } from "@/components/players/LeagueTeamPicker";
import { useLanguage } from "@/components/i18n";
import { ALL_POSITIONS } from "@/lib/positions";
import { useState } from "react";
import { ChevronDown, ChevronUp, SlidersHorizontal, ArrowUpDown, ArrowUp, ArrowDown } from "lucide-react";

const POSITIONS = ALL_POSITIONS;
const FOOT_OPTIONS = ["Left", "Right"];
const QUOTA_OPTIONS = ["thai", "asean", "foreign"];
const SORT_OPTIONS = ["", "age", "market_value"] as const;

const EUR_TO_THB = 38;

interface FilterPanelProps {
  filters: Record<string, string | number | undefined>;
  onChange: (key: string, value: string | number | undefined) => void;
  onReset: () => void;
  hasActiveFilters: boolean;
}

export function FilterPanel({ filters, onChange, onReset, hasActiveFilters }: FilterPanelProps) {
  const { language, translate } = useLanguage();
  const [open, setOpen] = useState(true);

  // Market value THB helper
  const marketValueEur = filters.market_value_max ? Number(filters.market_value_max) : undefined;
  const marketValueThb = marketValueEur ? Math.round(marketValueEur * EUR_TO_THB) : undefined;

  // Sort direction state
  const currentSort = (filters.sort as string) || "";
  const currentSortDir = (filters.sort_dir as string) || "";

  const toggleSortDir = () => {
    if (!currentSort) return;
    const next = currentSortDir === "asc" ? "desc" : "asc";
    onChange("sort_dir", next);
  };

  return (
    <Card className="border-[var(--card-border)] bg-[var(--card)]">
      <CardHeader className="pb-2 cursor-pointer select-none" onClick={() => setOpen(!open)}>
        <CardTitle className="text-sm font-medium text-slate-300 flex items-center justify-between">
          <span className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4" />
            {translate({ th: "ตัวกรองขั้นสูง", en: "Advanced Filters" })}
            {hasActiveFilters && <span className="h-2 w-2 rounded-full bg-blue-400" />}
          </span>
          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </CardTitle>
      </CardHeader>
      {open && (
        <CardContent className="space-y-4 pt-0">
          {/* Position (multi-select via checkboxes as chips) */}
          <Field label={translate({ th: "ตำแหน่ง", en: "Position" })}>
            <div className="flex flex-wrap gap-1.5">
              {POSITIONS.map((pos) => {
                const isActive = (filters.position as string || "")
                  .split(",")
                  .some((p: string) => p.trim() === pos);
                return (
                  <button
                    key={pos}
                    onClick={() => {
                      const current = ((filters.position as string) || "")
                        .split(",")
                        .filter(Boolean)
                        .map((s: string) => s.trim());
                      const next = isActive
                        ? current.filter((p: string) => p !== pos).join(",")
                        : [...current, pos].join(",");
                      onChange("position", next || undefined);
                    }}
                    className={`px-2.5 py-1 rounded-md text-xs border transition-colors ${
                      isActive
                        ? "bg-blue-600/20 border-blue-500/40 text-blue-300"
                        : "border-[var(--card-border)] text-slate-400 hover:border-slate-500"
                    }`}
                  >
                    {pos}
                  </button>
                );
              })}
            </div>
          </Field>

          {/* Row: Foot + Quota */}
          <div className="grid grid-cols-2 gap-3">
            <Field label={translate({ th: "เท้าถนัด", en: "Preferred Foot" })}>
              <Select value={filters.preferred_foot as string || "_"} onValueChange={(v) => onChange("preferred_foot", v === "_" ? undefined : v)}>
                <SelectTrigger className="h-8 text-xs">
                  <SelectValue placeholder={translate({ th: "ทั้งหมด", en: "Any" })} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="_">{translate({ th: "ทั้งหมด", en: "Any" })}</SelectItem>
                  {FOOT_OPTIONS.map((f) => (
                    <SelectItem key={f} value={f}>
                      {language === "th" ? (f === "Left" ? "ซ้าย" : "ขวา") : f}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label={translate({ th: "โควตา", en: "Quota" })}>
              <Select value={filters.quota_status as string || "_"} onValueChange={(v) => onChange("quota_status", v === "_" ? undefined : v)}>
                <SelectTrigger className="h-8 text-xs">
                  <SelectValue placeholder={translate({ th: "ทั้งหมด", en: "Any" })} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="_">{translate({ th: "ทั้งหมด", en: "Any" })}</SelectItem>
                  {QUOTA_OPTIONS.map((q) => (
                    <SelectItem key={q} value={q}>
                      {language === "th"
                        ? q === "thai"
                          ? "ไทย"
                          : q === "asean"
                            ? "อาเซียน"
                            : "ต่างชาติ"
                        : q.charAt(0).toUpperCase() + q.slice(1)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
          </div>

          {/* Age range */}
          <Field label={`${translate({ th: "อายุ", en: "Age" })}${filters.age_min ? `: ${filters.age_min}` : ""}${filters.age_max ? `–${filters.age_max}` : ""}`}>
            <div className="flex items-center gap-2">
              <input
                type="number"
                min={14}
                max={50}
                placeholder={translate({ th: "ต่ำสุด", en: "Min" })}
                value={filters.age_min ?? ""}
                onChange={(e) => onChange("age_min", e.target.value ? Number(e.target.value) : undefined)}
                className="w-20 bg-[#1e293b] border border-[#1e293b] rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500/50"
              />
              <span className="text-slate-500 text-xs">–</span>
              <input
                type="number"
                min={14}
                max={50}
                placeholder={translate({ th: "สูงสุด", en: "Max" })}
                value={filters.age_max ?? ""}
                onChange={(e) => onChange("age_max", e.target.value ? Number(e.target.value) : undefined)}
                className="w-20 bg-[#1e293b] border border-[#1e293b] rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500/50"
              />
            </div>
          </Field>

          {/* Market value max — show THB conversion */}
          <Field label={translate({ th: "มูลค่าตลาดสูงสุด", en: "Max Market Value" })}>
            <input
              type="number"
              min={0}
              step={10000}
              placeholder={translate({ th: "เช่น 500000 (EUR)", en: "e.g. 500000 (EUR)" })}
              value={filters.market_value_max ?? ""}
              onChange={(e) => onChange("market_value_max", e.target.value ? Number(e.target.value) : undefined)}
              className="w-full bg-[#1e293b] border border-[#1e293b] rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500/50"
            />
            {marketValueThb != null && (
              <p className="text-[10px] text-slate-500 mt-0.5">
                ≈ ฿{marketValueThb.toLocaleString(language === "th" ? "th-TH" : "en-US")}{" "}
                {translate({
                  th: `(อัตราแสดงผล €1 ≈ ฿${EUR_TO_THB})`,
                  en: `THB (display rate: €1 ≈ ฿${EUR_TO_THB})`,
                })}
              </p>
            )}
          </Field>

          {/* Nationality / current league */}
          <Field label={translate({ th: "สัญชาติ", en: "Nationality" })}>
            <input
              type="text"
              placeholder={translate({ th: "เช่น Thailand", en: "e.g. Thailand" })}
              value={filters.nationality ?? ""}
              onChange={(e) => onChange("nationality", e.target.value || undefined)}
              className="w-full bg-[#1e293b] border border-[#1e293b] rounded px-2 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500/50"
            />
          </Field>

          {/* Filter by team — show only players from this team */}
          <LeagueTeamPicker
            league={filters.league as string | undefined}
            team={filters.new_team as string | undefined}
            onLeagueChange={(value) => onChange("league", value)}
            onTeamChange={(value) => onChange("new_team", value)}
            leagueLabel={translate({ th: "ลีกปัจจุบัน", en: "Current League" })}
            teamLabel={translate({ th: "กรองตามทีม", en: "Filter by Team" })}
          />

          {/* Sort + direction toggle */}
          <div className="space-y-1.5">
            <label className="text-xs text-slate-400 font-medium">
              {translate({ th: "เรียงตาม", en: "Sort by" })}
            </label>
            <div className="flex items-center gap-2">
              <Select
                value={currentSort || "_"}
                onValueChange={(v) => {
                  const val = v === "_" ? undefined : v;
                  onChange("sort", val);
                  if (!val) {
                    onChange("sort_dir", undefined);
                  } else if (!currentSortDir) {
                    // Set default direction when first selecting a sort
                    onChange("sort_dir", val === "age" ? "asc" : "desc");
                  }
                }}
              >
                <SelectTrigger aria-label={translate({ th: "เรียงตาม", en: "Sort by" })} className="h-8 text-xs flex-1">
                  <SelectValue placeholder={translate({ th: "ค่าเริ่มต้น", en: "Default" })} />
                </SelectTrigger>
                <SelectContent>
                  {SORT_OPTIONS.map((s) => (
                    <SelectItem key={s || "_"} value={s || "_"}>
                      {s === ""
                        ? translate({ th: "ค่าเริ่มต้น", en: "Default" })
                        : s === "age"
                          ? translate({ th: "อายุ", en: "Age" })
                          : translate({ th: "มูลค่าตลาด", en: "Market Value" })}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>

              {/* Asc/Desc toggle button */}
              <button
                onClick={toggleSortDir}
                disabled={!currentSort}
                className={`h-8 w-8 flex items-center justify-center rounded-md border transition-colors shrink-0 ${
                  currentSort
                    ? "border-blue-500/40 bg-blue-600/15 text-blue-300 hover:bg-blue-600/25"
                    : "border-[var(--card-border)] text-slate-600 cursor-not-allowed"
                }`}
                title={currentSortDir === "asc"
                  ? translate({ th: "น้อยไปมาก (คลิกเพื่อสลับ)", en: "Ascending (click to switch)" })
                  : translate({ th: "มากไปน้อย (คลิกเพื่อสลับ)", en: "Descending (click to switch)" })}
              >
                {!currentSort ? (
                  <ArrowUpDown className="h-3.5 w-3.5" />
                ) : currentSortDir === "asc" ? (
                  <ArrowUp className="h-3.5 w-3.5" />
                ) : (
                  <ArrowDown className="h-3.5 w-3.5" />
                )}
              </button>
            </div>
            {currentSort && (
              <p className="text-[10px] text-slate-500">
                {currentSortDir === "asc"
                  ? translate({ th: "↑ น้อยไปมาก", en: "↑ Low to High" })
                  : translate({ th: "↓ มากไปน้อย", en: "↓ High to Low" })}
              </p>
            )}
          </div>

          {/* Reset */}
          {hasActiveFilters && (
            <button
              onClick={onReset}
              className="text-xs text-red-400 hover:text-red-300 transition-colors"
            >
              {translate({ th: "ล้างตัวกรองทั้งหมด", en: "Clear all filters" })}
            </button>
          )}
        </CardContent>
      )}
    </Card>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <label className="text-xs text-slate-400 font-medium">{label}</label>
      {children}
    </div>
  );
}
