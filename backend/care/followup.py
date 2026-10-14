"""
Programme de suivi d'une maladie chronique : calendrier, échéances, rappels au patient et alerte au
médecin quand un patient décroche.

Rien n'est stocké en double : ce qui est dû se calcule à partir de ce qui existe déjà — les mesures du
patient (`care.Measurement`), ses résultats d'analyses (`labs.LabResult`) et ses rendez-vous.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.db.models import Max
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from audit import log as audit
from notifications.service import notify
from sunusante.api import ApiError, body, get_int, get_str, get_uuid, iso, not_found, require_user

from . import programs
from .models import FollowUpProgram, Measurement

REMINDER_EVERY_DAYS = 3
LOST_ALERT_EVERY_DAYS = 30
# Au-delà de ce multiple de l'intervalle prévu sans aucun signe de vie, le patient est « perdu de vue ».
LOST_FACTOR = 2


# ── Échéances ────────────────────────────────────────────────────────


def _last_measurement(program: FollowUpProgram, kind: str):
    return (
        Measurement.objects.filter(patient=program.patient, relative=program.relative, kind=kind)
        .aggregate(last=Max("measured_at"))["last"]
    )


def _last_lab(program: FollowUpProgram, code: str):
    from labs.models import LabResult

    return (
        LabResult.objects.filter(order__patient=program.patient, order__relative=program.relative, code=code, order__status="completed")
        .aggregate(last=Max("order__completed_at"))["last"]
    )


def _last_visit(program: FollowUpProgram):
    from appointments.models import Appointment

    return (
        Appointment.objects.filter(patient=program.patient, relative=program.relative, status="completed")
        .aggregate(last=Max("scheduled_at"))["last"]
    )


def _due_entry(label: str, kind: str, last, every_days: int, now, **extra) -> dict:
    """Une échéance : ce qui est attendu, quand c'était la dernière fois, et le retard éventuel."""
    due_at = (last + timedelta(days=every_days)) if last else now
    overdue_days = max(0, (now - due_at).days)
    return {
        "kind": kind,
        "label": label,
        "every_days": every_days,
        "last_at": iso(last),
        "due_at": iso(due_at),
        "due": due_at <= now,
        "overdue_days": overdue_days,
        **extra,
    }


def due_items(program: FollowUpProgram, now=None) -> list[dict]:
    """Tout ce qui est attendu pour ce programme, le plus en retard d'abord."""
    from labs import analytes

    now = now or timezone.now()
    items = []
    for rule in program.measurement_rules or []:
        kind = rule.get("kind")
        if kind not in dict(Measurement.KINDS):
            continue
        items.append(
            _due_entry(
                rule.get("label") or dict(Measurement.KINDS)[kind],
                "measurement",
                _last_measurement(program, kind),
                int(rule.get("every_days") or 7),
                now,
                measurement_kind=kind,
            )
        )
    for rule in program.lab_rules or []:
        code = rule.get("code")
        if code not in analytes.CODES:
            continue
        items.append(
            _due_entry(
                analytes.label_of(code),
                "lab",
                _last_lab(program, code),
                int(rule.get("every_days") or 365),
                now,
                code=code,
            )
        )
    items.append(_due_entry("Consultation de suivi", "visit", _last_visit(program), program.visit_days, now))
    return sorted(items, key=lambda i: (-i["overdue_days"], i["due_at"]))


# ── Objectifs ────────────────────────────────────────────────────────


