/**
 * Adresser un patient : lettre de référence rédigée à l'issue de la consultation. Le destinataire est
 * soit un confrère inscrit sur Fajma (il la reçoit dans son espace, avec les documents joints), soit
 * une structure nommée librement — la lettre est alors le papier que le patient emporte.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Send, Share2 } from "lucide-react";
import { toast } from "sonner";
import {
  createReferral,
  getReferralTargets,
  type ReferralLevel,
  type ReferralUrgency,
} from "@/api/referrals";
import { getPatientFile } from "@/api/doctor";

const field = "rounded-lg border border-sunu-line bg-sunu-card px-3 py-2 text-sm";

export function ReferralAction({
  appointmentId,
  patientId,
}: {
  appointmentId: string;
  patientId?: string | null;
}) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [toDoctor, setToDoctor] = useState("");
  const [structure, setStructure] = useState("");
  const [level, setLevel] = useState<ReferralLevel>("centre");
  const [city, setCity] = useState("");
  const [urgency, setUrgency] = useState<ReferralUrgency>("programmee");
  const [reason, setReason] = useState("");
  const [summary, setSummary] = useState("");
  const [done, setDone] = useState("");
  const [question, setQuestion] = useState("");
  const [docIds, setDocIds] = useState<string[]>([]);
  const [specialty, setSpecialty] = useState("");

  const { data: targets } = useQuery({
    queryKey: ["referral-targets", specialty, city],
    queryFn: () => getReferralTargets({ specialty, city }),
    enabled: open,
  });
  // Documents que le patient a partagés avec moi : seuls ceux-là peuvent être joints.
  const { data: file } = useQuery({
    queryKey: ["patient-file", patientId],
    queryFn: () => getPatientFile({ data: { patient_id: patientId! } }),
    enabled: open && !!patientId,
    staleTime: 60_000,
  });

  const send = useMutation({
    mutationFn: () =>
      createReferral(appointmentId, {
        to_doctor_id: toDoctor || undefined,
        to_structure: toDoctor ? undefined : structure,
        to_level: level,
        to_city: city || undefined,
        urgency,
        reason,
        summary,
        done: done || undefined,
        question: question || undefined,
        document_ids: docIds.length ? docIds : undefined,
      }),
    onSuccess: (r) => {
      toast.success(`Patient adressé à ${r.destination} (réf. ${r.reference})`);
      qc.invalidateQueries({ queryKey: ["referrals"] });
      setOpen(false);
      setReason("");
      setSummary("");
      setDone("");
      setQuestion("");
      setDocIds([]);
    },
    onError: (e) => toast.error(e.message),
  });

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="mt-2 mr-2 inline-flex items-center gap-1 text-xs font-semibold text-sunu-green hover:underline"
      >
        <Share2 className="size-3.5" /> Adresser à un confrère
      </button>
    );
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send.mutate();
      }}
      className="mt-2 grid w-full basis-full gap-2 rounded-lg border border-sunu-line p-3 text-xs"
    >
      <p className="font-bold uppercase tracking-wider text-sunu-green">Lettre de référence</p>

      <div className="grid gap-2 sm:grid-cols-2">
        <label className="font-semibold text-sunu-ink/60">
          Niveau de la structure
          <select
            value={level}
            onChange={(e) => setLevel(e.target.value as ReferralLevel)}
            className={`mt-0.5 w-full ${field}`}
          >
            {(targets?.levels ?? []).map((l) => (
              <option key={l.code} value={l.code}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
        <label className="font-semibold text-sunu-ink/60">
          Délai
          <select
            value={urgency}
            onChange={(e) => setUrgency(e.target.value as ReferralUrgency)}
            className={`mt-0.5 w-full ${field}`}
          >
            {(targets?.urgencies ?? []).map((u) => (
              <option key={u.code} value={u.code}>
                {u.label}
              </option>
            ))}
          </select>
        </label>
        <label className="font-semibold text-sunu-ink/60">
          Ville
          <input
            value={city}
            onChange={(e) => setCity(e.target.value)}
            placeholder="Dakar, Thiès…"
            className={`mt-0.5 w-full ${field}`}
          />
        </label>
        <label className="font-semibold text-sunu-ink/60">
          Spécialité recherchée
          <input
            value={specialty}
            onChange={(e) => setSpecialty(e.target.value)}
            placeholder="cardiologie, pediatrie…"
            className={`mt-0.5 w-full ${field}`}
          />
        </label>
      </div>

      <label className="font-semibold text-sunu-ink/60">
        Confrère inscrit sur Fajma
        <select
          value={toDoctor}
          onChange={(e) => setToDoctor(e.target.value)}
          className={`mt-0.5 w-full ${field}`}
        >
          <option value="">— Aucun : j'écris le nom de la structure —</option>
          {(targets?.doctors ?? []).map((d) => (
            <option key={d.id} value={d.id}>
              {d.full_name}
              {d.specialty ? ` · ${d.specialty}` : ""} · {d.city}
            </option>
          ))}
        </select>
      </label>
      {!toDoctor && (
        <input
          required
          value={structure}
          onChange={(e) => setStructure(e.target.value)}
          maxLength={160}
          placeholder="Nom de la structure (ex. Centre de santé de Mbour)"
          aria-label="Structure destinataire"
          className={field}
        />
      )}

      <input
        required
        minLength={3}
        maxLength={300}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="Motif de la référence (ex. souffle cardiaque à explorer)"
        aria-label="Motif de la référence"
        className={field}
      />
      <textarea
        required
        minLength={10}
        rows={3}
        value={summary}
        onChange={(e) => setSummary(e.target.value)}
        placeholder="Histoire de la maladie et examen clinique"
        aria-label="Histoire et examen clinique"
        className={field}
      />
      <textarea
        rows={2}
        value={done}
        onChange={(e) => setDone(e.target.value)}
        placeholder="Examens et traitements déjà réalisés (facultatif mais précieux : évite de tout refaire)"
        aria-label="Déjà réalisé"
        className={field}
      />
      <input
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        maxLength={300}
        placeholder="Ce que vous attendez du confrère (avis, geste, prise en charge…)"
        aria-label="Ce qui est attendu"
        className={field}
      />

      {(file?.documents ?? []).length > 0 && (
        <fieldset>
          <legend className="font-semibold text-sunu-ink/60">Joindre des documents</legend>
          <div className="mt-1 grid gap-0.5">
            {(file?.documents ?? []).map((d) => (
              <label key={d.id} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={docIds.includes(d.id)}
                  onChange={(e) =>
                    setDocIds(
                      e.target.checked ? [...docIds, d.id] : docIds.filter((x) => x !== d.id),
                    )
                  }
                />
                {d.title}
              </label>
            ))}
          </div>
        </fieldset>
      )}

      <div className="flex gap-2">
        <button
          disabled={send.isPending}
          className="flex items-center gap-1 rounded-lg bg-sunu-green px-3 py-1.5 font-semibold text-white disabled:opacity-50"
        >
          <Send className="size-3.5" /> Adresser le patient
        </button>
        <button type="button" onClick={() => setOpen(false)} className="px-2 text-sunu-ink/60">
          Fermer
        </button>
      </div>
    </form>
  );
}
