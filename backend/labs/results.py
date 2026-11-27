"""
Résultats d'analyses chiffrés : saisie par le laboratoire, lecture par le patient et le médecin,
évolution d'un paramètre dans le temps, et alerte au prescripteur sur une valeur critique.

Avant, un compte rendu n'était qu'un fichier et une note libre : impossible de savoir si une valeur
était hors normes, ni de suivre son évolution. Chaque ligne porte maintenant sa valeur, son unité, les
bornes du laboratoire et un repère (bas, haut, très bas, très élevé) calculé à la validation.
"""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from audit import log as audit
from notifications.service import notify
from sunusante.api import ApiError, body, get_int, get_str, iso, not_found, require_user

from . import analytes
from .models import LabOrder, LabResult

MAX_VALUES = 60
HISTORY_DAYS = 1095  # trois ans


def result_dict(r: LabResult) -> dict:
    a = analytes.BY_CODE.get(r.code)
    return {
        "id": str(r.id),
        "code": r.code,
        "label": r.label,
        "group": a.group if a else "",
        "group_label": analytes.GROUP_LABELS.get(a.group, "") if a else "",
        "kind": a.kind if a else analytes.NUMBER,
        "unit": r.unit or None,
        "value": r.value,
        "text_value": r.text_value or None,
        "ref_low": r.ref_low,
        "ref_high": r.ref_high,
        "flag": r.flag,
        "flag_label": analytes.FLAG_LABELS.get(r.flag, ""),
        "abnormal": r.flag in analytes.ABNORMAL,
        "critical": r.flag in analytes.CRITICAL,
        "comment": r.comment or None,
        "note": a.note if a else "",
    }


def results_of(order: LabOrder) -> list[dict]:
    return [result_dict(r) for r in order.values.all()]


def _subject_sex(order: LabOrder) -> str:
    subject = order.relative or order.patient
    return getattr(subject, "sex", "") or ""


def _one_value(raw, order: LabOrder, position: int, user) -> LabResult:
    """Une ligne saisie par le laboratoire, validée et interprétée."""
    if not isinstance(raw, dict):
        raise ApiError("Résultat invalide")
    code = get_str(raw, "code", required=True, max_len=60)
    analyte = analytes.BY_CODE.get(code)
    if not analyte:
        raise ApiError(f"Analyse inconnue : {code}")
    row = LabResult(
        order=order,
        code=code,
        label=analyte.label,
        unit=get_str(raw, "unit", max_len=24) or analyte.unit,
        comment=get_str(raw, "comment", max_len=300) or "",
        position=position,
        entered_by=user,
    )
    if analyte.kind == analytes.QUALITATIVE:
        text = get_str(raw, "text_value", required=True, max_len=80)
        if analyte.options and text not in analyte.options:
            raise ApiError(f"{analyte.label} : valeur attendue parmi {', '.join(analyte.options)}")
        row.text_value = text
        # Pour un résultat qualitatif, c'est le laboratoire qui dit s'il est anormal.
        row.flag = analytes.HIGH if raw.get("abnormal") else analytes.NORMAL
        row.unit = ""
        return row
    value = raw.get("value")
    if value in (None, ""):
        raise ApiError(f"{analyte.label} : indiquez la valeur")
    try:
        row.value = round(float(str(value).replace(",", ".")), 4)
    except (TypeError, ValueError) as err:
        raise ApiError(f"{analyte.label} : valeur non numérique") from err
    if not -1e9 < row.value < 1e9:
        raise ApiError(f"{analyte.label} : valeur hors limites")
    proposed_low, proposed_high = analyte.range_for(_subject_sex(order))
    row.ref_low = _bound(raw, "ref_low", proposed_low)
    row.ref_high = _bound(raw, "ref_high", proposed_high)
    if row.ref_low is not None and row.ref_high is not None and row.ref_low >= row.ref_high:
        raise ApiError(f"{analyte.label} : intervalle de référence incohérent")
    row.flag = analytes.flag_for(analyte, row.value, row.ref_low, row.ref_high)
    return row


def _bound(raw: dict, key: str, fallback: float | None) -> float | None:
    if key not in raw:
        return fallback
    value = raw.get(key)
    if value in (None, ""):
        return None
    try:
        return round(float(str(value).replace(",", ".")), 4)
    except (TypeError, ValueError) as err:
        raise ApiError("Intervalle de référence invalide") from err


