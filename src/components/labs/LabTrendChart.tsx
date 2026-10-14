/** Courbe d'évolution d'un paramètre biologique, avec la bande des valeurs normales en repère. */
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { LabHistory } from "@/api/labs";
import { formatDate } from "@/lib/datetime";

export function LabTrendChart({ history }: { history: LabHistory }) {
  const points = history.points
    .filter((p) => p.value !== null)
    .map((p) => ({ t: new Date(p.date).getTime(), value: p.value }));
  if (points.length < 2) {
    return (
      <p className="rounded-lg bg-sunu-surface px-3 py-6 text-center text-xs text-sunu-ink/50">
        La courbe apparaît à partir de 2 résultats.
      </p>
    );
  }
  const last = history.points[history.points.length - 1]!;
  const axis = { fontSize: 11, fill: "var(--sunu-ink)", opacity: 0.6 };
  return (
    <div
      className="h-52 w-full"
      role="img"
      aria-label={`Évolution de ${history.label}${history.unit ? ` en ${history.unit}` : ""}`}
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
          <CartesianGrid stroke="var(--sunu-line)" strokeDasharray="3 3" vertical={false} />
          {last.ref_low !== null && last.ref_high !== null && (
            <ReferenceArea
              y1={last.ref_low}
              y2={last.ref_high}
              fill="var(--sunu-green)"
              fillOpacity={0.1}
            />
          )}
          <XAxis
            dataKey="t"
            type="number"
            scale="time"
            domain={["dataMin", "dataMax"]}
            tickFormatter={(t: number) => formatDate(t, { month: "short", year: "2-digit" })}
            tick={axis}
            stroke="var(--sunu-line)"
          />
          <YAxis tick={axis} stroke="var(--sunu-line)" domain={["auto", "auto"]} width={48} />
          <Tooltip
            labelFormatter={(t) =>
              formatDate(Number(t), { day: "numeric", month: "long", year: "numeric" })
            }
            formatter={(v) => [`${v} ${history.unit}`.trim(), history.label]}
            contentStyle={{
              background: "var(--sunu-card)",
              border: "1px solid var(--sunu-line)",
              borderRadius: 8,
              fontSize: 12,
              color: "var(--sunu-ink)",
            }}
          />
          <Line
            dataKey="value"
            stroke="var(--chart-1)"
            strokeWidth={2}
            dot={{ r: 4 }}
            activeDot={{ r: 6 }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
