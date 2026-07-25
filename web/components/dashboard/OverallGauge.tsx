"use client";

import { cn } from "@/lib/utils";

export function OverallGauge({ score, band }: { score: number; band: string }) {
  const radius = 52;
  const circ = 2 * Math.PI * radius;
  const offset = circ - (score / 100) * circ;

  const colorClass =
    band === "high" ? "stroke-emerald-400" : band === "medium" ? "stroke-amber-400" : "stroke-red-400";
  const textColor =
    band === "high" ? "text-emerald-400" : band === "medium" ? "text-amber-400" : "text-red-400";
  const label =
    band === "high" ? "Premium Target" : band === "medium" ? "Moderate Fit" : "Risky Target";

  return (
    <div className="relative h-36 w-36">
      <svg className="h-full w-full -rotate-90" viewBox="0 0 120 120">
        <circle cx="60" cy="60" r={radius} className="fill-none stroke-[var(--accent)]" strokeWidth="10" />
        <circle
          cx="60"
          cy="60"
          r={radius}
          className={cn("fill-none transition-all duration-700", colorClass)}
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className={cn("text-3xl font-bold tabular-nums", textColor)}>{Math.round(score)}</span>
        <span className="text-[10px] text-[var(--muted-foreground)]">/ 100</span>
        <span className={cn("mt-0.5 text-[10px] font-semibold", textColor)}>{label}</span>
      </div>
    </div>
  );
}
