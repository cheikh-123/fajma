/**
 * Substitution générique et prix en officine : équivalents d'une ordonnance (patient), catalogue de
 * prix de l'officine (pharmacien), recherche d'un prix (patient).
 */
import { api } from "./client";

export type PriceSource = "catalogue" | "reponse";

export type MedicineOffer = {
  code: string;
  presentation: string;
  is_generic: boolean;
  price: number;
  available: boolean;
  note: string | null;
  updated_at: string;
  /** Prix de plus de 60 jours : à confirmer auprès de l'officine. */
  stale: boolean;
  source: PriceSource;
  pharmacy: {
    id: string;
    name: string;
    city: string;
    district: string | null;
    address: string;
    phone: string | null;
    latitude: number | null;
    longitude: number | null;
    is_on_duty: boolean;
  };
};

export type Presentation = { label: string; kind: "generique" | "marque"; is_generic: boolean };

export type SubstitutionLine = {
  name: string;
  dosage: string | null;
  non_substitutable: boolean;
  /** Produit reconnu dans le catalogue national. */
  known: boolean;
  prescribed: Presentation | null;
  medicine: { code: string; dci: string; group: string; essential: boolean } | null;
  equivalents: Presentation[];
  prescribed_price: number | null;
  cheapest: MedicineOffer | null;
  saving: number | null;
  offers: MedicineOffer[];
  advice: string;
};

export type SubstitutionResult = {
  city: string | null;
  lines: SubstitutionLine[];
  total_saving: number;
  prices_known: boolean;
  prescription: { id: string; reference: string };
};

export const getSubstitutions = (prescriptionId: string, city?: string) =>
  api.get<SubstitutionResult>(`/documents/prescriptions/${prescriptionId}/substitutions`, {
    city: city || undefined,
  });

export type PriceSearch = {
  found: boolean;
  query: string;
  city?: string | null;
  medicine?: { code: string; dci: string; group: string; forms: string; essential: boolean };
  presentations: Presentation[];
  offers: MedicineOffer[];
};

export const searchMedicinePrices = (q: string, city?: string) =>
  api.get<PriceSearch>("/pharmacy/prices", { q, city: city || undefined });

// ── Pharmacien : son catalogue de prix ──────────────────────────────

export type StockLine = {
  id: string;
  pharmacy_id: string;
  code: string;
  dci: string;
  group: string | null;
  presentation: string;
  is_generic: boolean;
  price: number;
  available: boolean;
  note: string | null;
  updated_at: string;
  stale: boolean;
};

export type StockPayload = {
  pharmacy_id?: string;
  code: string;
  presentation: string;
  price: number;
  available?: boolean;
  note?: string;
};

export type MyStock = {
  pharmacies: { id: string; name: string; city: string }[];
  stock: StockLine[];
};

export const getMyStock = () => api.get<MyStock>("/pharmacy/stock");

export const saveStockLine = (data: StockPayload) => api.post<MyStock>("/pharmacy/stock", data);

export const deleteStockLine = (id: string) =>
  api.post<{ ok: true }>("/pharmacy/stock", { delete_id: id });

export type PharmacyMedicine = {
  code: string;
  dci: string;
  group: string;
  forms: string;
  essential: boolean;
  presentations: Presentation[];
};

export const getPharmacyMedicines = () =>
  api.get<{ medicines: PharmacyMedicine[] }>("/pharmacy/medicines").then((r) => r.medicines);
