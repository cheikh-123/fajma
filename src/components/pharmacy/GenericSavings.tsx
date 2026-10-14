/**
 * « Payer moins cher » : pour chaque ligne d'une ordonnance, l'équivalent générique et les officines qui
 * l'ont déclaré, avec l'économie possible. Les lignes « non substituable » sont affichées comme telles,
 * sans aucune proposition : la mention du médecin s'impose au pharmacien.
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { BadgeCheck, Info, Lock, MapPin, PiggyBank, Store } from "lucide-react";
import { getSubstitutions, type MedicineOffer, type SubstitutionLine } from "@/api/substitution";
import { CityInput } from "@/components/CityInput";
import { formatDate } from "@/lib/datetime";

const francs = (amount: number) => `${amount.toLocaleString("fr-FR")} F`;

function OfferRow({ offer, best }: { offer: MedicineOffer; best: boolean }) {
  return (
    <li
      className={`flex flex-wrap items-baseline gap-x-2 gap-y-0.5 rounded-lg px-2 py-1.5 text-xs ${
        best ? "bg-sunu-green/10" : ""
      }`}
    >
      <span className="font-semibold text-sunu-dark">{offer.presentation}</span>
      {offer.is_generic && (
        <span className="rounded bg-sunu-green/15 px-1.5 py-0.5 text-[10px] font-bold text-sunu-green">
          générique
        </span>
      )}
      <span className="font-bold text-sunu-dark">{francs(offer.price)}</span>
      <span className="flex items-center gap-1 text-sunu-ink/60">
        <Store className="size-3" /> {offer.pharmacy.name}
        {offer.pharmacy.district ? ` — ${offer.pharmacy.district}` : ""}, {offer.pharmacy.city}
      </span>
      {offer.pharmacy.phone && (
        <a href={`tel:${offer.pharmacy.phone}`} className="font-semibold text-sunu-green">
          {offer.pharmacy.phone}
        </a>
      )}
      {offer.pharmacy.is_on_duty && (
        <span className="rounded bg-sunu-gold/20 px-1.5 py-0.5 text-[10px] font-bold text-sunu-dark">
          de garde
        </span>
      )}
      <span className="text-sunu-ink/45">
        {offer.stale ? "prix à confirmer, " : ""}
        {offer.source === "reponse" ? "communiqué le " : "mis à jour le "}
        {formatDate(offer.updated_at)}
      </span>
      {offer.note && <span className="text-sunu-ink/45">({offer.note})</span>}
    </li>
  );
}

function Line({ line, index }: { line: SubstitutionLine; index: number }) {
  const [open, setOpen] = useState(false);
  const title = [line.name, line.dosage].filter(Boolean).join(" ");
  return (
    <li className="rounded-xl border border-sunu-line p-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="text-xs font-bold text-sunu-green">{index + 1}.</span>
        <span className="text-sm font-bold text-sunu-dark">{title}</span>
        {line.medicine && !line.prescribed?.is_generic && (
          <span className="text-xs text-sunu-ink/60">substance : {line.medicine.dci}</span>
        )}
        {line.non_substitutable && (
          <span className="flex items-center gap-1 rounded bg-red-50 px-1.5 py-0.5 text-[10px] font-bold text-red-700">
            <Lock className="size-3" /> NON SUBSTITUABLE
          </span>
        )}
        {line.saving ? (
          <span className="ml-auto rounded-lg bg-sunu-green px-2 py-0.5 text-xs font-bold text-white">
            −{francs(line.saving)}
          </span>
        ) : null}
      </div>
      <p className="mt-1 text-xs leading-relaxed text-sunu-ink/70">{line.advice}</p>
      {line.cheapest && (
        <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
          <BadgeCheck className="size-3.5 text-sunu-green" />
          <span className="font-bold text-sunu-dark">{line.cheapest.presentation}</span>
          <span className="font-bold text-sunu-green">{francs(line.cheapest.price)}</span>
          <span className="flex items-center gap-1 text-sunu-ink/60">
            <MapPin className="size-3" /> {line.cheapest.pharmacy.name},{" "}
            {line.cheapest.pharmacy.city}
          </span>
          {line.prescribed_price !== null && (
            <span className="text-sunu-ink/45">au lieu de {francs(line.prescribed_price)}</span>
          )}
        </p>
      )}
      {line.offers.length > 1 && (
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="mt-1.5 text-xs font-semibold text-sunu-green"
        >
          {open ? "Masquer" : `Voir les ${line.offers.length} prix connus`}
        </button>
      )}
      {open && (
        <ul className="mt-1 space-y-0.5">
          {line.offers.map((offer, i) => (
            <OfferRow
              key={`${offer.pharmacy.id}-${offer.presentation}`}
              offer={offer}
              best={i === 0 && offer.price === line.cheapest?.price}
            />
          ))}
        </ul>
      )}
      {!line.offers.length && line.equivalents.length > 0 && !line.non_substitutable && (
        <p className="mt-1 text-xs text-sunu-ink/50">
          Équivalents existants : {line.equivalents.map((e) => e.label).join(", ")}.
        </p>
      )}
    </li>
  );
}

export function GenericSavings({ prescriptionId }: { prescriptionId: string }) {
  const [city, setCity] = useState("");
  const { data, isPending } = useQuery({
    queryKey: ["substitutions", prescriptionId, city],
    queryFn: () => getSubstitutions(prescriptionId, city || undefined),
    staleTime: 60_000,
  });
  if (isPending || !data || !data.lines.length) return null;

  return (
    <section className="mt-6 rounded-2xl border border-sunu-line bg-sunu-card p-5 print:hidden">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="flex items-center gap-2 text-lg font-bold text-sunu-dark">
          <PiggyBank className="size-5 text-sunu-green" /> Payer moins cher
        </h2>
        {data.total_saving > 0 && (
          <span className="rounded-lg bg-sunu-green px-2.5 py-1 text-sm font-bold text-white">
            jusqu'à {francs(data.total_saving)} d'économie
          </span>
        )}
      </div>
      <p className="mt-1 text-sm text-sunu-ink/60">
        Un générique contient la même substance active que la marque, au même dosage, et coûte
        souvent beaucoup moins cher. Votre pharmacien peut vous le délivrer sans nouvelle
        ordonnance, sauf mention « non substituable » du médecin.
      </p>
      <div className="mt-3 max-w-xs">
        <CityInput
          value={city}
          onChange={setCity}
          onPick={setCity}
          onNearMe={() => undefined}
          placeholder={data.city ? `Ville : ${data.city}` : "Ville ou quartier"}
        />
      </div>
      <ol className="mt-3 space-y-2">
        {data.lines.map((line, i) => (
          <Line key={i} line={line} index={i} />
        ))}
      </ol>
      {!data.prices_known && (
        <p className="mt-3 flex gap-2 rounded-lg bg-sunu-surface p-3 text-xs text-sunu-ink/60">
          <Info className="size-4 shrink-0 text-sunu-green" />
          Les prix affichés sont ceux que les pharmacies partenaires déclarent elles-mêmes. Aucun
          n'est encore connu pour cette ordonnance dans cette ville : utilisez « Ce médicament
          est-il disponible ? » depuis la page Pharmacies pour interroger directement les officines.
        </p>
      )}
    </section>
  );
}
