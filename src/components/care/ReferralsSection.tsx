/**
 * Dossier du patient : les lettres par lesquelles un médecin l'adresse à un confrère ou à un hôpital,
 * et la réponse (contre-référence) quand elle arrive. Le PDF est fait pour être imprimé et emporté :
 * beaucoup de structures travaillent encore sur papier.
 */
import { useQuery } from "@tanstack/react-query";
import { FileDown, Share2 } from "lucide-react";
import { listMyReferrals, type Referral } from "@/api/referrals";
import { downloadPdf } from "@/lib/download";
import { formatDate } from "@/lib/datetime";

const URGENCY_CLS: Record<Referral["urgency"], string> = {
  programmee: "bg-sunu-surface text-sunu-ink/60",
  rapide: "bg-amber-100 text-amber-800",
  urgente: "bg-red-100 text-red-700",
};

async function download(referral: Referral) {
  const { buildReferralPdf } = await import("@/lib/referral-pdf");
  downloadPdf(await buildReferralPdf(referral), `reference-${referral.reference}.pdf`);
}

export function ReferralsSection() {
  const { data } = useQuery({ queryKey: ["my-referrals"], queryFn: listMyReferrals });
  if (!data?.length) return null;
  return (
    <section id="references" className="scroll-mt-6">
      <h2 className="mb-3 flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <Share2 className="size-5 text-sunu-green" /> Lettres de référence ({data.length})
      </h2>
      <div className="grid gap-3">
        {data.map((r) => (
          <article
            key={r.id}
            className="rounded-xl border border-sunu-line bg-sunu-card p-5 text-sm"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-sunu-green">
                  {r.from_doctor.full_name} · {formatDate(r.created_at)}
                  {r.for_relative ? ` · pour ${r.for_relative}` : ""}
                </p>
                <p className="mt-1 font-bold text-sunu-dark">Vers {r.destination}</p>
                <p className="text-xs text-sunu-ink/60">
                  {[r.to_specialty, r.to_level_label, r.to_city].filter(Boolean).join(" · ")}
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <span
                  className={`rounded-full px-2.5 py-1 text-[11px] font-bold ${URGENCY_CLS[r.urgency]}`}
                >
                  {r.urgency_label}
                </span>
                <span className="rounded-full bg-sunu-green-soft px-2.5 py-1 text-[11px] font-bold text-sunu-green">
                  {r.status_label}
                </span>
              </div>
            </div>
            <p className="mt-2 font-medium text-sunu-dark">{r.reason}</p>
            <p className="mt-2 text-xs text-sunu-ink/55">
              Lettre à présenter : <b>{r.reference}</b>
            </p>
            {r.answer && (
              <div className="mt-3 rounded-lg bg-sunu-surface p-3 text-xs">
                <p className="font-bold uppercase tracking-wider text-sunu-green">
                  Réponse du médecin consulté
                </p>
                {r.answer.diagnosis && (
                  <p className="mt-1 text-sunu-dark">
                    <b>Diagnostic :</b> {r.answer.diagnosis}
                  </p>
                )}
                <p className="mt-1 whitespace-pre-wrap text-sunu-ink/80">{r.answer.body}</p>
                {r.answer.followup && (
                  <p className="mt-1 font-semibold text-sunu-green">
                    À poursuivre avec {r.from_doctor.full_name} : {r.answer.followup}
                  </p>
                )}
                <p className="mt-1 text-sunu-ink/50">
                  {r.answer.doctor ?? "—"}
                  {r.answered_at ? ` · ${formatDate(r.answered_at)}` : ""}
                </p>
              </div>
            )}
            <button
              type="button"
              onClick={() => download(r)}
              className="mt-3 flex items-center gap-1.5 text-xs font-semibold text-sunu-green hover:underline"
            >
              <FileDown className="size-4" /> Télécharger la lettre (PDF à emporter)
            </button>
          </article>
        ))}
      </div>
    </section>
  );
}
