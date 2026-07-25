"use client";

import {
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  Radar,
  Legend,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface RadarCompareProps {
  playerAxes: Record<string, number>;
  teamAxes: Record<string, number>;
  playerName: string;
  teamName: string;
  tacticalFit: number;
}

const AXES = [
  "Passing",
  "Chance Creation",
  "Dribbling",
  "Box Presence",
  "Defensive Contribution",
  "Finishing",
];

function toData(player: Record<string, number>, team: Record<string, number>) {
  return AXES.map((axis) => ({
    axis,
    Player: Math.round((player[axis] ?? 0) * 10) / 10,
    Team: Math.round((team[axis] ?? 0) * 10) / 10,
  }));
}

export function RadarCompare({
  playerAxes,
  teamAxes,
  playerName,
  teamName,
  tacticalFit,
}: RadarCompareProps) {
  const data = toData(playerAxes, teamAxes);

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-base font-medium text-slate-300">
          Tactical Style Radar
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          Comparing {playerName}&apos;s playing style with {teamName}
          &apos;s tactical profile &middot; Fit:{" "}
          <span className="text-blue-400 font-semibold">
            {tacticalFit.toFixed(0)}%
          </span>
        </p>
      </CardHeader>
      <CardContent>
        <div className="h-[320px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <RadarChart data={data} cx="50%" cy="50%" outerRadius="72%">
              <PolarGrid stroke="#1e293b" />
              <PolarAngleAxis
                dataKey="axis"
                tick={{ fill: "#94a3b8", fontSize: 11 }}
              />
              <PolarRadiusAxis
                angle={30}
                domain={[0, 100]}
                tick={false}
                axisLine={false}
              />
              <Radar
                name="Player"
                dataKey="Player"
                stroke="#3b82f6"
                fill="#3b82f6"
                fillOpacity={0.25}
                strokeWidth={2}
              />
              <Radar
                name="Team"
                dataKey="Team"
                stroke="#f59e0b"
                fill="#f59e0b"
                fillOpacity={0.2}
                strokeWidth={2}
              />
              <Legend
                wrapperStyle={{ fontSize: 12, color: "#94a3b8" }}
                iconType="circle"
                iconSize={8}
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
              />
            </RadarChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}