def target_status(program: FollowUpProgram) -> list[dict]:
    """Où en est le patient par rapport aux objectifs fixés (dernière valeur connue)."""
    from labs.models import LabResult

    out = []
    targets = program.targets or {}

    def add(key: str, value, reached: bool | None, detail: str):
        out.append(
            {
                "key": key,
                "label": programs.TARGET_LABELS.get(key, key),
                "target": targets.get(key),
                "value": value,
                "reached": reached,
                "detail": detail,
            }
        )

    if "systolic_max" in targets or "diastolic_max" in targets:
        last = (
            Measurement.objects.filter(patient=program.patient, relative=program.relative, kind="blood_pressure")
            .order_by("-measured_at")
            .first()
        )
        if last:
            ok = last.systolic <= targets.get("systolic_max", 999) and last.diastolic <= targets.get("diastolic_max", 999)
            add("systolic_max", f"{last.systolic}/{last.diastolic}", ok, f"mesurée le {last.measured_at.date().isoformat()}")
        else:
            add("systolic_max", None, None, "aucune tension relevée")
    if "glucose_fasting_max" in targets:
        last = (
            Measurement.objects.filter(patient=program.patient, relative=program.relative, kind="glucose", context="fasting")
            .order_by("-measured_at")
            .first()
        )
        if last:
            add("glucose_fasting_max", last.value, last.value <= targets["glucose_fasting_max"], f"à jeun le {last.measured_at.date().isoformat()}")
        else:
            add("glucose_fasting_max", None, None, "aucune glycémie à jeun relevée")
    for key, code, lower_is_better in (("hba1c_max", "hba1c", True), ("hemoglobin_min", "hemoglobine", False)):
        if key not in targets:
            continue
        last = (
            LabResult.objects.filter(order__patient=program.patient, order__relative=program.relative, code=code, order__status="completed", value__isnull=False)
            .order_by("-created_at")
            .first()
        )
        if last:
            reached = last.value <= targets[key] if lower_is_better else last.value >= targets[key]
            add(key, last.value, reached, f"dosée le {last.created_at.date().isoformat()}")
        else:
            add(key, None, None, "jamais dosée")
    return out


def last_sign_of_life(program: FollowUpProgram):
    """Dernière mesure ou consultation : le repère pour savoir si le patient est encore suivi."""
    moments = [
        _last_measurement(program, rule.get("kind"))
        for rule in (program.measurement_rules or [])
        if rule.get("kind")
    ]
    moments.append(_last_visit(program))
    known = [m for m in moments if m]
    return max(known) if known else None


def program_dict(program: FollowUpProgram, *, with_due: bool = True, now=None) -> dict:
    now = now or timezone.now()
    protocol = programs.BY_CONDITION.get(program.condition_code)
    data = {
        "id": str(program.id),
        "condition_code": program.condition_code,
        "label": program.label,
        "started_on": program.started_on.isoformat(),
        "active": program.active,
        "stopped_on": program.stopped_on.isoformat() if program.stopped_on else None,
        "stop_reason": program.stop_reason or None,
        "visit_days": program.visit_days,
        "measurement_rules": program.measurement_rules or [],
        "lab_rules": program.lab_rules or [],
        "targets": program.targets or {},
        "target_labels": programs.TARGET_LABELS,
        "note": program.note or None,
        "advice": list(protocol.advice) if protocol else [],
        "subject_name": program.subject_name,
        "for_relative": program.relative.full_name if program.relative_id else None,
        "doctor": {"id": str(program.doctor_id), "full_name": program.doctor.full_name},
        "patient": {"id": str(program.patient_id), "full_name": program.patient.full_name},
    }
    if with_due:
        items = due_items(program, now)
        last_seen = last_sign_of_life(program)
        data["due"] = items
        data["late_count"] = sum(1 for i in items if i["due"])
        data["targets_status"] = target_status(program)
        data["last_sign_of_life"] = iso(last_seen)
        data["lost"] = is_lost(program, now, last_seen)
    return data


def is_lost(program: FollowUpProgram, now, last_seen=None) -> bool:
    """Patient décroché : plus aucun signe depuis deux fois l'intervalle de consultation prévu."""
    last_seen = last_seen if last_seen is not None else last_sign_of_life(program)
    # Jamais vu depuis l'inscription : c'est la date d'inscription qui sert de repère.
    reference = last_seen or timezone.make_aware(datetime.combine(program.started_on, time.min))
    return (now - reference).days > program.visit_days * LOST_FACTOR


