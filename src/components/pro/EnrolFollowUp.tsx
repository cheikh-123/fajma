/**
 * Fiche patient : ouvrir un programme de suivi pour une maladie chronique. Le protocole propose les
 * rythmes et les objectifs habituels ; le médecin les adapte avant de valider, et ils sont alors
 * figés dans la fiche de ce patient.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Activity, Plus } from "lucide-react";
import { toast } from "sonner";
import { enrolPatient, getProtocols } from "@/api/programs";

const field = "rounded-lg border border-sunu-line bg-sunu-card px-2 py-1 text-xs";

export function EnrolFollowUp({ patientId }: { patientId: string }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [condition, setCondition] = useState("");
  const [days, setDays] = useState("");
  const [note, setNote] = useState("");
  const [targets, setTargets] = useState<Record<string, string>>({});
  const { data } = useQuery({
    queryKey: ["protocols"],
    queryFn: getProtocols,
    enabled: open,
    staleTime: Infinity,
  });
  const protocol = useMemo(
    () => data?.protocols.find((p) => p.condition === condition),
    [data, condition],
  );

  const enrol = useMutation({
    mutationFn: () =>
      enrolPatient({
        patient_id: patientId,
        condition_code: condition,
        visit_days: days ? Number(days) : undefined,
        targets: Object.fromEntries(
          Object.entries(targets).map(([k, v]) => [k, v === "" ? "" : Number(v.replace(",", "."))]),
        ),
        note: note || undefined,
      }),
    onSuccess: (p) => {
      toast.success(`Suivi ${p.label} ouvert : le patient est prévenu de ce qui est attendu`);
      qc.invalidateQueries({ queryKey: ["pro-programs"] });
      setOpen(false);
      setCondition("");
      setTargets({});
      setDays("");
      setNote("");
    },
    onError: (e) => toast.error(e.message),
  });

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex items-center gap-1 text-xs font-semibold text-sunu-green hover:underline"
      >
        <Plus className="size-3.5" /> Ouvrir un programme de suivi
      </button>
    );
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!condition) return toast.error("Choisissez la maladie suivie");
        enrol.mutate();
      }}
      className="grid gap-2 rounded-lg border border-sunu-line p-3 text-xs"
    >
      <p className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-sunu-green">
        <Activity className="size-3.5" /> Programme de suivi
      </p>
      <label className="font-semibold text-sunu-ink/60">
        Maladie suivie
        <select
          value={condition}
          onChange={(e) => {
            setCondition(e.target.value);
            const p = data?.protocols.find((x) => x.condition === e.target.value);
            setDays(p ? String(p.visit_days) : "");
            setTargets(
              p
                ? Object.fromEntries(Object.entries(p.targets).map(([k, v]) => [k, String(v)]))
                : {},
            );
          }}
          className={`mt-0.5 w-full ${field}`}
        >
          <option value="">— Choisir —</option>
          {(data?.protocols ?? []).map((p) => (
            <option key={p.condition} value={p.condition}>
              {p.label}
            </option>
          ))}
        </select>
      </label>

      {protocol && (
        <>
          <div className="rounded-lg bg-sunu-surface p-2">
            <p className="font-semibold text-sunu-ink/70">Ce que le patient devra faire</p>
            <ul className="mt-0.5 list-inside list-disc text-sunu-ink/70">
              {protocol.measurements.map((m) => (
                <li key={m.kind}>{m.label}</li>
              ))}
              {protocol.labs.map((l) => (
                <li key={l.code}>
                  {l.label} — tous les {l.every_days} jours
                </li>
              ))}
              {!protocol.measurements.length && !protocol.labs.length && (
                <li>Aucune mesure ni analyse imposée : seule la consultation de suivi.</li>
              )}
            </ul>
          </div>
          <label className="font-semibold text-sunu-ink/60">
            Consultation tous les (jours)
            <input
              inputMode="numeric"
              value={days}
              onChange={(e) => setDays(e.target.value)}
              className={`mt-0.5 w-24 ${field}`}
            />
          </label>
          {Object.keys(protocol.targets).length > 0 && (
            <fieldset>
              <legend className="font-semibold text-sunu-ink/60">
                Objectifs (adaptez-les à ce patient)
              </legend>
              <div className="mt-1 grid gap-1.5 sm:grid-cols-2">
                {Object.keys(protocol.targets).map((key) => (
                  <label key={key} className="text-sunu-ink/70">
                    {data?.target_labels[key] ?? key}
                    <input
                      inputMode="decimal"
                      value={targets[key] ?? ""}
                      onChange={(e) => setTargets({ ...targets, [key]: e.target.value })}
                      placeholder="laisser vide pour retirer"
                      className={`mt-0.5 w-full ${field}`}
                    />
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            maxLength={300}
            placeholder="Note (traitement en cours d'adaptation, difficulté d'observance…)"
            aria-label="Note sur le suivi"
            className={field}
          />
        </>
      )}

      <div className="flex gap-2">
        <button
          disabled={enrol.isPending}
          className="rounded-lg bg-sunu-green px-3 py-1.5 font-semibold text-white disabled:opacity-50"
        >
          Ouvrir le suivi
        </button>
        <button type="button" onClick={() => setOpen(false)} className="px-2 text-sunu-ink/60">
          Fermer
        </button>
      </div>
    </form>
  );
}
