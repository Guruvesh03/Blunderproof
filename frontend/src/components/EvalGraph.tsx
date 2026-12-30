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
import type { MoveRecord, ReviewKeyMoment } from "../lib/api";
import { formatEvalWhite, highlightColorVar, whiteWinPctAfterMove } from "../lib/chessFormat";
import { useReducedMotion } from "../lib/motion";
import styles from "./EvalGraph.module.css";

interface EvalGraphProps {
  moves: MoveRecord[];
  myColor: "white" | "black" | null;
  selectedPly: number;
  keyMoments?: ReviewKeyMoment[];
  showHighlights?: boolean;
  height?: number;
  compact?: boolean;
  onSelectPly: (ply: number) => void;
}

interface GraphPoint {
  ply: number;
  winPct: number;
  label: string;
  evalStr: string;
  errorColor: string | null;
  isKeyMoment: boolean;
}

interface CustomDotProps {
  cx?: number;
  cy?: number;
  payload?: GraphPoint;
}

function ErrorDot({ cx, cy, payload }: CustomDotProps) {
  if (cx === undefined || cy === undefined || (!payload?.errorColor && !payload?.isKeyMoment)) {
    return null;
  }
  const fill = payload.errorColor || "var(--accent)";
  return (
    <circle
      cx={cx}
      cy={cy}
      r={payload.isKeyMoment ? 4.2 : 3.2}
      fill={fill}
      stroke={payload.isKeyMoment ? "var(--ink)" : "var(--surface)"}
      strokeWidth={payload.isKeyMoment ? 1.2 : 1}
    />
  );
}

interface TooltipProps {
  active?: boolean;
  payload?: Array<{ payload: GraphPoint }>;
}

function GraphTooltip({ active, payload }: TooltipProps) {
  if (!active || !payload?.length) return null;
  const pt = payload[0].payload;
  return (
    <div className={styles.tooltip}>
      <span className="mono">{pt.label}</span>
      <span className="mono">{pt.evalStr}</span>
      <span className="mono">{pt.winPct.toFixed(0)}% W</span>
    </div>
  );
}

export function EvalGraph({
  moves,
  myColor,
  selectedPly,
  keyMoments = [],
  showHighlights = true,
  height = 132,
  compact = false,
  onSelectPly,
}: EvalGraphProps) {
  const reducedMotion = useReducedMotion();

  const keyMomentPlies = useMemo(
    () => new Set(keyMoments.map((km) => km.ply)),
    [keyMoments]
  );

  const data: GraphPoint[] = useMemo(
    () => [
      {
        ply: 0,
        winPct: 50,
        label: "Start",
        evalStr: "0.00",
        errorColor: null,
        isKeyMoment: false,
      },
      ...moves.map((m) => {
        const isTrackedSide = myColor ? m.color === myColor : true;
        const isKeyMoment = keyMomentPlies.has(m.ply);
        let errorColor: string | null = null;
        if (showHighlights && m.highlight) {
          errorColor = highlightColorVar(m.highlight);
        } else if (m.classification === "blunder" && (isTrackedSide || isKeyMoment)) {
          errorColor = "var(--cls-blunder)";
        } else if (isTrackedSide && m.classification === "mistake") {
          errorColor = "var(--cls-mistake)";
        } else if (isKeyMoment) {
          errorColor = "var(--accent)";
        }
        const moveNum = Math.ceil(m.ply / 2);
        const prefix = m.color === "white" ? `${moveNum}.` : `${moveNum}...`;
        return {
          ply: m.ply,
          winPct: whiteWinPctAfterMove(m),
          label: `${prefix} ${m.san}`,
          evalStr: formatEvalWhite(m.eval_after_cp, m.mate_after),
          errorColor,
          isKeyMoment,
        };
      }),
    ],
    [moves, myColor, keyMomentPlies, showHighlights]
  );

  return (
    <div className={compact ? styles.containerCompact : `panel ${styles.container} bp-fade-in`}>
      {!compact && (
        <div className={styles.header}>
          <span className="section-label">Evaluation (White win %)</span>
          <span className={`${styles.legend} bp-fade-in`}>Key moments & highlights marked</span>
        </div>
      )}
      <div className={styles.chartBox}>
        <ResponsiveContainer width="100%" height={height}>
          <AreaChart
            data={data}
            margin={{ top: 8, right: 12, bottom: 4, left: -16 }}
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
              domain={[0, 100]}
              ticks={[0, 50, 100]}
              tick={{ fontSize: 10, fill: "var(--ink-faint)", fontFamily: "var(--font-mono)" }}
              axisLine={false}
              tickLine={false}
            />
            <ReferenceLine y={50} stroke="var(--line-strong)" strokeDasharray="3 3" />
            <ReferenceLine x={selectedPly} stroke="var(--accent)" strokeWidth={1.5} />
            <Tooltip content={<GraphTooltip />} cursor={{ stroke: "var(--line-strong)" }} />
            <Area
              type="monotone"
              dataKey="winPct"
              stroke="var(--ink)"
              strokeWidth={1.5}
              fill="var(--accent)"
              fillOpacity={0.08}
              dot={<ErrorDot />}
              activeDot={{ r: 4, fill: "var(--accent)", stroke: "var(--surface)" }}
              isAnimationActive={!reducedMotion}
              animationDuration={380}
              animationEasing="ease-out"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
