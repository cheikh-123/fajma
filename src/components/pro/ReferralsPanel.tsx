/**
 * Espace médecin, onglet « Références » : les patients qu'on m'adresse (à recevoir, puis à répondre
 * par une contre-référence) et les lettres que j'ai envoyées (avec la réponse quand elle revient, ou
 * sa saisie si elle est revenue sur papier).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowDownLeft, ArrowUpRight, CheckCheck, FileDown, Inbox, Share2, X } from "lucide-react";
import { toast } from "sonner";
import {
  answerReferral,
  cancelReferral,
  listReferrals,
  markReferralReceived,
  recordPaperAnswer,
  type Referral,
  type ReferralAnswer,
} from "@/api/referrals";
import { downloadPdf } from "@/lib/download";
import { formatDate } from "@/lib/datetime";

const field = "w-full rounded-lg border border-sunu-line bg-sunu-card px-2 py-1.5 text-xs";

const URGENCY_CLS: Record<Referral["urgency"], string> = {
  programmee: "bg-sunu-surface text-sunu-ink/60",
  rapide: "bg-amber-100 text-amber-800",
  urgente: "bg-red-100 text-red-700",
};

async function download(referral: Referral) {
  const { buildReferralPdf } = await import("@/lib/referral-pdf");
  downloadPdf(await buildReferralPdf(referral), `reference-${referral.reference}.pdf`);
}

export function ReferralsPanel() {
  const [sens, setSens] = useState<"recus" | "envoyes">("recus");
  const { data, isPending } = useQuery({
    queryKey: ["referrals", sens],
    queryFn: () => listReferrals(sens),
  });
  return (
    <section className="rounded-2xl border border-sunu-line bg-sunu-card p-5">
      <h2 className="flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <Share2 className="size-5 text-sunu-green" /> Références
      </h2>
      <p className="mt-1 text-sm text-sunu-ink/60">
        Les patients qu'on vous adresse et ceux que vous adressez. Répondre par une contre-référence
        permet au soignant qui a envoyé le patient de poursuivre le suivi.
      </p>
      <div className="mt-3 flex gap-1 rounded-lg bg-sunu-surface p-1 text-xs">
        {(
          [
            ["recus", "Patients adressés", ArrowDownLeft],
            ["envoyes", "Mes références", ArrowUpRight],
          ] as const
        ).map(([value, label, Icon]) => (
          <button
            key={value}
            type="button"
            onClick={() => setSens(value)}
            className={`flex flex-1 items-center justify-center gap-1 rounded-md px-2 py-1 font-semibold ${
              sens === value ? "bg-sunu-green text-white" : "text-sunu-ink/70"
            }`}
          >
            <Icon className="size-3.5" /> {label}
          </button>
        ))}
      </div>
      {isPending ? (
        <div className="mt-3 h-20 animate-pulse rounded-lg bg-sunu-surface" aria-hidden />
      ) : (data ?? []).length === 0 ? (
        <p className="mt-4 flex items-center gap-2 rounded-lg bg-sunu-surface p-3 text-sm text-sunu-ink/60">
          <Inbox className="size-4" />
          {sens === "recus"
            ? "Aucun patient ne vous est adressé pour l'instant."
            : "Vous n'avez adressé aucun patient."}
        </p>
      ) : (
        <ul className="mt-3 space-y-3">
          {(data ?? []).map((r) => (
            <ReferralCard key={r.id} referral={r} mine={sens === "envoyes"} />
          ))}
        </ul>
      )}
    </section>
  );
}

function ReferralCard({ referral: r, mine }: { referral: Referral; mine: boolean }) {
  const qc = useQueryClient();
  const [answering, setAnswering] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["referrals"] });
  const receive = useMutation({
    mutationFn: () => markReferralReceived(r.id),
    onSuccess: refresh,
    onError: (e) => toast.error(e.message),
  });
  const cancel = useMutation({
    mutationFn: () => cancelReferral(r.id),
    onSuccess: () => {
      toast.success("Lettre annulée");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <li className="rounded-xl border border-sunu-line p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-bold text-sunu-dark">
            {r.subject_name}
            {r.for_relative ? ` (${r.for_relative})` : ""}
          </p>
          <p className="text-xs text-sunu-ink/60">
            {mine ? `vers ${r.destination}` : `de ${r.from_doctor.full_name}`}
            {r.to_specialty ? ` · ${r.to_specialty}` : ""} · {r.to_level_label}
            {r.to_city ? ` · ${r.to_city}` : ""}
          </p>
          <p className="text-xs text-sunu-ink/50">
            {r.reference} · {formatDate(r.created_at)}
            {r.patient?.phone ? ` · ${r.patient.phone}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${URGENCY_CLS[r.urgency]}`}
          >
            {r.urgency_label}
          </span>
          <span className="rounded-full bg-sunu-green-soft px-2 py-0.5 text-[11px] font-bold text-sunu-green">
            {r.status_label}
          </span>
        </div>
      </div>

      <p className="mt-2 font-medium text-sunu-dark">{r.reason}</p>
      <p className="mt-1 whitespace-pre-wrap text-xs text-sunu-ink/80">{r.summary}</p>
      {r.done && (
        <p className="mt-1 whitespace-pre-wrap text-xs text-sunu-ink/70">
          <b>Déjà fait :</b> {r.done}
        </p>
      )}
      {r.question && (
        <p className="mt-1 text-xs font-semibold text-sunu-green">Demande : {r.question}</p>
      )}
      {r.documents.length > 0 && (
        <div className="mt-1 flex flex-wrap gap-2">
          {r.documents.map((d) => (
            <a
              key={d.id}
              href={d.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs font-semibold text-sunu-green hover:underline"
            >
              {d.title}
            </a>
          ))}
        </div>
      )}

      {r.answer && (
        <div className="mt-2 rounded-lg bg-sunu-surface p-2.5 text-xs">
          <p className="font-bold uppercase tracking-wider text-sunu-green">
            Contre-référence{r.answer.on_paper ? " (rapportée sur papier)" : ""}
          </p>
          {r.answer.diagnosis && (
            <p className="mt-1 text-sunu-dark">
              <b>Diagnostic :</b> {r.answer.diagnosis}
            </p>
          )}
          <p className="mt-1 whitespace-pre-wrap text-sunu-ink/80">{r.answer.body}</p>
          {r.answer.treatment && (
            <p className="mt-1 whitespace-pre-wrap text-sunu-ink/80">
              <b>Traitement :</b> {r.answer.treatment}
            </p>
          )}
          {r.answer.followup && (
            <p className="mt-1 font-semibold text-sunu-green">À poursuivre : {r.answer.followup}</p>
          )}
          <p className="mt-1 text-sunu-ink/50">
            {r.answer.doctor ?? "—"}
            {r.answered_at ? ` · ${formatDate(r.answered_at)}` : ""}
          </p>
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => download(r)}
          className="flex items-center gap-1 text-xs font-semibold text-sunu-green hover:underline"
        >
          <FileDown className="size-3.5" /> PDF
        </button>
        {!mine && r.status === "sent" && (
          <button
            type="button"
            onClick={() => receive.mutate()}
            disabled={receive.isPending}
            className="flex items-center gap-1 rounded-lg border border-sunu-line px-2.5 py-1 text-xs font-semibold text-sunu-ink/70 disabled:opacity-50"
          >
            <CheckCheck className="size-3.5" /> Accuser réception
          </button>
        )}
        {!mine && r.status !== "answered" && (
          <button
            type="button"
            onClick={() => setAnswering(!answering)}
            className="rounded-lg bg-sunu-green px-2.5 py-1 text-xs font-semibold text-white"
          >
            {answering ? "Annuler" : "Répondre (contre-référence)"}
          </button>
        )}
        {mine && r.status !== "answered" && (
          <>
            <button
              type="button"
              onClick={() => setAnswering(!answering)}
              className="rounded-lg border border-sunu-green px-2.5 py-1 text-xs font-semibold text-sunu-green"
            >
              {answering ? "Annuler" : "Saisir la réponse reçue sur papier"}
            </button>
            <button
              type="button"
              onClick={() => cancel.mutate()}
              disabled={cancel.isPending}
              className="flex items-center gap-1 text-xs text-sunu-ink/50 hover:text-red-600 disabled:opacity-50"
            >
              <X className="size-3.5" /> Annuler la lettre
            </button>
          </>
        )}
      </div>

      {answering && (
        <AnswerForm
          referralId={r.id}
          onPaper={mine}
          onDone={() => {
            setAnswering(false);
            refresh();
          }}
        />
      )}
    </li>
  );
}

function AnswerForm({
  referralId,
  onPaper,
  onDone,
}: {
  referralId: string;
  /** Saisie par le référent d'une réponse revenue sur papier, au lieu de la réponse du confrère. */
  onPaper: boolean;
  onDone: () => void;
}) {
  const [form, setForm] = useState<ReferralAnswer>({ answer_body: "" });
  const save = useMutation({
    mutationFn: () =>
      onPaper ? recordPaperAnswer(referralId, form) : answerReferral(referralId, form),
    onSuccess: () => {
      toast.success(
        onPaper ? "Réponse enregistrée dans le dossier" : "Contre-référence envoyée au confrère",
      );
      onDone();
    },
    onError: (e) => toast.error(e.message),
  });
  const set = (patch: Partial<ReferralAnswer>) => setForm({ ...form, ...patch });
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
      className="mt-2 grid gap-1.5 rounded-lg border border-sunu-line p-2.5"
    >
      <input
        value={form.answer_diagnosis ?? ""}
        onChange={(e) => set({ answer_diagnosis: e.target.value })}
        maxLength={300}
        placeholder="Diagnostic retenu"
        aria-label="Diagnostic retenu"
        className={field}
      />
      <textarea
        required
        minLength={onPaper ? 5 : 10}
        rows={3}
        value={form.answer_body}
        onChange={(e) => set({ answer_body: e.target.value })}
        placeholder="Ce qui a été trouvé et fait (examens, gestes, hospitalisation…)"
        aria-label="Ce qui a été trouvé et fait"
        className={field}
      />
      <textarea
        rows={2}
        value={form.answer_treatment ?? ""}
        onChange={(e) => set({ answer_treatment: e.target.value })}
        placeholder="Traitement institué"
        aria-label="Traitement institué"
        className={field}
      />
      <input
        value={form.answer_followup ?? ""}
        onChange={(e) => set({ answer_followup: e.target.value })}
        maxLength={300}
        placeholder="À poursuivre par le médecin référent (le point le plus utile)"
        aria-label="À poursuivre"
        className={field}
      />
      <button
        disabled={save.isPending}
        className="justify-self-start rounded-lg bg-sunu-green px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
      >
        Enregistrer
      </button>
    </form>
  );
}