def save_results(order: LabOrder, rows: list, user) -> list[LabResult]:
    """Remplace les lignes du compte rendu (une saisie corrigée écrase la précédente)."""
    if not isinstance(rows, list) or not rows:
        raise ApiError("Aucun résultat à enregistrer")
    if len(rows) > MAX_VALUES:
        raise ApiError(f"Au plus {MAX_VALUES} paramètres par compte rendu")
    prepared = [_one_value(raw, order, i, user) for i, raw in enumerate(rows)]
    seen = set()
    for row in prepared:
        if row.code in seen:
            raise ApiError(f"{row.label} : saisi deux fois")
        seen.add(row.code)
    with transaction.atomic():
        order.values.all().delete()
        LabResult.objects.bulk_create(prepared)
    return prepared


def alert_doctor(order: LabOrder, rows: list[LabResult]) -> int:
    """Valeur critique : le médecin prescripteur est prévenu tout de suite (notification + SMS)."""
    critical = [r for r in rows if r.flag in analytes.CRITICAL]
    if not critical:
        return 0
    subject = (order.relative or order.patient).full_name
    detail = ", ".join(f"{r.label} {_printed(r)}" for r in critical[:4])
    notify(
        order.doctor.user,
        kind="lab_result",
        title=f"Résultat critique : {subject}",
        body=f"{detail}. Réf. {order.reference} — à regarder aujourd'hui.",
        link=f"/patients/{order.patient_id}",
        sms=True,
        email=True,
    )
    return len(critical)


def _printed(r: LabResult) -> str:
    if r.text_value:
        return r.text_value
    shown = f"{r.value:g}" if r.value is not None else "—"
    return f"{shown} {r.unit}".strip()


# ── Laboratoire ──────────────────────────────────────────────────────


@api_view(["POST"])
def enter_results(request, order_id):
    """
    {values: [{code, value|text_value, unit?, ref_low?, ref_high?, comment?, abnormal?}], note?, final?}

    Saisie (ou correction) du compte rendu chiffré. `final` clôt la demande, prévient le patient et le
    médecin, et déclenche l'alerte en cas de valeur critique.
    """
    from .views import _lab_order, order_dict

    user = require_user(request)
    order = _lab_order(user, order_id)
    if order.status not in ("sent", "received", "completed"):
        raise ApiError("Cette demande est annulée")
    if order.kind != "analyses":
        raise ApiError("Les comptes rendus chiffrés concernent les analyses ; pour l'imagerie, déposez le compte rendu en pièce jointe")
    data = body(request)
    rows = save_results(order, data.get("values") or [], user)
    final = bool(data.get("final", True))
    if note := get_str(data, "note", max_len=2000):
        order.result_note = note
    if final and order.status != "completed":
        order.status, order.completed_at = "completed", timezone.now()
        order.received_at = order.received_at or order.completed_at
    order.save()
    audit.log(request, "record_written", patient=order.patient, target=order, kind="résultats d'analyses chiffrés")
    abnormal = sum(1 for r in rows if r.flag in analytes.ABNORMAL)
    if final:
        notify(
            order.patient,
            kind="lab_result",
            title="Résultats d'analyses disponibles",
            body=f"{order.laboratory.name} a déposé vos résultats ({len(rows)} paramètres). Votre médecin les reçoit aussi.",
            link="/dossier#analyses",
            sms=True,
            email=True,
        )
        notify(
            order.doctor.user,
            kind="lab_result",
            title="Résultats d'analyses reçus",
            body=f"{(order.relative or order.patient).full_name} — réf. {order.reference}"
            + (f" · {abnormal} valeur(s) hors normes" if abnormal else " · tout est dans les normes"),
            link=f"/patients/{order.patient_id}",
        )
        alert_doctor(order, rows)
    return Response(order_dict(order, for_lab=True))


@api_view(["GET"])
def analytes_catalog(request):
    """Catalogue des analyses : bilans courants, unités et intervalles proposés (saisie et prescription)."""
    require_user(request)
    return Response(analytes.catalog())


# ── Patient et médecin : évolution d'un paramètre ────────────────────


