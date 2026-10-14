/**
 * Évolution d'un paramètre biologique : la courbe (chargée à la demande) et les valeurs successives.
 * Sert au patient dans son dossier et au médecin dans la fiche patient — même composant, deux sources.
 */
import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";
import { Minus, TrendingDown, TrendingUp } from "lucide-react";
import { getMyLabHistory, getPatientLabHistory, type LabHistory } from "@/api/labs";
import { formatDate } from "@/lib/datetime";

const Chart = lazy(() => import("./LabTrendChart").then((m) => ({ default: m.LabTrendChart })));

const TREND: Record<string, { label: string; icon: typeof TrendingUp }> = {
  hausse: { label: "en hausse", icon: TrendingUp },
  baisse: { label: "en baisse", icon: TrendingDown },
  stable: { label: "stable", icon: Minus },
};

export function LabTrend({
  code,
  patientId,
  relativeId,
}: {
  code: string;
  /** Renseigné côté médecin ; absent, la courbe est celle du patient connecté. */
  patientId?: string;
  relativeId?: string;
}) {
  const { data, isPending } = useQuery<LabHistory>({
    queryKey: ["lab-history", patientId ?? "me", code, relativeId ?? ""],
    queryFn: () =>
      patientId ? getPatientLabHistory(patientId, code) : getMyLabHistory(code, relativeId),
    staleTime: 60_000,
  });
  if (isPending)
    return <div className="h-52 w-full animate-pulse rounded-lg bg-sunu-surface" aria-hidden />;
  if (!data || data.points.length === 0) return null;
  const trend = data.trend ? TREND[data.trend] : null;
  const TrendIcon = trend?.icon;
  return (
    <div className="rounded-xl border border-sunu-line p-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <h3 className="text-sm font-bold text-sunu-dark">
          {data.label}
          {data.unit ? ` (${data.unit})` : ""}
        </h3>
        {trend && TrendIcon && (
          <span className="flex items-center gap-1 text-xs font-semibold text-sunu-green">
            <TrendIcon className="size-3.5" /> {trend.label}
          </span>
        )}
        <span className="text-xs text-sunu-ink/55">{data.points.length} résultats</span>
      </div>
      <div className="mt-2">
        <Suspense
          fallback={<div className="h-52 w-full animate-pulse rounded-lg bg-sunu-surface" />}
        >
          <Chart history={data} />
        </Suspense>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-sunu-ink/60">
        {data.points
          .slice()
          .reverse()
          .slice(0, 6)
          .map((p) => (
            <li key={p.reference + p.date}>
              {formatDate(p.date)} :{" "}
              <b
                className={
                  p.flag === "normal" ? "text-sunu-dark" : "text-amber-800 dark:text-amber-300"
                }
              >
                {p.text_value ?? p.value?.toLocaleString("fr-FR")}
              </b>
              {p.laboratory ? ` · ${p.laboratory}` : ""}
            </li>
          ))}
      </ul>
    </div>
  );
}
