import { useMemo } from "react";
import {
  Area,
  AreaChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { GameClockSummary } from "../lib/api";
import { formatClockMs } from "../lib/chessFormat";
import { useReducedMotion } from "../lib/motion";
import styles from "./ClockGraph.module.css";

interface ClockGraphProps {
  clockSummary: GameClockSummary;
  totalPlies: number;
  selectedPly: number;
  height?: number;
  compact?: boolean;
  onSelectPly: (ply: number) => void;
}

interface ClockPoint {
  ply: number;
  whiteSec: number | null;
  blackSec: number | null;
  whiteLabel: string;
  blackLabel: string;
  moveLabel: string;
}

interface TooltipProps {
  active?: boolean;
  payload?: Array<{ payload: ClockPoint }>;
}

function ClockTooltip({ active, payload }: TooltipProps) {
  if (!active || !payload?.length) return null;
  const pt = payload[0].payload;
  return (
    <div className={styles.tooltip}>
      <span className="mono">{pt.moveLabel}</span>
      <span className="mono">W {pt.whiteLabel}</span>
      <span className="mono">B {pt.blackLabel}</span>
    </div>
  );
}

function formatAxisSeconds(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

function buildCaption(summary: GameClockSummary): string {
  const parts: string[] = [];
  if (summary.first_below_10_ply !== null) {
    parts.push(`Under 10% clock from move ${Math.ceil(summary.first_below_10_ply / 2)}.`);
  } else if (summary.first_below_20_ply !== null) {
    parts.push(`Under 20% clock from move ${Math.ceil(summary.first_below_20_ply / 2)}.`);
  } else if (summary.base_seconds) {
    parts.push("Clock stayed above 20% of base time.");
  }

  if (summary.spent_over_15pct_in_opening) {
    parts.push("Spent over 15% of base time on an opening move.");
  }
  return parts.join(" ");
}

export function ClockGraph({
  clockSummary,
  totalPlies,
  selectedPly,
  height = 108,
  compact = false,
  onSelectPly,
}: ClockGraphProps) {
  const reducedMotion = useReducedMotion();

  const data: ClockPoint[] = useMemo(() => {
    if (!clockSummary.has_clock_data) return [];
    const byPly = new Map(clockSummary.series.map((p) => [p.ply, p]));
    const rows: ClockPoint[] = [];

    for (let ply = 0; ply <= totalPlies; ply += 1) {
      const pt = byPly.get(ply);
      const whiteMs = pt?.white_remaining_ms ?? null;
      const blackMs = pt?.black_remaining_ms ?? null;
      const moveNum = Math.ceil(ply / 2);
      const moveLabel =
        ply === 0
          ? "Start"
          : pt?.san
            ? `${moveNum}${pt.color === "white" ? "." : "..."} ${pt.san}`
            : `Ply ${ply}`;

      rows.push({
        ply,
        whiteSec: whiteMs !== null ? Math.round(whiteMs / 1000) : null,
        blackSec: blackMs !== null ? Math.round(blackMs / 1000) : null,
        whiteLabel: formatClockMs(whiteMs),
        blackLabel: formatClockMs(blackMs),
        moveLabel,
      });
    }
    return rows;
  }, [clockSummary, totalPlies]);

  if (!clockSummary.has_clock_data) {
    return null;
  }

  const caption = buildCaption(clockSummary);

  return (
    <div className={compact ? styles.containerCompact : `panel ${styles.container} bp-fade-in`}>
      {!compact && (
        <div className={styles.header}>
          <span className="section-label">Remaining Clock</span>
          <div className={`${styles.legend} bp-fade-in`}>
            <span>Solid: White</span>
            <span>Dashed: Black</span>
          </div>
        </div>
      )}

      <div className={styles.chartBox}>
        <ResponsiveContainer width="100%" height={height}>
          <AreaChart
            data={data}
            margin={{ top: 6, right: 12, bottom: 2, left: -12 }}
            onClick={(state) => {
              const idx = state?.activeTooltipIndex;
              if (typeof idx === "number" && data[idx]) {
                onSelectPly(data[idx].ply);
              }
            }}
          >
            <XAxis
              dataKey="ply"
              tick={{ fontSize: 10, fill: "var(--ink-faint)", fontFamily: "var(--font-mono)" }}
              axisLine={{ stroke: "var(--line)" }}
              tickLine={false}
              minTickGap={24}
            />
            <YAxis
              tickFormatter={formatAxisSeconds}
              tick={{ fontSize: 10, fill: "var(--ink-faint)", fontFamily: "var(--font-mono)" }}
              axisLine={false}
              tickLine={false}
              width={44}
            />
            {clockSummary.base_seconds && clockSummary.base_seconds > 0 && (
              <ReferenceLine
                y={Math.round(clockSummary.base_seconds / 2)}
                stroke="var(--line-strong)"
                strokeDasharray="3 3"
              />
            )}
            <ReferenceLine x={selectedPly} stroke="var(--accent)" strokeWidth={1.5} />
            <Tooltip content={<ClockTooltip />} cursor={{ stroke: "var(--line-strong)" }} />
            <Area
              type="stepAfter"
              dataKey="whiteSec"
              stroke="var(--ink)"
              strokeWidth={1.5}
              fill="var(--accent)"
              fillOpacity={0.08}
              dot={false}
              connectNulls
              isAnimationActive={!reducedMotion}
              animationDuration={380}
              animationEasing="ease-out"
            />
            <Area
              type="stepAfter"
              dataKey="blackSec"
              stroke="var(--ink-muted)"
              strokeWidth={1.5}
              fill="none"
              strokeDasharray="4 2"
              dot={false}
              connectNulls
              isAnimationActive={!reducedMotion}
              animationDuration={380}
              animationEasing="ease-out"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      {!compact && caption && <p className={styles.caption}>{caption}</p>}
    </div>
  );
}
