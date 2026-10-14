/**
 * Saisie du compte rendu chiffré par le laboratoire : les analyses demandées par le médecin sont déjà
 * là, avec l'unité et l'intervalle de référence proposés (adaptés au sexe du patient quand il compte).
 * Le biologiste corrige les bornes si son automate en a d'autres — ce sont les siennes qui sont
 * enregistrées avec le résultat.
 *
 * Enregistrer en brouillon ne prévient personne ; « Valider et envoyer » clôt la demande, informe le
 * patient et le médecin, et alerte le prescripteur si une valeur est critique.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ClipboardList, Loader2, Plus, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";
import {
  enterLabValues,
  getAnalytes,
  type Analyte,
  type LabOrder,
  type LabValueInput,
} from "@/api/labs";

type Row = {
  code: string;
  value: string;
  text_value: string;
  ref_low: string;
  ref_high: string;
  comment: string;
  abnormal: boolean;
};

const field = "rounded-lg border border-sunu-line bg-sunu-card px-2 py-1 text-xs";

const emptyRow = (code: string): Row => ({
  code,
  value: "",
  text_value: "",
  ref_low: "",
  ref_high: "",
  comment: "",
  abnormal: false,
});

export function ResultEntry({ order }: { order: LabOrder }) {
  const qc = useQueryClient();
  const { data: catalog } = useQuery({
    queryKey: ["analytes"],
    queryFn: getAnalytes,
    staleTime: Infinity,
  });
  const byCode = useMemo(
    () => new Map((catalog?.analytes ?? []).map((a) => [a.code, a])),
    [catalog],
  );
  const female = order.patient?.sex === "F";
  const bounds = (a: Analyte): [string, string] => {
    const low = female && (a.low_f !== null || a.high_f !== null) ? a.low_f : a.low;
    const high = female && (a.low_f !== null || a.high_f !== null) ? a.high_f : a.high;
    return [low === null ? "" : String(low), high === null ? "" : String(high)];
  };
  // Premier affichage : les valeurs déjà saisies, sinon les analyses demandées par le médecin.
  const [rows, setRows] = useState<Row[]>(() =>
    order.values.length
      ? order.values.map((v) => ({
          code: v.code,
          value: v.value === null ? "" : String(v.value),
          text_value: v.text_value ?? "",
          ref_low: v.ref_low === null ? "" : String(v.ref_low),
          ref_high: v.ref_high === null ? "" : String(v.ref_high),
          comment: v.comment ?? "",
          abnormal: v.abnormal,
        }))
      : order.requested.map(emptyRow),
  );
  const [note, setNote] = useState(order.result_note ?? "");
  const [picked, setPicked] = useState("");
  const [panel, setPanel] = useState("");

  const set = (i: number, patch: Partial<Row>) =>
    setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const addCodes = (codes: string[]) => {
    const known = new Set(rows.map((r) => r.code));
    const added = codes.filter((c) => !known.has(c) && byCode.has(c));
    if (!added.length) return toast.info("Ces analyses sont déjà dans la liste");
    setRows([...rows, ...added.map(emptyRow)]);
  };

  const save = useMutation({
    mutationFn: (final: boolean) => {
      const values: LabValueInput[] = rows.map((r) => {
        const a = byCode.get(r.code)!;
        return a.kind === "qualitative"
          ? {
              code: r.code,
              text_value: r.text_value,
              comment: r.comment || undefined,
              abnormal: r.abnormal,
            }
          : {
              code: r.code,
              value: r.value.replace(",", "."),
              ref_low: r.ref_low === "" ? null : r.ref_low.replace(",", "."),
              ref_high: r.ref_high === "" ? null : r.ref_high.replace(",", "."),
              comment: r.comment || undefined,
            };
      });
      return enterLabValues(order.id, { values, note: note || undefined, final });
    },
    onSuccess: (o, final) => {
      qc.invalidateQueries({ queryKey: ["lab-dashboard"] });
      const abnormal = o.values.filter((v) => v.abnormal).length;
      toast.success(
        final
          ? `Compte rendu envoyé${abnormal ? ` · ${abnormal} valeur(s) hors normes signalée(s)` : ""}`
          : "Brouillon enregistré (personne n'est prévenu)",
      );
    },
    onError: (e) => toast.error(e.message),
  });

  if (!catalog) return <Loader2 className="size-4 animate-spin text-sunu-ink/40" />;

  return (
    <div className="mt-2 rounded-lg border border-sunu-line p-2">
      <p className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-sunu-green">
        <ClipboardList className="size-3.5" /> Compte rendu chiffré
      </p>
      {rows.length === 0 && (
        <p className="mt-1 text-xs text-sunu-ink/55">
          Le médecin n'a pas coché de bilan : ajoutez les analyses réalisées ci-dessous.
        </p>
      )}
      <ul className="mt-2 space-y-1.5">
        {rows.map((r, i) => {
          const a = byCode.get(r.code);
          if (!a) return null;
          return (
            <li key={r.code} className="rounded-lg bg-sunu-surface p-2">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="min-w-0 flex-1 text-xs font-semibold text-sunu-dark">
                  {a.label}
                  {a.unit ? <span className="text-sunu-ink/55"> ({a.unit})</span> : null}
                </span>
                {a.kind === "qualitative" ? (
                  <>
                    <select
                      value={r.text_value}
                      onChange={(e) => set(i, { text_value: e.target.value })}
                      aria-label={`Résultat : ${a.label}`}
                      className={field}
                    >
                      <option value="">— Choisir —</option>
                      {a.options.map((o) => (
                        <option key={o} value={o}>
                          {o}
                        </option>
                      ))}
                    </select>
                    <label className="flex items-center gap-1 text-[11px] text-sunu-ink/70">
                      <input
                        type="checkbox"
                        checked={r.abnormal}
                        onChange={(e) => set(i, { abnormal: e.target.checked })}
                      />
                      anormal
                    </label>
                  </>
                ) : (
                  <>
                    <input
                      inputMode="decimal"
                      value={r.value}
                      onChange={(e) => set(i, { value: e.target.value })}
                      placeholder="Valeur"
                      aria-label={`Valeur : ${a.label}`}
                      className={`w-20 ${field}`}
                    />
                    <span className="text-[11px] text-sunu-ink/50">normes</span>
                    <input
                      inputMode="decimal"
                      value={r.ref_low}
                      onChange={(e) => set(i, { ref_low: e.target.value })}
                      placeholder={bounds(a)[0] || "min"}
                      aria-label={`Borne basse : ${a.label}`}
                      className={`w-16 ${field}`}
                    />
                    <input
                      inputMode="decimal"
                      value={r.ref_high}
                      onChange={(e) => set(i, { ref_high: e.target.value })}
                      placeholder={bounds(a)[1] || "max"}
                      aria-label={`Borne haute : ${a.label}`}
                      className={`w-16 ${field}`}
                    />
                  </>
                )}
                <button
                  type="button"
                  onClick={() => setRows(rows.filter((_, j) => j !== i))}
                  aria-label={`Retirer ${a.label}`}
                  className="text-sunu-ink/40 hover:text-red-600"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
              <input
                value={r.comment}
                onChange={(e) => set(i, { comment: e.target.value })}
                placeholder={a.note || "Commentaire (facultatif)"}
                aria-label={`Commentaire : ${a.label}`}
                className={`mt-1 w-full ${field}`}
              />
            </li>
          );
        })}
      </ul>

      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <select
          value={panel}
          onChange={(e) => {
            setPanel("");
            const p = catalog.panels.find((x) => x.code === e.target.value);
            if (p) addCodes(p.analytes);
          }}
          aria-label="Ajouter un bilan complet"
          className={field}
        >
          <option value="">+ Bilan complet…</option>
          {catalog.panels.map((p) => (
            <option key={p.code} value={p.code}>
              {p.label}
            </option>
          ))}
        </select>
        <select
          value={picked}
          onChange={(e) => setPicked(e.target.value)}
          aria-label="Analyse à ajouter"
          className={`min-w-0 flex-1 ${field}`}
        >
          <option value="">Ajouter une analyse…</option>
          {catalog.groups.map((g) => (
            <optgroup key={g.code} label={g.label}>
              {catalog.analytes
                .filter((a) => a.group === g.code)
                .map((a) => (
                  <option key={a.code} value={a.code}>
                    {a.label}
                  </option>
                ))}
            </optgroup>
          ))}
        </select>
        <button
          type="button"
          onClick={() => {
            if (picked) addCodes([picked]);
            setPicked("");
          }}
          className="flex items-center gap-1 rounded-lg border border-sunu-line px-2 py-1 text-xs font-semibold text-sunu-green"
        >
          <Plus className="size-3.5" /> Ajouter
        </button>
      </div>

      <input
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Conclusion du biologiste (facultatif)"
        aria-label="Conclusion du biologiste"
        className={`mt-2 w-full ${field}`}
      />
      <div className="mt-2 flex flex-wrap gap-1.5">
        <button
          type="button"
          onClick={() => save.mutate(false)}
          disabled={save.isPending || rows.length === 0}
          className="rounded-lg border border-sunu-line px-3 py-1.5 text-xs font-semibold text-sunu-ink/70 disabled:opacity-50"
        >
          Enregistrer en brouillon
        </button>
        <button
          type="button"
          onClick={() => save.mutate(true)}
          disabled={save.isPending || rows.length === 0}
          className="flex items-center gap-1 rounded-lg bg-sunu-green px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
        >
          {save.isPending ? (
            <Loader2 className="size-3.5 animate-spin" />
          ) : (
            <Send className="size-3.5" />
          )}{" "}
          Valider et envoyer
        </button>
      </div>
    </div>
  );
}
