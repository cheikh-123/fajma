/**
 * Espace médecin : prescrire des analyses ou un examen d'imagerie lors d'une consultation.
 * Le patient choisit ensuite son laboratoire ou son centre d'imagerie (seuls ceux qui réalisent
 * l'examen demandé lui sont proposés). Pour l'imagerie, les alertes de sécurité sont affichées
 * aussitôt : grossesse et rayons X, appareil implanté et IRM, produit de contraste.
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { FlaskConical, ScanLine } from "lucide-react";
import { toast } from "sonner";
import { getAnalytes, getImagingModalities, prescribeLabs } from "@/api/labs";
import type { SafetyResult } from "@/api/safety";
import { SafetyAlerts } from "@/components/pro/SafetyAlerts";

const field = "rounded-lg border border-sunu-line bg-sunu-card px-3 py-2 text-sm";
const chip = "rounded-md border border-sunu-line px-2 py-0.5 hover:border-sunu-green";

export function LabOrderAction({ appointmentId }: { appointmentId: string }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<"analyses" | "imagerie">("analyses");
  const [modality, setModality] = useState("radio");
  const [contrast, setContrast] = useState(false);
  const [tests, setTests] = useState("");
  const [instructions, setInstructions] = useState("");
  const [urgent, setUrgent] = useState(false);
  const [safety, setSafety] = useState<SafetyResult | null>(null);
  // Analyses demandées par leur code : bilans cochés et analyses ajoutées une à une. Le laboratoire
  // retrouve ainsi les lignes exactes à remplir, et le résultat devient chiffré au lieu d'un PDF.
  const [panels, setPanels] = useState<string[]>([]);
  const [codes, setCodes] = useState<string[]>([]);
  const { data: modalities } = useQuery({
    queryKey: ["imaging-modalities"],
    queryFn: getImagingModalities,
    staleTime: Infinity,
    enabled: open && kind === "imagerie",
  });
  const { data: catalog } = useQuery({
    queryKey: ["analytes"],
    queryFn: getAnalytes,
    staleTime: Infinity,
    enabled: open && kind === "analyses",
  });
  const current = (modalities ?? []).find((m) => m.code === modality);
  const send = useMutation({
    mutationFn: () =>
      prescribeLabs(appointmentId, {
        tests: tests || undefined,
        instructions: instructions || undefined,
        urgent,
        kind,
        ...(kind === "imagerie" ? { modality, contrast } : { panels, codes }),
      }),
    onSuccess: (o) => {
      const where = kind === "imagerie" ? "son centre d'imagerie" : "son laboratoire";
      toast.success(`Prescription enregistrée (réf. ${o.reference}) : le patient choisit ${where}`);
      setSafety(o.safety ?? null);
      // Les alertes restent affichées : la prescription est faite, le médecin doit les lire.
      if (!o.safety?.alerts.length) {
        setOpen(false);
        setTests("");
        setInstructions("");
        setPanels([]);
        setCodes([]);
      }
    },
    onError: (e) => toast.error(e.message),
  });
  const add = (t: string) => setTests(tests ? `${tests}, ${t}` : t);
  const togglePanel = (code: string) =>
    setPanels(panels.includes(code) ? panels.filter((c) => c !== code) : [...panels, code]);
  const pickModality = (code: string) => {
    setModality(code);
    setContrast(false);
    const m = (modalities ?? []).find((x) => x.code === code);
    if (m?.prep && !instructions) setInstructions(m.prep);
  };

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="mt-2 mr-2 inline-flex items-center gap-1 text-xs font-semibold text-sunu-green hover:underline"
      >
        <FlaskConical className="size-3.5" /> Prescrire analyses ou imagerie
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
      <div className="flex gap-1 rounded-lg bg-sunu-surface p-1">
        {(
          [
            ["analyses", "Analyses", FlaskConical],
            ["imagerie", "Imagerie", ScanLine],
          ] as const
        ).map(([value, label, Icon]) => (
          <button
            type="button"
            key={value}
            onClick={() => {
              setKind(value);
              setTests("");
              setInstructions("");
              setSafety(null);
              setPanels([]);
              setCodes([]);
            }}
            className={`flex flex-1 items-center justify-center gap-1 rounded-md px-2 py-1 font-semibold ${
              kind === value ? "bg-sunu-green text-white" : "text-sunu-ink/70"
            }`}
          >
            <Icon className="size-3.5" /> {label}
          </button>
        ))}
      </div>

      {kind === "imagerie" && (
        <>
          <label className="font-semibold text-sunu-ink/60">
            Type d'examen
            <select
              value={modality}
              onChange={(e) => pickModality(e.target.value)}
              aria-label="Type d'examen d'imagerie"
              className={`mt-0.5 w-full ${field}`}
            >
              {(modalities ?? []).map((m) => (
                <option key={m.code} value={m.code}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
          {current?.contrast && (
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={contrast}
                onChange={(e) => setContrast(e.target.checked)}
                className="accent-sunu-green"
              />
              Avec injection d'un produit de contraste
            </label>
          )}
        </>
      )}

      {kind === "imagerie" ? (
        <div className="flex flex-wrap gap-1">
          {(current?.examples ?? []).map((t) => (
            <button type="button" key={t} onClick={() => add(t)} className={chip}>
              + {t}
            </button>
          ))}
        </div>
      ) : (
        <>
          <p className="font-semibold text-sunu-ink/60">Bilans courants</p>
          <div className="flex flex-wrap gap-1">
            {(catalog?.panels ?? []).map((pan) => (
              <button
                type="button"
                key={pan.code}
                onClick={() => togglePanel(pan.code)}
                aria-pressed={panels.includes(pan.code)}
                className={`rounded-md border px-2 py-0.5 ${
                  panels.includes(pan.code)
                    ? "border-sunu-green bg-sunu-green text-white"
                    : "border-sunu-line hover:border-sunu-green"
                }`}
              >
                {pan.label}
              </button>
            ))}
          </div>
          <label className="font-semibold text-sunu-ink/60">
            Ajouter une analyse précise
            <select
              value=""
              onChange={(e) => {
                const code = e.target.value;
                if (code && !codes.includes(code)) setCodes([...codes, code]);
              }}
              className={`mt-0.5 w-full ${field}`}
            >
              <option value="">— Choisir —</option>
              {(catalog?.groups ?? []).map((g) => (
                <optgroup key={g.code} label={g.label}>
                  {(catalog?.analytes ?? [])
                    .filter((a) => a.group === g.code)
                    .map((a) => (
                      <option key={a.code} value={a.code}>
                        {a.label}
                      </option>
                    ))}
                </optgroup>
              ))}
            </select>
          </label>
          {codes.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {codes.map((code) => (
                <button
                  type="button"
                  key={code}
                  onClick={() => setCodes(codes.filter((c) => c !== code))}
                  className="rounded-md border border-sunu-green bg-sunu-green/10 px-2 py-0.5 font-semibold text-sunu-green"
                >
                  {(catalog?.analytes ?? []).find((a) => a.code === code)?.label ?? code} ×
                </button>
              ))}
            </div>
          )}
        </>
      )}
      <textarea
        required={kind === "imagerie" || (panels.length === 0 && codes.length === 0)}
        minLength={kind === "imagerie" ? 3 : 0}
        rows={2}
        value={tests}
        onChange={(e) => setTests(e.target.value)}
        placeholder={
          kind === "imagerie"
            ? "Examen demandé et indication"
            : "Précisions (indication, analyses hors catalogue)"
        }
        aria-label={kind === "imagerie" ? "Examen demandé" : "Précisions"}
        className={field}
      />
      <input
        value={instructions}
        onChange={(e) => setInstructions(e.target.value)}
        maxLength={300}
        placeholder="Consignes au patient (ex. à jeun depuis 12 h)"
        aria-label="Consignes"
        className={field}
      />
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={urgent}
          onChange={(e) => setUrgent(e.target.checked)}
          className="accent-sunu-green"
        />{" "}
        Urgent
      </label>
      {safety && (
        <SafetyAlerts result={safety} checking={false} override="" onOverride={() => {}} />
      )}
      <div className="flex gap-2">
        <button
          disabled={send.isPending}
          className="rounded-lg bg-sunu-green px-3 py-1.5 font-semibold text-white disabled:opacity-50"
        >
          Prescrire
        </button>
        <button
          type="button"
          onClick={() => {
            setOpen(false);
            setSafety(null);
          }}
          className="px-2 text-sunu-ink/60"
        >
          Fermer
        </button>
      </div>
    </form>
  );
}
