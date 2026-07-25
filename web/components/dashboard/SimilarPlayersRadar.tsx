import {
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";

import type { SimilarityReport } from "@/lib/types";

const SERIES = [
  { stroke: "#3b82f6", fill: "#3b82f6" },
  { stroke: "#ec4899", fill: "#ec4899" },
  { stroke: "#22c55e", fill: "#22c55e" },
];

const SHORT_LABELS: Record<string, string> = {
  Finishing: "Finishing",
  Shooting: "Shooting",
  Creativity: "Creativity",
  Passing: "Passing",
  Progression: "Progression*",
  Dribbling: "Dribbling",
  "Box Presence": "Box presence",
  Pressing: "Pressing",
};

interface CompareRow {
  id: string;
  name: string;
  role: string | null;
  minutes: number;
  confidence: number;
  axes: Record<string, number>;
}

export function SimilarPlayersRadar({ report }: { report: SimilarityReport }) {
  const rows: CompareRow[] = [
    {
      id: report.target.id,
      name: report.target.name,
      role: report.target.role,
      minutes: report.target.minutes,
      confidence: report.target.data_confidence,
      axes: report.target.style_percentiles,
    },
    ...report.results.slice(0, 2).map((player) => ({
      id: player.id,
      name: player.name,
      role: player.role,
      minutes: player.minutes,
      confidence: player.data_confidence,
      axes: player.style_percentiles,
    })),
  ];

  if (rows.length < 2 || report.axes.length === 0) return null;

  const chartData = report.axes.map((axis) => {
    const point: Record<string, string | number> = {
      axis: SHORT_LABELS[axis] ?? axis,
    };
    rows.forEach((row, index) => {
      point[`player_${index}`] = row.axes[axis] ?? 50;
    });
    return point;
  });

  return (
    <div className="space-y-5">
      <div className="overflow-x-auto rounded-lg border border-[var(--card-border)]">
        <table className="min-w-[980px] w-full text-xs">
          <thead>
            <tr className="border-b border-[var(--card-border)] bg-[#0c0f1a]/55">
              <th className="sticky left-0 z-10 bg-[#0c0f1a] px-3 py-2.5 text-left font-medium text-slate-400">
                Player percentile
              </th>
              {report.axes.map((axis) => (
                <th key={axis} className="px-3 py-2.5 text-center font-medium text-slate-400 whitespace-nowrap">
                  {SHORT_LABELS[axis] ?? axis}
                </th>
              ))}
              <th className="px-3 py-2.5 text-center font-medium text-slate-400">Minutes</th>
              <th className="px-3 py-2.5 text-center font-medium text-slate-400">Confidence</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--card-border)]">
            {rows.map((row, rowIndex) => (
              <tr key={row.id} className="bg-[var(--card)]/30">
                <td className="sticky left-0 z-10 bg-[#111827] px-3 py-3">
                  <div className="flex items-center gap-2.5 min-w-[170px]">
                    <span
                      className="h-2.5 w-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: SERIES[rowIndex].stroke }}
                    />
                    <div>
                      <p className="font-semibold text-slate-200">{row.name}</p>
                      <p className="text-[11px] text-slate-500">{row.role ?? "Attacker"}</p>
                    </div>
                  </div>
                </td>
                {report.axes.map((axis) => (
                  <td key={axis} className="px-3 py-3 text-center font-mono text-slate-300">
                    {(row.axes[axis] ?? 50).toFixed(1)}
                  </td>
                ))}
                <td className="px-3 py-3 text-center font-mono text-slate-300">
                  {Math.round(row.minutes).toLocaleString()}
                </td>
                <td className="px-3 py-3 text-center font-mono text-slate-300">
                  {row.confidence.toFixed(0)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="h-[380px] min-w-0 w-full">
        <ResponsiveContainer
          width="100%"
          height="100%"
          minWidth={0}
          initialDimension={{ width: 900, height: 380 }}
        >
          <RadarChart data={chartData} cx="50%" cy="50%" outerRadius="72%">
            <PolarGrid stroke="#1e293b" />
            <PolarAngleAxis dataKey="axis" tick={{ fill: "#94a3b8", fontSize: 11 }} />
            <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
            {rows.map((row, index) => (
              <Radar
                key={row.id}
                name={row.name}
                dataKey={`player_${index}`}
                stroke={SERIES[index].stroke}
                fill={SERIES[index].fill}
                fillOpacity={index === 0 ? 0.16 : 0.10}
                strokeWidth={2}
              />
            ))}
            <Tooltip
              contentStyle={{
                background: "#111827",
                border: "1px solid #1e293b",
                borderRadius: 8,
                fontSize: 12,
              }}
              itemStyle={{ color: "#e2e8f0" }}
              labelStyle={{ color: "#94a3b8" }}
            />
            <Legend wrapperStyle={{ fontSize: 12, color: "#94a3b8" }} iconType="circle" iconSize={8} />
          </RadarChart>
        </ResponsiveContainer>
      </div>

      <p className="text-[11px] text-slate-500">
        Radar axes explain playing-style shape; Learned V3 ranking uses all 23 normalized ML features. * Progression is a proxy from dribbles, crosses, long balls, fouls won, and touches because progressive passes/carries are not available in this dataset.
      </p>
    </div>
  );
}
