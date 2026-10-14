/**
 * Programme de suivi d'une maladie chronique : ce que le patient doit relever, ce qui est à refaire,
 * où il en est de ses objectifs, et qui a décroché.
 */
import { api } from "./client";
import type { MeasurementKind } from "./care";

export type MeasurementRule = { kind: MeasurementKind; every_days: number; label: string };
export type LabRule = { code: string; label?: string; every_days: number };

export type DueItem = {
  kind: "measurement" | "lab" | "visit";
  label: string;
  every_days: number;
  last_at: string | null;
  due_at: string;
  due: boolean;
  overdue_days: number;
  measurement_kind?: MeasurementKind;
  code?: string;
};

export type TargetStatus = {
  key: string;
  label: string;
  target: number | null;
  value: number | string | null;
  /** null quand aucune valeur n'est connue : ni atteint, ni manqué. */
  reached: boolean | null;
  detail: string;
};

export type FollowUpProgram = {
  id: string;
  condition_code: string;
  label: string;
  started_on: string;
  active: boolean;
  stopped_on: string | null;
  stop_reason: string | null;
  visit_days: number;
  measurement_rules: MeasurementRule[];
  lab_rules: LabRule[];
  targets: Record<string, number>;
  target_labels: Record<string, string>;
  note: string | null;
  advice: string[];
  subject_name: string;
  for_relative: string | null;
  doctor: { id: string; full_name: string };
  patient: { id: string; full_name: string };
  due: DueItem[];
  late_count: number;
  targets_status: TargetStatus[];
  last_sign_of_life: string | null;
  /** Aucune mesure ni consultation depuis deux fois l'intervalle prévu. */
  lost: boolean;
};

export type Protocol = {
  condition: string;
  label: string;
  visit_days: number;
  measurements: MeasurementRule[];
  labs: LabRule[];
  targets: Record<string, number>;
  advice: string[];
};

export const getProtocols = () =>
  api.get<{ protocols: Protocol[]; target_labels: Record<string, string> }>(
    "/pro/followup/protocols",
  );

export const listProPrograms = (includeStopped = false) =>
  api.get<FollowUpProgram[]>("/pro/followup", { actifs: includeStopped ? "0" : undefined });

export const enrolPatient = (data: {
  patient_id: string;
  condition_code: string;
  relative_id?: string;
  visit_days?: number;
  targets?: Record<string, number | "">;
  note?: string;
}) => api.post<FollowUpProgram>("/pro/followup", data);

export const updateProgram = (
  id: string,
  data: {
    visit_days?: number;
    targets?: Record<string, number | "">;
    note?: string;
    stop?: boolean;
    stop_reason?: string;
  },
) => api.post<FollowUpProgram>(`/pro/followup/${id}`, data);

export const listMyPrograms = () => api.get<FollowUpProgram[]>("/patient/followup");
