/**
 * Administration : adhésions CMU payées à transmettre aux mutuelles, et liste des mutuelles partenaires.
 *
 * Fajma ne décide pas de l'adhésion : l'administration reporte la réponse de la mutuelle. Valider, c'est
 * saisir le numéro d'adhérent délivré — la couverture est alors créée pour tout le ménage et le tiers
 * payant fonctionne tout de suite.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { BadgeCheck, Building2, ShieldPlus, X } from "lucide-react";
import { toast } from "sonner";
import {
  adminDecideCmu,
  adminListCmu,
  adminListMutuelles,
  adminSaveMutuelle,
  type CmuEnrollment,
  type Mutuelle,
} from "@/api/insurance";
import { formatDate } from "@/lib/datetime";

const input = "rounded-lg border border-sunu-line bg-sunu-card px-2 py-1 text-xs";
const francs = (n: number) => `${n.toLocaleString("fr-FR")} F`;

export function CmuAdmin() {
  const { data } = useQuery({ queryKey: ["admin-cmu"], queryFn: () => adminListCmu() });
  const waiting = (data ?? []).filter((e) => e.status === "paid");
  return (
    <section className="rounded-2xl border border-sunu-line bg-sunu-card p-5">
      <h2 className="flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <ShieldPlus className="size-5 text-sunu-green" /> Adhésions CMU
        {waiting.length > 0 && (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-800">
            {waiting.length} à transmettre
          </span>
        )}
      </h2>
      <p className="mt-1 text-sm text-sunu-ink/60">
        Cotisations encaissées en attente de la réponse de la mutuelle. Valider = saisir le numéro
        d'adhérent délivré ; la prise en charge devient alors utilisable dans l'application.
      </p>
      {(data ?? []).length === 0 ? (
        <p className="mt-3 rounded-lg bg-sunu-surface p-3 text-sm text-sunu-ink/60">
          Aucune adhésion pour l'instant.
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {(data ?? []).map((e) => (
            <EnrollmentRow key={e.id} enrollment={e} />
          ))}
        </ul>
      )}
      <MutuellesAdmin />
    </section>
  );
}

function EnrollmentRow({ enrollment: e }: { enrollment: CmuEnrollment }) {
  const qc = useQueryClient();
  const [number, setNumber] = useState(e.member_number ?? "");
  const [from, setFrom] = useState(e.valid_from ?? "");
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-cmu"] });
  const decide = useMutation({
    mutationFn: (data: Parameters<typeof adminDecideCmu>[1]) => adminDecideCmu(e.id, data),
    onSuccess: (updated) => {
      toast.success(
        updated.status === "active"
          ? `Adhésion active du ${formatDate(updated.valid_from!)} au ${formatDate(updated.valid_until!)}`
          : "Adhésion refusée : le ménage est prévenu",
      );
      refresh();
    },
    onError: (err) => toast.error(err.message),
  });

  return (
    <li className="rounded-xl border border-sunu-line p-3 text-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="font-bold text-sunu-dark">
            {e.holder?.full_name ?? "—"}
            {e.holder?.phone ? ` · ${e.holder.phone}` : ""}
          </p>
          <p className="text-xs text-sunu-ink/60">
            {e.mutuelle.name} — {e.mutuelle.commune} · {e.kind_label} · {e.people_count} personne(s)
            · {francs(e.amount)} · réf. {e.reference}
          </p>
          <p className="text-xs text-sunu-ink/50">
            {e.members.map((m) => m.name).join(", ")}
            {e.receipt_number ? ` · reçu ${e.receipt_number}` : ""}
            {e.paid_at ? ` · payée le ${formatDate(e.paid_at)}` : ""}
          </p>
        </div>
        <span className="rounded-full bg-sunu-surface px-2.5 py-1 text-[11px] font-bold text-sunu-ink/70">
          {e.status_label}
        </span>
      </div>

      {e.status === "active" && (
        <p className="mt-1.5 flex items-center gap-1.5 text-xs text-sunu-green">
          <BadgeCheck className="size-4" /> N° {e.member_number} · du {formatDate(e.valid_from!)} au{" "}
          {formatDate(e.valid_until!)}
        </p>
      )}
      {e.status === "refused" && <p className="mt-1.5 text-xs text-red-700">{e.refusal_reason}</p>}

      {e.status === "paid" && (
        <form
          onSubmit={(ev) => {
            ev.preventDefault();
            if (number.trim().length < 2) return toast.error("Saisissez le numéro d'adhérent");
            decide.mutate({ member_number: number.trim(), valid_from: from || undefined });
          }}
          className="mt-2 flex flex-wrap items-end gap-2"
        >
          <label className="text-[11px] font-semibold text-sunu-ink/60">
            N° d'adhérent délivré
            <input
              value={number}
              onChange={(ev) => setNumber(ev.target.value)}
              placeholder="CMU-…"
              className={`mt-0.5 w-40 ${input}`}
            />
          </label>
          <label className="text-[11px] font-semibold text-sunu-ink/60">
            Début de prise en charge
            <input
              type="date"
              value={from}
              onChange={(ev) => setFrom(ev.target.value)}
              className={`mt-0.5 ${input}`}
            />
          </label>
          <span className="text-[11px] text-sunu-ink/50">
            vide = paiement + {e.mutuelle.waiting_period_days} j (observation)
          </span>
          <button
            disabled={decide.isPending}
            className="rounded-lg bg-sunu-green px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
          >
            Valider l'adhésion
          </button>
          <button
            type="button"
            onClick={() => {
              const reason = window.prompt("Motif du refus de la mutuelle :") ?? "";
              if (reason.trim().length >= 3) decide.mutate({ refuse: true, reason: reason.trim() });
            }}
            disabled={decide.isPending}
            className="flex items-center gap-1 text-xs text-sunu-ink/50 hover:text-red-600 disabled:opacity-50"
          >
            <X className="size-3.5" /> Refus de la mutuelle
          </button>
        </form>
      )}
    </li>
  );
}

function MutuellesAdmin() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["admin-mutuelles"], queryFn: adminListMutuelles });
  const [form, setForm] = useState({
    name: "",
    region: "",
    commune: "",
    annual_contribution: "3500",
  });
  const save = useMutation({
    mutationFn: (payload: Partial<Mutuelle>) => adminSaveMutuelle(payload),
    onSuccess: () => {
      toast.success("Mutuelle enregistrée");
      setForm({ name: "", region: "", commune: "", annual_contribution: "3500" });
      qc.invalidateQueries({ queryKey: ["admin-mutuelles"] });
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <div className="mt-6 border-t border-sunu-line pt-4">
      <h3 className="flex items-center gap-2 font-bold text-sunu-dark">
        <Building2 className="size-4 text-sunu-green" /> Mutuelles partenaires ({data?.length ?? 0})
      </h3>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate({
            name: form.name,
            region: form.region,
            commune: form.commune,
            annual_contribution: Number(form.annual_contribution) || 3500,
          });
        }}
        className="mt-2 flex flex-wrap items-end gap-2"
      >
        {(
          [
            ["name", "Nom de la mutuelle", "w-56"],
            ["region", "Région", "w-32"],
            ["commune", "Commune", "w-40"],
            ["annual_contribution", "Cotisation / personne (F)", "w-32"],
          ] as const
        ).map(([key, label, width]) => (
          <label key={key} className="text-[11px] font-semibold text-sunu-ink/60">
            {label}
            <input
              required={key !== "annual_contribution"}
              value={form[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
              className={`mt-0.5 ${width} ${input}`}
            />
          </label>
        ))}
        <button
          disabled={save.isPending}
          className="rounded-lg bg-sunu-green px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
        >
          Ajouter
        </button>
      </form>
      {(data ?? []).length > 0 && (
        <ul className="mt-3 divide-y divide-sunu-line text-xs">
          {(data ?? []).map((m) => (
            <li key={m.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1.5">
              <span className="font-semibold text-sunu-dark">{m.name}</span>
              <span className="text-sunu-ink/60">
                {m.commune}
                {m.department ? ` · ${m.department}` : ""} · {m.region}
              </span>
              <span className="text-sunu-ink/70">
                {francs(m.annual_contribution)} / personne · {m.coverage_percent} % · observation{" "}
                {m.waiting_period_days} j
              </span>
              <label className="ml-auto flex items-center gap-1.5 text-sunu-ink/70">
                <input
                  type="checkbox"
                  checked={m.is_active}
                  onChange={(e) => save.mutate({ id: m.id, is_active: e.target.checked })}
                />
                ouverte à l'adhésion
              </label>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