# ── Médecin ──────────────────────────────────────────────────────────


def _my_doctor(request):
    from appointments.views import my_doctor

    return my_doctor(require_user(request))


@api_view(["GET"])
def protocols_catalog(request):
    """Protocoles disponibles (rythmes et objectifs proposés), pour l'inscription d'un patient."""
    _my_doctor(request)
    return Response(programs.catalog())


@api_view(["GET", "POST"])
def pro_programs(request):
    """
    GET : mes patients suivis, avec ce qui est en retard et qui a décroché.
    POST {patient_id, condition_code, relative_id?, visit_days?, targets?, note?, measurement_rules?, lab_rules?}
    : inscrit un patient (le protocole est copié dans sa fiche, puis modifiable).
    """
    doctor = _my_doctor(request)
    if request.method == "POST":
        from accounts.models import Relative, User
        from medical.views import doctor_can_see_patient

        data = body(request)
        patient_id = get_uuid(data, "patient_id")
        if not doctor_can_see_patient(request.user, patient_id):
            raise not_found("Patient introuvable")
        patient = User.objects.filter(id=patient_id).first()
        if not patient:
            raise not_found("Patient introuvable")
        relative = None
        if relative_id := get_uuid(data, "relative_id", required=False):
            relative = Relative.objects.filter(id=relative_id, owner=patient).first()
            if not relative:
                raise not_found("Proche introuvable")
        code = get_str(data, "condition_code", required=True, max_len=30)
        protocol = programs.BY_CONDITION.get(code)
        if not protocol:
            raise ApiError("Aucun protocole de suivi pour cette maladie")
        if FollowUpProgram.objects.filter(patient=patient, relative=relative, condition_code=code, active=True).exists():
            raise ApiError(f"{(relative or patient).full_name} est déjà suivi(e) pour {protocol.label}")
        program = FollowUpProgram.objects.create(
            patient=patient,
            relative=relative,
            doctor=doctor,
            condition_code=code,
            label=protocol.label,
            started_on=timezone.localdate(),
            measurement_rules=[{"kind": m.kind, "every_days": m.every_days, "label": m.label} for m in protocol.measurements],
            lab_rules=[{"code": rule.code, "every_days": rule.every_days} for rule in protocol.labs],
            visit_days=get_int(data, "visit_days", default=protocol.visit_days, min_value=7, max_value=730),
            targets=_targets(data, protocol),
            note=get_str(data, "note", max_len=300) or "",
        )
        audit.log(request, "followup_started", patient=patient, target=program, condition=code)
        notify(
            patient,
            kind="followup",
            title=f"Suivi {protocol.label} ouvert",
            body=f"{doctor.full_name} vous inscrit dans un programme de suivi. Retrouvez ce qui est attendu dans votre dossier.",
            link="/dossier#suivi",
            sms=True,
        )
        return Response(program_dict(program))
    qs = FollowUpProgram.objects.filter(doctor=doctor).select_related("patient", "relative", "doctor")
    if request.query_params.get("actifs") != "0":
        qs = qs.filter(active=True)
    now = timezone.now()
    return Response([program_dict(p, now=now) for p in qs[:200]])


def _targets(data: dict, protocol) -> dict:
    """Objectifs : ceux du protocole, remplacés par ceux que le médecin a saisis."""
    raw = data.get("targets")
    targets = dict(protocol.targets)
    if raw is None:
        return targets
    if not isinstance(raw, dict):
        raise ApiError("Objectifs invalides")
    for key, value in raw.items():
        if key not in programs.TARGET_LABELS:
            raise ApiError(f"Objectif inconnu : {key}")
        if value in (None, ""):
            targets.pop(key, None)
            continue
        try:
            targets[key] = round(float(str(value).replace(",", ".")), 2)
        except (TypeError, ValueError) as err:
            raise ApiError(f"Valeur invalide pour {programs.TARGET_LABELS[key]}") from err
        if not 0 < targets[key] < 1000:
            raise ApiError(f"Valeur hors limites pour {programs.TARGET_LABELS[key]}")
    return targets


