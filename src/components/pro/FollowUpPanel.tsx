/**
 * Espace médecin, onglet « Suivi chronique » : les patients inscrits dans un programme, ce qui est en
 * retard chez chacun, qui a décroché, et où ils en sont de leurs objectifs.
 *
 * Les patients perdus de vue sont remontés en premier : c'est le vrai problème du suivi au long cours.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { AlertTriangle, Activity, CalendarClock, Check, PhoneCall, Target, X } from "lucide-react";
import { toast } from "sonner";
import { listProPrograms, updateProgram, type DueItem, type FollowUpProgram } from "@/api/programs";
import { formatDate } from "@/lib/datetime";

const DUE_ICON = { measurement: Activity, lab: Target, visit: CalendarClock };

export function DueList({ items, max = 4 }: { items: DueItem[]; max?: number }) {
  const late = items.filter((i) => i.due);
  const shown = (late.length ? late : items).slice(0, max);
  if (!shown.length) return null;
  return (
    <ul className="mt-1.5 grid gap-0.5 text-xs">
      {shown.map((i) => {
        const Icon = DUE_ICON[i.kind];
        return (
          <li key={`${i.kind}-${i.label}`} className="flex flex-wrap items-center gap-1.5">
            <Icon className={`size-3.5 shrink-0 ${i.due ? "text-amber-700" : "text-sunu-green"}`} />
            <span className={i.due ? "font-semibold text-sunu-dark" : "text-sunu-ink/70"}>
              {i.label}
            </span>
            {i.due ? (
              <span className="text-amber-800 dark:text-amber-300">
                {i.overdue_days > 0 ? `en retard de ${i.overdue_days} j` : "à faire maintenant"}
              </span>
            ) : (
              <span className="text-sunu-ink/50">prochain : {formatDate(i.due_at)}</span>
            )}
          </li>
        );
      })}
      {late.length > max && (
        <li className="text-sunu-ink/50">et {late.length - max} autre(s) en retard</li>
      )}
    </ul>
  );
}

export function TargetList({ program }: { program: FollowUpProgram }) {
  if (!program.targets_status.length) return null;
  return (
    <ul className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-xs">
      {program.targets_status.map((t) => (
        <li key={t.key} className="flex items-center gap-1">
          {t.reached === true && <Check className="size-3.5 text-sunu-green" />}
          {t.reached === false && <AlertTriangle className="size-3.5 text-amber-700" />}
          <span className="text-sunu-ink/70">{t.label.replace(/ \(.*\)$/, "")} :</span>
          <b
            className={
              t.reached === false ? "text-amber-800 dark:text-amber-300" : "text-sunu-dark"
            }
          >
            {t.value ?? "—"}
          </b>
          {t.target !== null && <span className="text-sunu-ink/50">(cible {t.target})</span>}
        </li>
      ))}
    </ul>
  );
}

export function FollowUpPanel() {
  const [stopped, setStopped] = useState(false);
  const { data, isPending } = useQuery({
    queryKey: ["pro-programs", stopped],
    queryFn: () => listProPrograms(stopped),
  });
  const rows = (data ?? []).slice().sort((a, b) => {
    if (a.lost !== b.lost) return a.lost ? -1 : 1;
    return b.late_count - a.late_count;
  });
  const lost = rows.filter((r) => r.lost).length;

  return (
    <section className="rounded-2xl border border-sunu-line bg-sunu-card p-5">
      <h2 className="flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <Activity className="size-5 text-sunu-green" /> Suivi chronique
      </h2>
      <p className="mt-1 text-sm text-sunu-ink/60">
        Vos patients suivis au long cours. Fajma tient le calendrier (mesures, analyses,
        consultation) et vous signale ceux qui décrochent.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-xs">
        <span className="rounded-lg bg-sunu-surface px-2.5 py-1 font-semibold text-sunu-ink/70">
          {rows.length} patient(s) suivi(s)
        </span>
        {lost > 0 && (
          <span className="flex items-center gap-1 rounded-lg bg-red-100 px-2.5 py-1 font-bold text-red-700">
            <PhoneCall className="size-3.5" /> {lost} perdu(s) de vue
          </span>
        )}
        <label className="ml-auto flex items-center gap-1.5 text-sunu-ink/70">
          <input type="checkbox" checked={stopped} onChange={(e) => setStopped(e.target.checked)} />
          Montrer aussi les suivis arrêtés
        </label>
      </div>

      {isPending ? (
        <div className="mt-3 h-24 animate-pulse rounded-lg bg-sunu-surface" aria-hidden />
      ) : rows.length === 0 ? (
        <p className="mt-4 rounded-lg bg-sunu-surface p-3 text-sm text-sunu-ink/60">
          Aucun patient inscrit. Depuis la fiche d'un patient, ouvrez un programme de suivi
          (hypertension, diabète, drépanocytose…).
        </p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {rows.map((p) => (
            <ProgramRow key={p.id} program={p} />
          ))}
        </ul>
      )}
    </section>
  );
}

function ProgramRow({ program: p }: { program: FollowUpProgram }) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [days, setDays] = useState(String(p.visit_days));
  const [note, setNote] = useState(p.note ?? "");
  const refresh = () => qc.invalidateQueries({ queryKey: ["pro-programs"] });
  const save = useMutation({
    mutationFn: (data: Parameters<typeof updateProgram>[1]) => updateProgram(p.id, data),
    onSuccess: () => {
      toast.success("Suivi mis à jour");
      setEditing(false);
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <li className={`rounded-xl border p-3 ${p.lost ? "border-red-300" : "border-sunu-line"}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-bold text-sunu-dark">
            {p.subject_name}
            {p.for_relative ? ` (${p.for_relative})` : ""}
          </p>
          <p className="text-xs text-sunu-ink/60">
            {p.label} · depuis le {formatDate(p.started_on)} · consultation tous les {p.visit_days}{" "}
            jours
          </p>
          {p.note && <p className="text-xs text-sunu-ink/55">{p.note}</p>}
        </div>
        <div className="flex flex-wrap gap-1.5 text-[11px] font-bold">
          {!p.active && (
            <span className="rounded-full bg-sunu-surface px-2 py-0.5 text-sunu-ink/60">
              arrêté{p.stopped_on ? ` le ${formatDate(p.stopped_on)}` : ""}
            </span>
          )}
          {p.lost && (
            <span className="rounded-full bg-red-100 px-2 py-0.5 text-red-700">perdu de vue</span>
          )}
          {p.late_count > 0 && (
            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-amber-800">
              {p.late_count} en retard
            </span>
          )}
        </div>
      </div>

      <TargetList program={p} />
      <DueList items={p.due} />
      <p className="mt-1 text-[11px] text-sunu-ink/50">
        Dernier signe de vie :{" "}
        {p.last_sign_of_life ? formatDate(p.last_sign_of_life) : "aucun depuis l'inscription"}
      </p>

      {p.active && (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => setEditing(!editing)}
            className="font-semibold text-sunu-green hover:underline"
          >
            {editing ? "Annuler" : "Ajuster le suivi"}
          </button>
          <button
            type="button"
            onClick={() => {
              const reason = window.prompt("Pourquoi arrêter ce suivi ? (facultatif)") ?? "";
              save.mutate({ stop: true, stop_reason: reason || undefined });
            }}
            disabled={save.isPending}
            className="flex items-center gap-1 text-sunu-ink/50 hover:text-red-600 disabled:opacity-50"
          >
            <X className="size-3.5" /> Arrêter le suivi
          </button>
        </div>
      )}
      {editing && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate({ visit_days: Number(days) || p.visit_days, note });
          }}
          className="mt-2 flex flex-wrap items-end gap-2 rounded-lg border border-sunu-line p-2 text-xs"
        >
          <label className="font-semibold text-sunu-ink/60">
            Consultation tous les (jours)
            <input
              inputMode="numeric"
              value={days}
              onChange={(e) => setDays(e.target.value)}
              className="mt-0.5 w-20 rounded-lg border border-sunu-line bg-sunu-card px-2 py-1"
            />
          </label>
          <label className="min-w-40 flex-1 font-semibold text-sunu-ink/60">
            Note
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={300}
              className="mt-0.5 w-full rounded-lg border border-sunu-line bg-sunu-card px-2 py-1"
            />
          </label>
          <button
            disabled={save.isPending}
            className="rounded-lg bg-sunu-green px-3 py-1.5 font-semibold text-white disabled:opacity-50"
          >
            Enregistrer
          </button>
        </form>
      )}
    </li>
  );
}
