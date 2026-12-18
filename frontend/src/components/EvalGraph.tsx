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
import type { MoveRecord } from "../lib/api";
import { formatEvalWhite, whiteWinPctAfterMove } from "../lib/chessFormat";
import { useReducedMotion } from "../lib/motion";
import styles from "./EvalGraph.module.css";

interface EvalGraphProps {
  moves: MoveRecord[];
  myColor: "white" | "black" | null;
  selectedPly: number;
  onSelectPly: (ply: number) => void;
}

interface GraphPoint {
  ply: number;
  winPct: number;
  label: string;
  evalStr: string;
  errorColor: string | null;
}

interface CustomDotProps {
  cx?: number;
  cy?: number;
  payload?: GraphPoint;
}

function ErrorDot({ cx, cy, payload }: CustomDotProps) {
  if (cx === undefined || cy === undefined || !payload?.errorColor) {
    return null;
  }
  return (
    <circle
      cx={cx}
      cy={cy}
      r={3.5}
      fill={payload.errorColor}
      stroke="var(--surface)"
      strokeWidth={1}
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

export function EvalGraph({ moves, myColor, selectedPly, onSelectPly }: EvalGraphProps) {
  const reducedMotion = useReducedMotion();

  const data: GraphPoint[] = useMemo(
    () => [
      {
        ply: 0,
        winPct: 50,
        label: "Start",
        evalStr: "0.00",
        errorColor: null,
      },
      ...moves.map((m) => {
        const isTrackedSide = myColor ? m.color === myColor : true;
        let errorColor: string | null = null;
        if (isTrackedSide && m.classification === "mistake") {
          errorColor = "var(--cls-mistake)";
        } else if (isTrackedSide && m.classification === "blunder") {
          errorColor = "var(--cls-blunder)";
        }
        const moveNum = Math.ceil(m.ply / 2);
        const prefix = m.color === "white" ? `${moveNum}.` : `${moveNum}...`;
        return {
          ply: m.ply,
          winPct: whiteWinPctAfterMove(m),
          label: `${prefix} ${m.san}`,
          evalStr: formatEvalWhite(m.eval_after_cp, m.mate_after),
          errorColor,
        };
      }),
    ],
    [moves, myColor]
  );

  return (
    <div className={`panel ${styles.container} bp-fade-in`}>
      <div className={styles.header}>
        <span className="section-label">Evaluation (White win %)</span>
        <span className={`mono ${styles.legend} bp-fade-in`}>Mistakes & blunders marked</span>
      </div>
      <div className={styles.chartBox}>
        <ResponsiveContainer width="100%" height={132}>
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
