"use client";

import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
  CartesianGrid,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { FeatureContribution } from "@/lib/types";

interface FeatureContributionsProps {
  contributions: FeatureContribution[];
}

function toData(contributions: FeatureContribution[]) {
  return contributions
    .slice(0, 10) // Top 10 features
    .map((c) => ({
      label: c.label.length > 28 ? c.label.slice(0, 26) + "…" : c.label,
      value: Math.round(c.value * 1000) / 1000,
    }));
}

function barColor(value: number) {
  if (value > 0) return "#10b981"; // positive → green
  return "#ef4444"; // negative → red
}

export function FeatureContributions({ contributions }: FeatureContributionsProps) {
  const data = toData(contributions);

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base font-medium text-slate-300">
          Feature Contributions (SHAP)
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Top factors influencing the prediction score
        </p>
      </CardHeader>
      <CardContent>
        {data.length === 0 ? (
          <p className="text-sm text-muted-foreground py-8 text-center">
            No feature contributions available
          </p>
        ) : (
          <div className="h-[300px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={data}
                layout="vertical"
                margin={{ left: 20, right: 20, top: 4, bottom: 4 }}
              >
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="#1e293b"
                  horizontal={false}
                />
                <XAxis
                  type="number"
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={{ stroke: "#1e293b" }}
                />
                <YAxis
                  type="category"
                  dataKey="label"
                  width={160}
                  tick={{ fill: "#94a3b8", fontSize: 11 }}
                  axisLine={{ stroke: "#1e293b" }}
                />
                <Tooltip
                  contentStyle={{
                    background: "#111827",
                    border: "1px solid #1e293b",
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                  itemStyle={{ color: "#e2e8f0" }}
                  labelStyle={{ color: "#94a3b8" }}
                  formatter={(value) => [
                    Number(value).toFixed(3),
                    "Contribution",
                  ]}
                />
                <Bar dataKey="value" radius={[0, 4, 4, 0]} maxBarSize={20}>
                  {data.map((entry, idx) => (
                    <Cell key={idx} fill={barColor(entry.value)} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
