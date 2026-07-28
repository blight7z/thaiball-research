"use client";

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

import { useLanguage } from "@/components/i18n";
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

const SHORT_LABELS_TH: Record<string, string> = {
  Finishing: "จบสกอร์",
  Shooting: "การยิง",
  Creativity: "สร้างสรรค์",
  Passing: "จ่ายบอล",
  Progression: "ขึ้นหน้า*",
  Dribbling: "เลี้ยงบอล",
  "Box Presence": "ในกรอบ",
  Pressing: "เพรสซิ่ง",
};

interface CompareRow {
  id: string;
  name: string;
  role: string | null;
  minutes: number;
  confidence: number;
  axes: Record<string, number>;
  learnedSimilarity?: number;
  radarAgreement?: number;
  visualGaps?: string[];
}

export function SimilarPlayersRadar({ report }: { report: SimilarityReport }) {
  const { language, translate } = useLanguage();
  const axisLabel = (axis: string) =>
    language === "th" ? SHORT_LABELS_TH[axis] ?? axis : SHORT_LABELS[axis] ?? axis;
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
      learnedSimilarity: player.similarity_score,
      radarAgreement: player.v2_1_similarity_score,
      visualGaps: player.different_in,
    })),
  ];

  if (rows.length < 2 || report.axes.length === 0) return null;

  const chartData = report.axes.map((axis) => {
    const point: Record<string, string | number> = {
      axis: axisLabel(axis),
    };
    rows.forEach((row, index) => {
      point[`player_${index}`] = row.axes[axis] ?? 50;
    });
    return point;
  });

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-blue-500/20 bg-blue-500/[0.05] px-3 py-2 text-[11px] leading-5 text-slate-400">
        <span className="font-semibold text-blue-300">
          {translate({ en: "How to read this chart:", th: "อ่านกราฟอย่างไร:" })}
        </span>{" "}
        {translate({
          en: "Learned V3 ranks players from Core23 features, while the radar summarizes them into eight axes for an overview. The lines do not need to overlap, and the ML score is not the percentage of identical style across every dimension.",
          th: "Learned V3 จัดอันดับจากฟีเจอร์ Core23 ส่วน Radar ย่อข้อมูลเหลือ 8 แกนเพื่ออธิบายภาพรวม เส้นจึงไม่จำเป็นต้องทับกัน และคะแนน ML ไม่ได้หมายถึงเปอร์เซ็นต์ที่สไตล์เหมือนกันทุกมิติ",
        })}
      </div>
      <div className="overflow-x-auto rounded-lg border border-[var(--card-border)]">
        <table className="min-w-[980px] w-full text-xs">
          <thead>
            <tr className="border-b border-[var(--card-border)] bg-[#0c0f1a]/55">
              <th className="sticky left-0 z-10 bg-[#0c0f1a] px-3 py-2.5 text-left font-medium text-slate-400">
                {translate({ en: "Player percentile", th: "เปอร์เซ็นไทล์ผู้เล่น" })}
              </th>
              {report.axes.map((axis) => (
                <th key={axis} className="px-3 py-2.5 text-center font-medium text-slate-400 whitespace-nowrap">
                  {axisLabel(axis)}
                </th>
              ))}
              <th className="px-3 py-2.5 text-center font-medium text-slate-400">
                {translate({ en: "Minutes", th: "นาที" })}
              </th>
              <th className="px-3 py-2.5 text-center font-medium text-slate-400">
                {translate({ en: "Confidence", th: "ความมั่นใจ" })}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--card-border)]">
            {rows.map((row, rowIndex) => (
              <tr key={row.id} className="bg-[var(--card)]/30">
                <td className="sticky left-0 z-10 bg-[#111827] px-3 py-3">
                   <div className="flex items-start gap-2.5 min-w-[230px]">
                    <span
                      className="h-2.5 w-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: SERIES[rowIndex].stroke }}
                    />
                     <div>
                       <p className="font-semibold text-slate-200">{row.name}</p>
                       <p className="text-[11px] text-slate-500">
                         {row.role ?? translate({ en: "Attacker", th: "ผู้เล่นเกมรุก" })}
                       </p>
                       {rowIndex === 0 ? (
                         <p className="mt-1 text-[10px] text-blue-300">
                           {translate({ en: "Reference player", th: "ผู้เล่นอ้างอิง" })}
                         </p>
                       ) : (
                         <>
                           <p className="mt-1 text-[10px] text-slate-400">
                             Core23 ML {row.learnedSimilarity?.toFixed(1)}/100
                             {" · "}
                             8-axis {row.radarAgreement?.toFixed(1)}/100
                           </p>
                           {row.visualGaps?.length ? (
                             <p className="mt-0.5 text-[10px] text-amber-300">
                               {translate({ en: "Clear differences", th: "ต่างชัด" })}:{" "}
                               {row.visualGaps.map(axisLabel).join(", ")}
                             </p>
                           ) : null}
                         </>
                       )}
                     </div>
                  </div>
                </td>
                {report.axes.map((axis) => (
                  <td key={axis} className="px-3 py-3 text-center font-mono text-slate-300">
                    {(row.axes[axis] ?? 50).toFixed(1)}
                  </td>
                ))}
                <td className="px-3 py-3 text-center font-mono text-slate-300">
                  {Math.round(row.minutes).toLocaleString(language === "th" ? "th-TH" : "en-US")}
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
        {translate({
          en: "Core23 ML similarity is a ranking index learned from a same-player adjacent-season proxy, not an expert-rated similarity percentage. The 8-axis agreement only describes how close the radar shapes are. * Progression is a proxy from dribbles, crosses, long balls, fouls won, and touches because this dataset does not provide progressive passes/carries directly.",
          th: "Core23 ML similarity เป็นดัชนีจัดอันดับที่เรียนรู้จาก same-player adjacent-season proxy ไม่ใช่เปอร์เซ็นต์ความเหมือนจากผู้เชี่ยวชาญ ส่วน 8-axis agreement อธิบายความใกล้กันของรูป Radar เท่านั้น * Progression เป็น proxy จาก dribbles, crosses, long balls, fouls won และ touches เพราะชุดข้อมูลนี้ไม่มี progressive passes/carries โดยตรง",
        })}
      </p>
    </div>
  );
}
