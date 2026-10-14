/** Assurances : organismes, couvertures du patient, organismes acceptés par le médecin. */
import { api } from "./client";
import type { AcceptedInsurer, Coverage, Insurer } from "./types";

export const listInsurers = () => api.get<Insurer[]>("/insurance/insurers");

export const listMyCoverages = () => api.get<Coverage[]>("/insurance/coverages");

export const addCoverage = ({
  data,
}: {
  data: {
    insurer_id: string;
    member_number: string;
    coverage_percent: number;
    valid_until?: string;
    relative_id?: string;
  };
}) => api.post<Coverage[]>("/insurance/coverages", data);

/** Correction d'une couverture : n° d'adhérent, taux, fin de validité (organisme et bénéficiaire inchangés). */
export const updateCoverage = (data: {
  id: string;
  member_number: string;
  coverage_percent: number;
  valid_until?: string;
}) => api.post<Coverage[]>("/insurance/coverages", data);

export const deleteCoverage = (id: string) =>
  api.post<{ ok: true }>(`/insurance/coverages/${id}/delete`);

export const getMyAcceptedInsurers = () => api.get<AcceptedInsurer[]>("/insurance/pro");

export const setMyAcceptedInsurers = ({
  data,
}: {
  data: { insurer_id: string; tiers_payant: boolean }[];
}) => api.post<AcceptedInsurer[]>("/insurance/pro", { insurers: data });

/** Part restant à la charge du patient, calculée comme côté serveur (arrondi en faveur du patient). */
export const patientShare = (price: number, percent: number) =>
  price - Math.floor((price * percent) / 100);

// ── CMU : adhésion et renouvellement par mobile money (insurance/cmu.py) ──

export type Mutuelle = {
  id: string;
  name: string;
  region: string;
  department: string | null;
  commune: string;
  address: string | null;
  phone: string | null;
  /** Part du ménage, par personne et par an (F CFA). */
  annual_contribution: number;
  /** Période d'observation avant prise en charge (jours). */
  waiting_period_days: number;
  coverage_percent: number;
  is_active: boolean;
  insurer: string;
};

export type CmuMember = {
  name: string;
  birth_date: string | null;
  relative_id: string | null;
  holder: boolean;
};

export type CmuEnrollment = {
  id: string;
  reference: string;
  kind: "adhesion" | "renouvellement";
  kind_label: string;
  status: "pending" | "paid" | "active" | "refused" | "failed";
  status_label: string;
  mutuelle: Mutuelle;
  members: CmuMember[];
  people_count: number;
  unit_amount: number;
  amount: number;
  months: number;
  created_at: string;
  paid_at: string | null;
  checkout_url: string | null;
  receipt_number: string | null;
  member_number: string | null;
  valid_from: string | null;
  valid_until: string | null;
  refusal_reason: string | null;
  /** Adhésion active ET période d'observation passée : les soins sont pris en charge aujourd'hui. */
  covering: boolean;
  days_until_end: number | null;
  renewable: boolean;
  /** Vue administration seulement. */
  holder?: { id: string; full_name: string; phone: string | null };
};

export const listMutuelles = (params?: { commune?: string; region?: string }) =>
  api.get<Mutuelle[]>("/insurance/mutuelles", {
    commune: params?.commune || undefined,
    region: params?.region || undefined,
  });

export const listMyCmu = () => api.get<CmuEnrollment[]>("/insurance/cmu");

export const askCmu = (data: {
  mutuelle_id: string;
  relative_ids?: string[];
  kind?: "adhesion" | "renouvellement";
}) => api.post<CmuEnrollment>("/insurance/cmu", data);

export const refreshCmu = (id: string) => api.post<CmuEnrollment>(`/insurance/cmu/${id}/refresh`);

// Administration
export const adminListCmu = (statut?: string) =>
  api.get<CmuEnrollment[]>("/admin/cmu", { statut: statut || undefined });

export const adminDecideCmu = (
  id: string,
  data:
    | { member_number: string; valid_from?: string; months?: number }
    | { refuse: true; reason: string },
) => api.post<CmuEnrollment>(`/admin/cmu/${id}`, data);

export const adminListMutuelles = () => api.get<Mutuelle[]>("/admin/mutuelles");

export const adminSaveMutuelle = (data: Partial<Mutuelle> & { name?: string }) =>
  api.post<Mutuelle[]>("/admin/mutuelles", data);
