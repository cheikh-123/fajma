/**
 * Dossier du patient : « Mon suivi » — ce qui est attendu de lui en ce moment, où il en est de ses
 * objectifs, et les conseils du programme. Écrit pour être compris sans vocabulaire médical.
 */
import { useQuery } from "@tanstack/react-query";
import { Activity, CalendarClock, CheckCircle2, Info, Target } from "lucide-react";
import { listMyPrograms, type DueItem } from "@/api/programs";
import { formatDate } from "@/lib/datetime";

const ICON = { measurement: Activity, lab: Target, visit: CalendarClock };

function DueRow({ item }: { item: DueItem }) {
  const Icon = ICON[item.kind];
  return (
    <li
      className={`flex flex-wrap items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm ${
        item.due ? "bg-amber-50 dark:bg-amber-950/30" : "bg-sunu-surface"
      }`}
    >
      <Icon className={`size-4 shrink-0 ${item.due ? "text-amber-700" : "text-sunu-green"}`} />
      <span className="font-medium text-sunu-dark">{item.label}</span>
      {item.due ? (
        <span className="font-semibold text-amber-800 dark:text-amber-300">
          {item.overdue_days > 0
            ? `en retard de ${item.overdue_days} jour(s)`
            : "à faire maintenant"}
        </span>
      ) : (
        <span className="text-sunu-ink/55">à refaire vers le {formatDate(item.due_at)}</span>
      )}
      {item.last_at && (
        <span className="text-xs text-sunu-ink/45">dernière fois : {formatDate(item.last_at)}</span>
      )}
    </li>
  );
}

export function FollowUpSection() {
  const { data } = useQuery({ queryKey: ["my-programs"], queryFn: listMyPrograms });
  if (!data?.length) return null;
  return (
    <section id="programme" className="scroll-mt-6">
      <h2 className="mb-3 flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <Activity className="size-5 text-sunu-green" /> Mon programme de suivi ({data.length})
      </h2>
      <div className="grid gap-3">
        {data.map((p) => (
          <article key={p.id} className="rounded-xl border border-sunu-line bg-sunu-card p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h3 className="font-bold text-sunu-dark">
                  {p.label}
                  {p.for_relative ? ` — ${p.for_relative}` : ""}
                </h3>
                <p className="text-xs text-sunu-ink/60">
                  Suivi par {p.doctor.full_name} depuis le {formatDate(p.started_on)}
                </p>
              </div>
              {p.late_count > 0 ? (
                <span className="rounded-full bg-amber-100 px-2.5 py-1 text-[11px] font-bold text-amber-800">
                  {p.late_count} chose(s) à faire
                </span>
              ) : (
                <span className="flex items-center gap-1 rounded-full bg-sunu-green-soft px-2.5 py-1 text-[11px] font-bold text-sunu-green">
                  <CheckCircle2 className="size-3.5" /> à jour
                </span>
              )}
            </div>

            <ul className="mt-3 grid gap-1">
              {p.due.map((item) => (
                <DueRow key={`${item.kind}-${item.label}`} item={item} />
              ))}
            </ul>

            {p.targets_status.length > 0 && (
              <div className="mt-3">
                <p className="text-xs font-bold uppercase tracking-wider text-sunu-green">
                  Mes objectifs
                </p>
                <ul className="mt-1 grid gap-1 text-sm">
                  {p.targets_status.map((t) => (
                    <li key={t.key} className="flex flex-wrap items-center gap-2">
                      <span className="text-sunu-ink/70">{t.label}</span>
                      <b
                        className={
                          t.reached === false
                            ? "text-amber-800 dark:text-amber-300"
                            : t.reached === true
                              ? "text-sunu-green"
                              : "text-sunu-ink/60"
                        }
                      >
                        {t.value ?? "pas encore mesuré"}
                      </b>
                      {t.target !== null && (
                        <span className="text-xs text-sunu-ink/50">objectif : {t.target}</span>
                      )}
                      <span className="text-xs text-sunu-ink/45">{t.detail}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {p.advice.length > 0 && (
              <div className="mt-3 flex gap-2 rounded-lg bg-sunu-surface p-3">
                <Info className="size-4 shrink-0 text-sunu-green" />
                <ul className="grid gap-1 text-xs text-sunu-ink/75">
                  {p.advice.map((a) => (
                    <li key={a}>{a}</li>
                  ))}
                </ul>
              </div>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}
