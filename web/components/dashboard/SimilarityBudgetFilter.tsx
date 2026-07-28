"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useLanguage } from "@/components/i18n";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { formatMarketValueDual } from "@/lib/currency";
import type {
  BudgetCurrency,
  SimilarityBudgetFilter as BudgetFilterResult,
  SimilarityBudgetQuery,
} from "@/lib/types";

interface SimilarityBudgetFilterProps {
  active?: BudgetFilterResult;
  loading?: boolean;
  onApply: (budget: SimilarityBudgetQuery) => void;
  onClear: () => void;
}

export function SimilarityBudgetFilter({
  active,
  loading = false,
  onApply,
  onClear,
}: SimilarityBudgetFilterProps) {
  const { language, translate } = useLanguage();
  const [amount, setAmount] = useState("");
  const [currency, setCurrency] = useState<BudgetCurrency>("THB");
  const [hasError, setHasError] = useState(false);

  const apply = () => {
    const numeric = Number(amount);
    if (!Number.isFinite(numeric) || numeric <= 0) {
      setHasError(true);
      return;
    }
    setHasError(false);
    onApply({ amount: numeric, currency });
  };

  const clear = () => {
    setAmount("");
    setHasError(false);
    onClear();
  };

  return (
    <div className="rounded-lg border border-blue-500/20 bg-blue-500/[0.04] p-3">
      <div className="flex flex-col gap-3 xl:flex-row xl:items-end">
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-slate-200">
            {translate({
              th: "ค้นหาผู้เล่นสไตล์ใกล้เคียงภายในงบ",
              en: "Find similar players within budget",
            })}
          </p>
          <p className="mt-1 text-[10px] leading-4 text-slate-500">
            {translate({
              th: "กรองด้วยเพดานมูลค่าประเมิน ไม่ใช่ราคาขายจริง ค่าเหนื่อย หรือค่าใช้จ่ายรวมในการย้ายทีม",
              en: "Filters by estimated market value, not the asking price, wages, or total transfer cost.",
            })}
          </p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="number"
            min="1"
            step={currency === "THB" ? "100000" : "10000"}
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                apply();
              }
            }}
            placeholder={currency === "THB"
              ? translate({ th: "เช่น 20,000,000", en: "e.g. 20,000,000" })
              : translate({ th: "เช่น 500,000", en: "e.g. 500,000" })}
            aria-label={translate({ th: "งบประมาณสูงสุด", en: "Maximum budget" })}
            className="h-9 w-full rounded-md border border-[var(--card-border)] bg-[#0c0f1a] px-3 text-sm text-slate-200 outline-none placeholder:text-slate-600 focus:border-blue-500/60 sm:w-48"
          />
          <Select
            value={currency}
            onValueChange={(value) => setCurrency(value as BudgetCurrency)}
          >
            <SelectTrigger className="h-9 w-full sm:w-28">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="THB">{translate({ th: "บาท (THB)", en: "Baht (THB)" })}</SelectItem>
              <SelectItem value="EUR">{translate({ th: "ยูโร (EUR)", en: "Euro (EUR)" })}</SelectItem>
            </SelectContent>
          </Select>
          <Button type="button" size="sm" onClick={apply} disabled={loading}>
            {loading
              ? translate({ th: "กำลังค้นหา…", en: "Searching…" })
              : translate({ th: "ใช้งบนี้", en: "Apply budget" })}
          </Button>
          {active?.active && (
            <Button type="button" size="sm" variant="ghost" onClick={clear} disabled={loading}>
              {translate({ th: "ล้างงบ", en: "Clear budget" })}
            </Button>
          )}
        </div>
      </div>

      {hasError && (
        <p className="mt-2 text-[11px] text-red-300">
          {translate({
            th: "กรุณากรอกงบประมาณที่มากกว่า 0",
            en: "Enter a budget greater than 0.",
          })}
        </p>
      )}

      {active?.active && active.max_market_value_eur != null && (
        <div className="mt-3 rounded-md border border-emerald-500/20 bg-emerald-500/[0.05] px-3 py-2 text-[11px] leading-5 text-slate-400">
          <span className="font-semibold text-emerald-300">
            {translate({ th: "เพดาน", en: "Maximum" })}{" "}
            {formatMarketValueDual(active.max_market_value_eur, undefined, language)}
          </span>
          {" · "}
          {translate({
            th: `พบผู้เล่นที่มีราคาประเมินไม่เกินงบ ${active.eligible_candidate_count.toLocaleString("th-TH")} คน`,
            en: `${active.eligible_candidate_count.toLocaleString("en-US")} players have an estimated value within budget`,
          })}
          {" · "}
          {translate({
            th: `ตัดผู้เล่นเกินงบ ${active.excluded_over_budget_count.toLocaleString("th-TH")} คน`,
            en: `${active.excluded_over_budget_count.toLocaleString("en-US")} over-budget players excluded`,
          })}
          {" · "}
          {translate({
            th: `ไม่รวม ${active.excluded_missing_value_count.toLocaleString("th-TH")} คนที่ไม่มีข้อมูลราคา`,
            en: `${active.excluded_missing_value_count.toLocaleString("en-US")} players without value data excluded`,
          })}
          <span className="block text-[10px] text-slate-500">
            {language === "th"
              ? `ใช้อัตราแสดงผลคงที่ €1 = ฿${active.eur_to_thb}; คะแนน Similarity และลำดับภายในกลุ่มที่ผ่านงบไม่ได้ถูกปรับด้วยราคา`
              : `Uses a fixed display rate of €1 = ฿${active.eur_to_thb}; price does not alter similarity scores or ranking within the eligible group.`}
          </span>
        </div>
      )}
    </div>
  );
}
