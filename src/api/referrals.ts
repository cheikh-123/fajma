/**
 * Référence et contre-référence : la lettre par laquelle un soignant adresse son patient à un niveau
 * supérieur ou à un spécialiste, et la réponse qui revient.
 */
import { api } from "./client";
import type { DocumentIssuer } from "./types";

export type ReferralLevel = "poste" | "centre" | "hopital_regional" | "hopital_national" | "prive";
export type ReferralUrgency = "programmee" | "rapide" | "urgente";
export type ReferralStatus = "sent" | "received" | "answered" | "cancelled";

export type Referral = {
  id: string;
  reference: string;
  status: ReferralStatus;
  status_label: string;
  urgency: ReferralUrgency;
  urgency_label: string;
  to_level: ReferralLevel;
  to_level_label: string;
  to_city: string | null;
  to_structure: string | null;
  to_specialty: string | null;
  to_doctor: { id: string; full_name: string } | null;
  /** Nom à afficher : le confrère, la structure, ou à défaut le niveau. */
  destination: string;
  reason: string;
  summary: string;
  done: string | null;
  question: string | null;
  created_at: string;
  received_at: string | null;
  answered_at: string | null;
  subject_name: string;
  for_relative: string | null;
  from_doctor: {
    id: string;
    full_name: string;
    specialty: string | null;
    city: string;
    phone: string | null;
  };
  issuer: DocumentIssuer;
  documents: { id: string; title: string; category: string; url: string }[];
  answer: {
    diagnosis: string | null;
    body: string;
    treatment: string | null;
    followup: string | null;
    on_paper: boolean;
    doctor: string | null;
    issuer: DocumentIssuer | null;
    answered_at: string | null;
  } | null;
  /** Absent quand c'est le patient qui lit sa propre lettre. */
  patient?: {
    id: string;
    full_name: string;
    phone: string | null;
    birth_date: string | null;
    sex: string | null;
  };
};

export type ReferralPayload = {
  to_doctor_id?: string;
  to_structure?: string;
  to_specialty_id?: string;
  to_level: ReferralLevel;
  to_city?: string;
  urgency: ReferralUrgency;
  reason: string;
  summary: string;
  done?: string;
  question?: string;
  document_ids?: string[];
};

export type ReferralAnswer = {
  answer_diagnosis?: string;
  answer_body: string;
  answer_treatment?: string;
  answer_followup?: string;
};

export type ReferralTargets = {
  levels: { code: ReferralLevel; label: string }[];
  urgencies: { code: ReferralUrgency; label: string }[];
  doctors: {
    id: string;
    full_name: string;
    specialty: string | null;
    specialty_slug: string | null;
    city: string;
    practice_name: string | null;
  }[];
};

// ── Médecin ──

export const createReferral = (appointmentId: string, data: ReferralPayload) =>
  api.post<Referral>(`/pro/appointments/${appointmentId}/referral`, data);

export const listReferrals = (sens: "recus" | "envoyes") =>
  api.get<Referral[]>("/pro/referrals", { sens });

export const getReferralTargets = (params?: { specialty?: string; city?: string; q?: string }) =>
  api.get<ReferralTargets>("/pro/referrals/targets", {
    specialty: params?.specialty || undefined,
    city: params?.city || undefined,
    q: params?.q || undefined,
  });

export const markReferralReceived = (id: string) =>
  api.post<Referral>(`/pro/referrals/${id}/received`);

export const answerReferral = (id: string, data: ReferralAnswer) =>
  api.post<Referral>(`/pro/referrals/${id}/answer`, data);

export const recordPaperAnswer = (id: string, data: ReferralAnswer) =>
  api.post<Referral>(`/pro/referrals/${id}/paper-answer`, data);

export const cancelReferral = (id: string) => api.post<Referral>(`/pro/referrals/${id}/cancel`);

// ── Patient ──

export const listMyReferrals = () => api.get<Referral[]>("/patient/referrals");

export const getReferral = (id: string) => api.get<Referral>(`/documents/referrals/${id}`);