def history_for(patient, code: str, *, days: int = HISTORY_DAYS, relative=None, prescriber=None) -> dict:
    """
    Série d'un paramètre dans le temps : de quoi tracer une courbe et voir si ça s'améliore.

    `prescriber` restreint la série aux analyses que ce médecin a lui-même prescrites, ou dont le
    patient lui a partagé le compte rendu. C'est la règle déjà appliquée à la fiche patient, où un
    médecin ne voit que les analyses qu'il a demandées : le dossier du patient ne s'ouvre pas en
    entier parce qu'un confrère l'a reçu une fois. Sans `prescriber` (le patient lit son propre
    dossier), toute la série est renvoyée.
    """
    analyte = analytes.BY_CODE.get(code)
    if not analyte:
        raise ApiError("Analyse inconnue")
    since = timezone.now() - timedelta(days=days)
    qs = (
        LabResult.objects.filter(order__patient=patient, code=code, order__status="completed", created_at__gte=since)
        .select_related("order", "order__laboratory")
        .order_by("created_at")
    )
    if prescriber is not None:
        qs = qs.filter(Q(order__doctor=prescriber) | Q(order__results__shares__doctor=prescriber)).distinct()
    qs = qs.filter(order__relative=relative) if relative else qs.filter(order__relative__isnull=True)
    points = [
        {
            "date": iso(r.order.completed_at or r.created_at),
            "value": r.value,
            "text_value": r.text_value or None,
            "unit": r.unit or None,
            "flag": r.flag,
            "ref_low": r.ref_low,
            "ref_high": r.ref_high,
            "laboratory": r.order.laboratory.name if r.order.laboratory else None,
            "reference": r.order.reference,
        }
        for r in qs[:200]
    ]
    return {
        "code": code,
        "label": analyte.label,
        "unit": analyte.unit,
        "kind": analyte.kind,
        "decimals": analyte.decimals,
        "points": points,
        "trend": _trend(points),
    }


def _trend(points: list[dict]) -> str | None:
    """« en hausse », « en baisse » ou « stable » entre les deux dernières valeurs chiffrées."""
    numbers = [p for p in points if p["value"] is not None]
    if len(numbers) < 2:
        return None
    before, last = numbers[-2]["value"], numbers[-1]["value"]
    if before == 0:
        return "stable" if last == 0 else None
    change = (last - before) / abs(before)
    if change > 0.05:
        return "hausse"
    if change < -0.05:
        return "baisse"
    return "stable"


@api_view(["GET"])
def my_lab_history(request):
    """?code=hemoglobine&days=1095&relative_id= : mes valeurs successives pour ce paramètre."""
    user = require_user(request)
    code = get_str(request.query_params, "code", required=True, max_len=60)
    days = get_int(request.query_params, "days", default=HISTORY_DAYS, min_value=30, max_value=HISTORY_DAYS)
    relative = None
    if relative_id := request.query_params.get("relative_id"):
        from accounts.models import Relative

        relative = Relative.objects.filter(id=relative_id, owner=user).first()
        if not relative:
            raise not_found("Proche introuvable")
    return Response(history_for(user, code, days=days, relative=relative))


@api_view(["GET"])
def patient_lab_history(request, patient_id):
    """Même courbe, pour un médecin qui suit le patient (mêmes droits que la fiche patient)."""
    from accounts.models import User
    from appointments.views import my_doctor
    from medical.views import doctor_can_see_patient

    user = require_user(request)
    doctor = my_doctor(user)
    if not doctor_can_see_patient(user, patient_id):
        raise not_found("Patient introuvable")
    patient = User.objects.filter(id=patient_id).first()
    if not patient:
        raise not_found("Patient introuvable")
    code = get_str(request.query_params, "code", required=True, max_len=60)
    audit.log(request, "patient_file_viewed", patient=patient, via="courbe de biologie")
    return Response(history_for(patient, code, prescriber=doctor))


def codes_measured(patient, prescriber=None) -> list[dict]:
    """
    Paramètres déjà mesurés au moins deux fois : ceux qui valent la peine d'être suivis en courbe.
    `prescriber` limite le décompte à ce que ce médecin a le droit de lire (voir `history_for`).
    """
    from django.db.models import Count

    rows = LabResult.objects.filter(order__patient=patient, order__status="completed", value__isnull=False)
    if prescriber is not None:
        rows = rows.filter(Q(order__doctor=prescriber) | Q(order__results__shares__doctor=prescriber))
    rows = rows.values("code").annotate(n=Count("id", distinct=True)).filter(n__gte=2)
    out = []
    for row in rows:
        analyte = analytes.BY_CODE.get(row["code"])
        if analyte:
            out.append({"code": analyte.code, "label": analyte.label, "unit": analyte.unit, "count": row["n"]})
    return sorted(out, key=lambda x: x["label"])
