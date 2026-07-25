"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { OverallGauge } from "./OverallGauge";
import { cn, pct, per90 } from "@/lib/utils";
import type { Prediction } from "@/lib/types";

export function PredictionCards({ prediction }: { prediction: Prediction }) {
  const minutesPct = prediction.minutes_ratio * 100;
  const startsPct = prediction.starts_ratio * 100;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-4">
      {/* Overall score — large gauge */}
      <Card className="lg:col-span-1">
        <CardHeader>
          <CardTitle>Overall Adaptation Score</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col items-center justify-center pb-6">
          <OverallGauge score={prediction.overall_score} band={prediction.score_band} />
          <p className="mt-2 text-xs text-[var(--muted-foreground)]">
            Tactical fit: {prediction.tactical_fit}/100
          </p>
          {prediction.is_mock && (
            <p className="mt-1 text-[10px] text-amber-500">⚠ mock model</p>
          )}
        </CardContent>
      </Card>

      {/* The three model outputs */}
      <Card className="lg:col-span-3">
        <CardHeader>
          <CardTitle>Model Predictions</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-5 sm:grid-cols-3">
          <RatioCard
            label="Predicted Minutes Ratio"
            value={pct(prediction.minutes_ratio, 1)}
            ratio={minutesPct}
          />
          <RatioCard
            label="Predicted Starts Ratio"
            value={pct(prediction.starts_ratio, 1)}
            ratio={startsPct}
          />
          <NumericCard
            label="Goal Contributions / 90"
            value={per90(prediction.goal_contributions_per90, 2)}
          />
        </CardContent>
      </Card>
    </div>
  );
}

function RatioCard({ label, value, ratio }: { label: string; value: string; ratio: number }) {
  return (
    <div className="space-y-2 rounded-lg border border-[var(--card-border)] p-4">
      <p className="text-xs font-medium text-[var(--muted-foreground)]">{label}</p>
      <p className="text-2xl font-bold tabular-nums">{value}</p>
      <Progress value={ratio} indicatorClassName="bg-blue-500" />
    </div>
  );
}

function NumericCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="space-y-2 rounded-lg border border-[var(--card-border)] p-4">
      <p className="text-xs font-medium text-[var(--muted-foreground)]">{label}</p>
      <p className={cn("text-2xl font-bold tabular-nums text-emerald-400")}>{value}</p>
      <div className="text-[10px] text-[var(--muted-foreground)]">goals + assists per 90</div>
    </div>
  );
}
