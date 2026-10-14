/**
 * Catalogue de l'officine : le pharmacien déclare ses prix et ses disponibilités, présentation par
 * présentation (le générique et les marques du même produit). Ces prix sont ce que les patients voient
 * quand Fajma leur propose l'équivalent le moins cher — personne d'autre ne les fixe.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Check, Pencil, Plus, Tag, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import {
  deleteStockLine,
  getMyStock,
  getPharmacyMedicines,
  saveStockLine,
  type StockLine,
} from "@/api/substitution";
import { formatDate } from "@/lib/datetime";

const box = "rounded-lg border border-sunu-line bg-sunu-card px-2.5 py-1.5 text-sm";

export function StockEditor() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["my-stock"], queryFn: getMyStock });
  const { data: medicines } = useQuery({
    queryKey: ["pharmacy-medicines"],
    queryFn: getPharmacyMedicines,
    staleTime: Infinity,
  });
  const [pharmacyId, setPharmacyId] = useState("");
  const [code, setCode] = useState("");
  const [presentation, setPresentation] = useState("");
  const [price, setPrice] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [editPrice, setEditPrice] = useState("");

  const chosen = useMemo(() => medicines?.find((m) => m.code === code), [medicines, code]);
  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["my-stock"] });
    qc.invalidateQueries({ queryKey: ["pharmacy-dashboard"] });
  };
  const save = useMutation({
    mutationFn: saveStockLine,
    onSuccess: () => {
      invalidate();
      setPrice("");
      setNote("");
      toast.success("Prix enregistré");
    },
    onError: (e) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: deleteStockLine,
    onSuccess: invalidate,
    onError: (e) => toast.error(e.message),
  });
  const toggle = useMutation({
    mutationFn: (line: StockLine) =>
      saveStockLine({
        pharmacy_id: line.pharmacy_id,
        code: line.code,
        presentation: line.presentation,
        price: line.price,
        available: !line.available,
        note: line.note ?? undefined,
      }),
    onSuccess: invalidate,
    onError: (e) => toast.error(e.message),
  });

  const add = () => {
    const amount = Number(price.replace(/[^\d]/g, ""));
    if (!code || !presentation) return toast.error("Choisissez un produit et sa présentation");
    if (!amount) return toast.error("Indiquez le prix de la boîte en F CFA");
    save.mutate({
      pharmacy_id: pharmacyId || data?.pharmacies[0]?.id,
      code,
      presentation,
      price: amount,
      note: note || undefined,
    });
  };

  const stock = data?.stock ?? [];

  return (
    <section className="rounded-2xl border border-sunu-line bg-sunu-card p-5">
      <h2 className="flex items-center gap-2 text-lg font-bold text-sunu-dark">
        <Tag className="size-5 text-sunu-green" /> Mes prix et disponibilités
      </h2>
      <p className="mt-1 text-sm text-sunu-ink/60">
        Déclarez le prix de la boîte pour les produits que vous vendez. Les patients voient alors
        votre officine quand ils cherchent un générique moins cher, et vos ordonnances reçues
        indiquent l'équivalent que vous avez en stock. Un prix non mis à jour depuis 60 jours est
        affiché « à confirmer ».
      </p>

      <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-6">
        {(data?.pharmacies.length ?? 0) > 1 && (
          <label className="text-[11px] font-semibold text-sunu-ink/60 lg:col-span-2">
            Officine
            <select
              value={pharmacyId || data?.pharmacies[0]?.id || ""}
              onChange={(e) => setPharmacyId(e.target.value)}
              className={`mt-0.5 w-full ${box}`}
            >
              {data?.pharmacies.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} — {p.city}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="text-[11px] font-semibold text-sunu-ink/60 lg:col-span-2">
          Produit (dénomination commune)
          <select
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
              setPresentation("");
            }}
            className={`mt-0.5 w-full ${box}`}
          >
            <option value="">— Choisir —</option>
            {medicines?.map((m) => (
              <option key={m.code} value={m.code}>
                {m.dci}
              </option>
            ))}
          </select>
        </label>
        <label className="text-[11px] font-semibold text-sunu-ink/60">
          Présentation
          <select
            value={presentation}
            onChange={(e) => setPresentation(e.target.value)}
            disabled={!chosen}
            className={`mt-0.5 w-full ${box}`}
          >
            <option value="">— Choisir —</option>
            {chosen?.presentations.map((p) => (
              <option key={p.label} value={p.label}>
                {p.label}
                {p.is_generic ? " (générique)" : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="text-[11px] font-semibold text-sunu-ink/60">
          Prix de la boîte (F CFA)
          <input
            inputMode="numeric"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            placeholder="Ex. 1500"
            className={`mt-0.5 w-full ${box}`}
          />
        </label>
        <label className="text-[11px] font-semibold text-sunu-ink/60">
          Précision (facultatif)
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Boîte de 12, sirop 60 ml…"
            className={`mt-0.5 w-full ${box}`}
          />
        </label>
      </div>
      {chosen && (
        <p className="mt-1 text-xs text-sunu-ink/50">
          {chosen.group} · {chosen.forms}
        </p>
      )}
      <button
        type="button"
        onClick={add}
        disabled={save.isPending}
        className="mt-3 flex items-center gap-1.5 rounded-lg bg-sunu-green px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
      >
        <Plus className="size-4" /> Enregistrer ce prix
      </button>

      {stock.length === 0 ? (
        <p className="mt-4 rounded-lg bg-sunu-surface p-3 text-sm text-sunu-ink/60">
          Aucun prix déclaré pour l'instant.
        </p>
      ) : (
        <ul className="mt-4 divide-y divide-sunu-line">
          {stock.map((line) => (
            <li key={line.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2 text-sm">
              <span className="font-semibold text-sunu-dark">{line.presentation}</span>
              {line.is_generic ? (
                <span className="rounded bg-sunu-green/15 px-1.5 py-0.5 text-[10px] font-bold text-sunu-green">
                  générique
                </span>
              ) : (
                <span className="text-xs text-sunu-ink/60">marque de {line.dci}</span>
              )}
              {editing === line.id ? (
                <>
                  <input
                    inputMode="numeric"
                    value={editPrice}
                    onChange={(e) => setEditPrice(e.target.value)}
                    aria-label={`Nouveau prix de ${line.presentation}`}
                    className={`w-24 ${box}`}
                  />
                  <button
                    type="button"
                    aria-label="Valider le prix"
                    onClick={() => {
                      const amount = Number(editPrice.replace(/[^\d]/g, ""));
                      if (!amount) return toast.error("Prix invalide");
                      save.mutate(
                        {
                          pharmacy_id: line.pharmacy_id,
                          code: line.code,
                          presentation: line.presentation,
                          price: amount,
                          available: line.available,
                          note: line.note ?? undefined,
                        },
                        { onSuccess: () => setEditing(null) },
                      );
                    }}
                    className="text-sunu-green"
                  >
                    <Check className="size-4" />
                  </button>
                  <button
                    type="button"
                    aria-label="Annuler"
                    onClick={() => setEditing(null)}
                    className="text-sunu-ink/40"
                  >
                    <X className="size-4" />
                  </button>
                </>
              ) : (
                <>
                  <span className="font-bold text-sunu-dark">
                    {line.price.toLocaleString("fr-FR")} F
                  </span>
                  <button
                    type="button"
                    aria-label={`Modifier le prix de ${line.presentation}`}
                    onClick={() => {
                      setEditing(line.id);
                      setEditPrice(String(line.price));
                    }}
                    className="text-sunu-ink/40 hover:text-sunu-green"
                  >
                    <Pencil className="size-3.5" />
                  </button>
                </>
              )}
              <label className="flex items-center gap-1.5 text-xs text-sunu-ink/70">
                <input
                  type="checkbox"
                  checked={line.available}
                  onChange={() => toggle.mutate(line)}
                />
                En stock
              </label>
              {line.note && <span className="text-xs text-sunu-ink/50">{line.note}</span>}
              <span
                className={`text-xs ${line.stale ? "font-semibold text-sunu-gold-ink" : "text-sunu-ink/45"}`}
              >
                {line.stale ? "à confirmer — " : ""}
                {formatDate(line.updated_at)}
              </span>
              <button
                type="button"
                aria-label={`Retirer ${line.presentation}`}
                onClick={() => remove.mutate(line.id)}
                className="ml-auto text-sunu-ink/40 hover:text-red-600"
              >
                <Trash2 className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