@api_view(["POST"])
def pro_update_program(request, program_id):
    """{visit_days?, targets?, note?, stop?, stop_reason?} : ajuste ou arrête le suivi."""
    doctor = _my_doctor(request)
    program = FollowUpProgram.objects.filter(id=program_id, doctor=doctor).select_related("patient", "relative", "doctor").first()
    if not program:
        raise not_found("Programme introuvable")
    data = body(request)
    if data.get("stop"):
        program.active = False
        program.stopped_on = timezone.localdate()
        program.stop_reason = get_str(data, "stop_reason", max_len=200) or ""
        program.save(update_fields=["active", "stopped_on", "stop_reason", "updated_at"])
        audit.log(request, "followup_stopped", patient=program.patient, target=program)
        return Response(program_dict(program))
    protocol = programs.BY_CONDITION.get(program.condition_code)
    if "visit_days" in data:
        program.visit_days = get_int(data, "visit_days", default=program.visit_days, min_value=7, max_value=730)
    if "targets" in data and protocol:
        program.targets = _targets(data, protocol)
    if "note" in data:
        program.note = get_str(data, "note", max_len=300) or ""
    program.save()
    return Response(program_dict(program))


# ── Patient ──────────────────────────────────────────────────────────


@api_view(["GET"])
def my_programs(request):
    """Mes programmes de suivi : ce qui est attendu de moi, où j'en suis, et les conseils."""
    user = require_user(request)
    qs = FollowUpProgram.objects.filter(patient=user, active=True).select_related("doctor", "relative", "patient")
    now = timezone.now()
    return Response([program_dict(p, now=now) for p in qs[:50]])


# ── Rappels automatiques (manage.py send_reminders) ──────────────────


def send_followup_reminders(now=None) -> int:
    """
    Rappelle au patient ce qui est en retard, au plus une fois tous les trois jours et par programme.
    Signale au médecin un patient qui a décroché, au plus une fois par mois.
    """
    now = now or timezone.now()
    sent = 0
    qs = FollowUpProgram.objects.filter(active=True, patient__is_active=True).select_related("patient", "doctor", "relative")
    for program in qs:
        items = due_items(program, now)
        late = [i for i in items if i["due"]]
        fresh = program.last_reminder_at and (now - program.last_reminder_at).days < REMINDER_EVERY_DAYS
        if late and not fresh:
            what = ", ".join(i["label"].lower() for i in late[:3])
            who = f" pour {program.relative.full_name}" if program.relative_id else ""
            notify(
                program.patient,
                kind="followup",
                title=f"Suivi {program.label}{who} : {len(late)} chose(s) à faire",
                body=f"À faire maintenant : {what}. Votre médecin suit ces résultats.",
                link="/dossier#suivi",
                sms=any(i["overdue_days"] > 14 for i in late),
            )
            program.last_reminder_at = now
            program.save(update_fields=["last_reminder_at", "updated_at"])
            sent += 1
        last_seen = last_sign_of_life(program)
        if is_lost(program, now, last_seen) and (
            not program.lost_alert_at or (now - program.lost_alert_at).days >= LOST_ALERT_EVERY_DAYS
        ):
            since = f"depuis le {last_seen.date().isoformat()}" if last_seen else f"depuis l'inscription ({program.started_on.isoformat()})"
            notify(
                program.doctor.user,
                kind="followup",
                title=f"Patient perdu de vue : {program.subject_name}",
                body=f"Suivi {program.label} — aucune mesure ni consultation {since}. À rappeler.",
                link="/pro?onglet=suivi",
                email=True,
            )
            program.lost_alert_at = now
            program.save(update_fields=["lost_alert_at", "updated_at"])
            sent += 1
    return sent
