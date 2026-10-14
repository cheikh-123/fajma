/**
 * Compte rendu chiffré d'une analyse : valeur, unité, intervalle de référence du laboratoire et repère
 * (bas, élevé, très bas, très élevé). Les lignes hors normes sont signalées par la couleur **et** par
 * le mot : une couleur seule ne se voit pas sur tous les écrans, ni pour tout le monde.
 */
import { AlertTriangle, ArrowDown, ArrowUp } from "lucide-react";
import type { LabValue, ResultFlag } from "@/api/labs";

const FLAG_STYLE: Record<ResultFlag, string> = {
  normal: "text-sunu-ink/70",
  bas: "text-amber-800 dark:text-amber-300",
  haut: "text-amber-800 dark:text-amber-300",
  critique_bas: "text-red-700 dark:text-red-300",
  critique_haut: "text-red-700 dark:text-red-300",
};

function flagIcon(flag: ResultFlag) {
  if (flag === "critique_bas" || flag === "critique_haut")
    return <AlertTriangle className="inline size-3.5" aria-hidden />;
  if (flag === "bas") return <ArrowDown className="inline size-3.5" aria-hidden />;
  if (flag === "haut") return <ArrowUp className="inline size-3.5" aria-hidden />;
  return null;
}

function formatValue(v: LabValue): string {
  if (v.text_value) return v.text_value;
  if (v.value === null) return "—";
  return `${v.value.toLocaleString("fr-FR")}${v.unit ? ` ${v.unit}` : ""}`;
}

function range(v: LabValue): string {
  if (v.ref_low !== null && v.ref_high !== null)
    return `${v.ref_low.toLocaleString("fr-FR")} – ${v.ref_high.toLocaleString("fr-FR")}`;
  if (v.ref_high !== null) return `< ${v.ref_high.toLocaleString("fr-FR")}`;
  if (v.ref_low !== null) return `> ${v.ref_low.toLocaleString("fr-FR")}`;
  return "—";
}

export function LabValuesTable({
  values,
  onPickCode,
}: {
  values: LabValue[];
  /** Clic sur un paramètre : ouvrir sa courbe d'évolution (facultatif). */
  onPickCode?: (code: string) => void;
}) {
  if (!values.length) return null;
  const groups = [...new Set(values.map((v) => v.group_label || "Résultats"))];
  const abnormal = values.filter((v) => v.abnormal);
  return (
    <div className="mt-3">
      <p className="text-xs font-semibold text-sunu-ink/70">
        {values.length} paramètre{values.length > 1 ? "s" : ""} ·{" "}
        {abnormal.length
          ? `${abnormal.length} hors normes : ${abnormal.map((v) => v.label).join(", ")}`
          : "tout est dans les normes"}
      </p>
      {groups.map((group) => (
        <div key={group} className="mt-2 overflow-x-auto">
          <p className="text-[11px] font-bold uppercase tracking-wider text-sunu-green">{group}</p>
          <table className="mt-1 w-full min-w-[22rem] text-xs">
            <thead>
              <tr className="text-left text-sunu-ink/50">
                <th className="py-1 font-semibold">Analyse</th>
                <th className="py-1 font-semibold">Résultat</th>
                <th className="py-1 font-semibold">Normes</th>
              </tr>
            </thead>
            <tbody>
              {values
                .filter((v) => (v.group_label || "Résultats") === group)
                .map((v) => (
                  <tr key={v.id} className="border-t border-sunu-line align-top">
                    <td className="py-1.5 pr-2 text-sunu-dark">
                      {onPickCode && v.kind === "number" ? (
                        <button
                          type="button"
                          onClick={() => onPickCode(v.code)}
                          className="text-left font-medium text-sunu-green hover:underline"
                        >
                          {v.label}
                        </button>
                      ) : (
                        v.label
                      )}
                      {v.comment && <span className="block text-sunu-ink/55">{v.comment}</span>}
                    </td>
                    <td className={`py-1.5 pr-2 font-bold ${FLAG_STYLE[v.flag]}`}>
                      {formatValue(v)}
                      {v.abnormal && (
                        <span className="ml-1 whitespace-nowrap font-semibold">
                          {flagIcon(v.flag)} {v.flag_label}
                        </span>
                      )}
                    </td>
                    <td className="py-1.5 text-sunu-ink/55">{range(v)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      ))}
      <p className="mt-2 text-[11px] text-sunu-ink/50">
        Les normes affichées sont celles du laboratoire qui a réalisé l'analyse. Seul votre médecin
        peut interpréter ces résultats : une valeur hors normes n'est pas forcément une maladie.
      </p>
    </div>
  );
}
