/**
 * Dossier du patient : adhérer à la CMU (ou la renouveler) et payer la cotisation par mobile money.
 *
 * Deux choses sont dites sans détour, parce qu'elles décident de tout pour le ménage :
 * - le montant exact (cotisation par personne × nombre de personnes), avant de payer ;
 * - la période d'observation : une adhésion payée aujourd'hui ne couvre pas les soins de demain.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { BadgeCheck, Clock, Info, ShieldPlus, Users } from "lucide-react";
import { toast } from "sonner";
import { askCmu, listMutuelles, listMyCmu, refreshCmu, type CmuEnrollment } from "@/api/insurance";
import { listMyRelatives } from "@/api/patient";
import { formatDate } from "@/lib/datetime";

const input = "rounded-lg border border-sunu-line bg-sunu-card px-3 py-2 text-sm";

const francs = (n: number) => `${n.toLocaleString("fr-FR")} F`;

const STATUS_CLS: Record<CmuEnrollment["status"], string> = {
  pending: "bg-amber-100 text-amber-800",
  paid: "bg-sunu-teal/15 text-sunu-teal",
  active: "bg-sunu-green-soft text-sunu-green",
  refused: "bg-red-100 text-red-700",
  failed: "bg-sunu-surface text-sunu-ink/60",
};

export function CmuSection() {
  const qc = useQueryClient();
  const { data: mine } = useQuery({ queryKey: ["my-cmu"], queryFn: listMyCmu });
  const { data: relatives } = useQuery({
    queryKey: ["my-relatives"],
    queryFn: () => listMyRelatives(),
  });
  const [open, setOpen] = useState(false);
  const [commune, setCommune] = useState("");
  const [mutuelleId, setMutuelleId] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const { data: mutuelles } = useQuery({
    queryKey: ["mutuelles", commune],
    queryFn: () => listMutuelles({ commune }),
    enabled: open,
  });
  const chosen = mutuelles?.find((m) => m.id === mutuelleId);
  const active = mine?.find((e) => e.status === "active");
  const pending = mine?.find((e) => e.status === "pending");
  const renewing = Boolean(active?.renewable);

  // Retour de la page de paiement (/dossier?cmu=…) : on relit l'état chez l'opérateur.
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("cmu");
    if (!id) return;
    refreshCmu(id)
      .then((e) => {
        if (e.status === "paid")
          toast.success("Cotisation reçue : votre demande est transmise à la mutuelle.");
        qc.invalidateQueries({ queryKey: ["my-cmu"] });
      })
      .catch(() => undefined);
  }, [qc]);

  const ask = useMutation({
    mutationFn: () =>
      askCmu({
        mutuelle_id: mutuelleId,
        relative_ids: picked.length ? picked : undefined,
        kind: renewing ? "renouvellement" : "adhesion",
      }),
    onSuccess: (e) => {
      qc.invalidateQueries({ queryKey: ["my-cmu"] });
      if (e.checkout_url) window.location.href = e.checkout_url;
    },
    onError: (err) => toast.error(err.message),
  });

  const people = 1 + picked.length;
  const total = chosen ? chosen.annual_contribution * people : 0;

  return (
    <section id="cmu" className="scroll-mt-6 rounded-2xl border border-sunu-line bg-sunu-card p-5">
      <h2 className="flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <ShieldPlus className="size-5 text-sunu-green" /> Couverture maladie universelle (CMU)
      </h2>
      <p className="mt-1 text-sm text-sunu-ink/60">
        Adhérez à une mutuelle de santé de votre commune et payez la cotisation annuelle du ménage
        par Wave, Orange Money ou Free Money. Fajma transmet votre demande à la mutuelle, qui
        délivre votre numéro d'adhérent ; votre prise en charge est ensuite proposée automatiquement
        à chaque rendez-vous.
      </p>

      {(mine ?? []).length > 0 && (
        <ul className="mt-4 grid gap-2">
          {(mine ?? []).map((e) => (
            <li key={e.id} className="rounded-xl border border-sunu-line p-3 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <div>
                  <p className="font-bold text-sunu-dark">{e.mutuelle.name}</p>
                  <p className="text-xs text-sunu-ink/60">
                    {e.kind_label} · {e.people_count} personne(s) · {francs(e.amount)} · réf.{" "}
                    {e.reference}
                  </p>
                </div>
                <span
                  className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${STATUS_CLS[e.status]}`}
                >
                  {e.status_label}
                </span>
              </div>

              {e.status === "active" && (
                <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
                  {e.covering ? (
                    <BadgeCheck className="size-4 text-sunu-green" />
                  ) : (
                    <Clock className="size-4 text-amber-700" />
                  )}
                  <span className="font-semibold text-sunu-dark">
                    N° adhérent {e.member_number}
                  </span>
                  <span className="text-sunu-ink/70">
                    prise en charge à {e.mutuelle.coverage_percent} %
                  </span>
                  <span
                    className={
                      e.covering ? "text-sunu-green" : "text-amber-800 dark:text-amber-300"
                    }
                  >
                    {e.covering
                      ? `jusqu'au ${formatDate(e.valid_until!)}`
                      : `à partir du ${formatDate(e.valid_from!)} (période d'observation)`}
                  </span>
                </p>
              )}
              {e.status === "paid" && (
                <p className="mt-1.5 text-xs text-sunu-ink/70">
                  Cotisation reçue{e.receipt_number ? ` (reçu ${e.receipt_number})` : ""}. Votre
                  demande est transmise à la mutuelle : vous recevrez votre numéro d'adhérent.
                </p>
              )}
              {e.status === "refused" && e.refusal_reason && (
                <p className="mt-1.5 text-xs text-red-700">{e.refusal_reason}</p>
              )}
              {e.status === "pending" && e.checkout_url && (
                <a
                  href={e.checkout_url}
                  className="mt-1.5 inline-block text-xs font-semibold text-sunu-green hover:underline"
                >
                  Terminer le paiement de {francs(e.amount)}
                </a>
              )}
              {e.status === "active" && e.days_until_end !== null && e.days_until_end <= 60 && (
                <p className="mt-1.5 text-xs font-semibold text-amber-800 dark:text-amber-300">
                  {e.days_until_end > 0
                    ? `Se termine dans ${e.days_until_end} jours : renouvelez pour ne pas perdre la prise en charge.`
                    : "Adhésion terminée : renouvelez-la."}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}

      {!open ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          disabled={Boolean(pending)}
          className="mt-4 rounded-lg bg-sunu-green px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          {pending
            ? "Une demande attend votre paiement"
            : renewing
              ? "Renouveler mon adhésion"
              : "Adhérer à la CMU"}
        </button>
      ) : (
        <form
          onSubmit={(ev) => {
            ev.preventDefault();
            if (!mutuelleId) return toast.error("Choisissez votre mutuelle");
            ask.mutate();
          }}
          className="mt-4 grid gap-3 rounded-xl border border-sunu-line p-3"
        >
          <label className="text-xs font-semibold text-sunu-ink/60">
            Ma commune
            <input
              value={commune}
              onChange={(e) => setCommune(e.target.value)}
              placeholder="Grand-Yoff, Pikine, Mbour…"
              className={`mt-0.5 w-full ${input}`}
            />
          </label>
          <label className="text-xs font-semibold text-sunu-ink/60">
            Mutuelle de santé
            <select
              value={mutuelleId}
              onChange={(e) => setMutuelleId(e.target.value)}
              className={`mt-0.5 w-full ${input}`}
            >
              <option value="">— Choisir —</option>
              {(mutuelles ?? []).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name} — {m.commune} ({francs(m.annual_contribution)} par personne et par an)
                </option>
              ))}
            </select>
          </label>
          {(mutuelles ?? []).length === 0 && (
            <p className="text-xs text-sunu-ink/55">
              Aucune mutuelle partenaire dans cette commune pour l'instant.
            </p>
          )}

          {(relatives ?? []).length > 0 && (
            <fieldset>
              <legend className="flex items-center gap-1.5 text-xs font-semibold text-sunu-ink/60">
                <Users className="size-3.5" /> Personnes à couvrir (vous êtes compris)
              </legend>
              <div className="mt-1 grid gap-0.5 text-sm">
                {(relatives ?? []).map((r) => (
                  <label key={r.id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={picked.includes(r.id)}
                      onChange={(e) =>
                        setPicked(
                          e.target.checked ? [...picked, r.id] : picked.filter((x) => x !== r.id),
                        )
                      }
                    />
                    {r.full_name}
                    {r.birth_date ? ` (né(e) le ${formatDate(r.birth_date)})` : ""}
                  </label>
                ))}
              </div>
            </fieldset>
          )}

          {chosen && (
            <div className="rounded-lg bg-sunu-surface p-3 text-sm">
              <p className="font-bold text-sunu-dark">
                À payer : {francs(total)}
                <span className="font-normal text-sunu-ink/60">
                  {" "}
                  ({francs(chosen.annual_contribution)} × {people} personne(s), pour 12 mois)
                </span>
              </p>
              <p className="mt-1 flex gap-2 text-xs text-sunu-ink/70">
                <Info className="size-4 shrink-0 text-sunu-green" />
                {renewing
                  ? "Renouvellement : la prise en charge continue sans interruption."
                  : chosen.waiting_period_days > 0
                    ? `Période d'observation : les soins seront pris en charge à partir de ${chosen.waiting_period_days} jours après le paiement. C'est la règle de la mutuelle, pas une attente de Fajma.`
                    : "Prise en charge dès la validation par la mutuelle."}
              </p>
              <p className="mt-1 text-xs text-sunu-ink/55">
                Prise en charge à {chosen.coverage_percent} % des actes conventionnés.
              </p>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            <button
              disabled={ask.isPending}
              className="rounded-lg bg-sunu-green px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
            >
              {ask.isPending
                ? "Ouverture du paiement…"
                : `Payer ${chosen ? francs(total) : "la cotisation"}`}
            </button>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="px-2 text-sm text-sunu-ink/60"
            >
              Annuler
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
