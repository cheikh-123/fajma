"""
Référence et contre-référence.

- Médecin référent : rédige la lettre à l'issue d'une consultation, suit ce qui est revenu, et peut
  noter lui-même une contre-référence revenue sur papier.
- Médecin destinataire (inscrit sur Fajma) : voit les patients qu'on lui adresse, accuse réception,
  accède aux documents joints, répond par la contre-référence.
- Patient : lit et emporte sa lettre, et voit la réponse quand elle arrive.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from appointments.models import Appointment
from appointments.views import my_doctor
from audit import log as audit
from directory.models import Doctor, Specialty
from medical.issuer import issuer_public, issuer_snapshot, missing_mentions, require_started
from medical.models import DocumentShare, MedicalDocument
from notifications.service import notify
from sunusante.api import ApiError, body, get_choice, get_str, get_uuid, iso, not_found, require_user

from .models import LEVELS, URGENCIES, Referral

MAX_DOCUMENTS = 10


def referral_dict(r: Referral, *, for_patient: bool = False) -> dict:
    data = {
        "id": str(r.id),
        "reference": r.reference,
        "status": r.status,
        "status_label": r.get_status_display(),
        "urgency": r.urgency,
        "urgency_label": r.get_urgency_display(),
        "to_level": r.to_level,
        "to_level_label": r.get_to_level_display(),
        "to_city": r.to_city or None,
        "to_structure": r.to_structure or None,
        "to_specialty": r.to_specialty.name if r.to_specialty_id else None,
        "to_doctor": {"id": str(r.to_doctor_id), "full_name": r.to_doctor.full_name} if r.to_doctor_id else None,
        "destination": r.destination,
        "reason": r.reason,
        "summary": r.summary,
        "done": r.done or None,
        "question": r.question or None,
        "created_at": iso(r.created_at),
        "received_at": iso(r.received_at),
        "answered_at": iso(r.answered_at),
        "subject_name": r.subject_name,
        "for_relative": r.relative.full_name if r.relative_id else None,
        "from_doctor": {
            "id": str(r.from_doctor_id),
            "full_name": r.from_doctor.full_name,
            "specialty": r.from_doctor.specialty.name if r.from_doctor.specialty_id else None,
            "city": r.from_doctor.city,
            "phone": r.from_doctor.practice_phone or None,
        },
        "issuer": issuer_public(r.issuer, r.from_doctor),
        "documents": [
            {"id": str(d.id), "title": d.title, "category": d.category, "url": f"/api/documents/{d.id}/download"}
            for d in r.documents.all()
        ],
        "answer": (
            {
                "diagnosis": r.answer_diagnosis or None,
                "body": r.answer_body,
                "treatment": r.answer_treatment or None,
                "followup": r.answer_followup or None,
                "on_paper": r.answer_on_paper,
                "doctor": r.answered_by.full_name if r.answered_by_id else None,
                "issuer": issuer_public(r.answer_issuer, r.answered_by) if r.answered_by_id else None,
                "answered_at": iso(r.answered_at),
            }
            if r.status == "answered"
            else None
        ),
    }
    if not for_patient:
        data["patient"] = {
            "id": str(r.patient_id),
            "full_name": r.patient.full_name,
            "phone": r.patient.phone or None,
            "birth_date": (r.relative or r.patient).birth_date.isoformat() if (r.relative or r.patient).birth_date else None,
            "sex": getattr(r.relative or r.patient, "sex", "") or None,
        }
    return data


def _referrals():
    return Referral.objects.select_related(
        "patient", "relative", "from_doctor__specialty", "to_doctor", "to_specialty", "answered_by"
    ).prefetch_related("documents")


# ── Médecin référent ─────────────────────────────────────────────────


@api_view(["POST"])
def create_referral(request, appointment_id):
    """
    {to_doctor_id? | to_structure?, to_specialty_id?, to_level, to_city?, urgency, reason, summary,
    done?, question?, document_ids?} : lettre de référence rédigée à l'issue d'une consultation.
    """
    doctor = my_doctor(require_user(request))
    appt = (
        Appointment.objects.filter(Q(doctor=doctor) | Q(practitioner=doctor), id=appointment_id, status__in=("confirmed", "completed"))
        .exclude(patient=None)
        .select_related("patient", "relative", "location", "doctor")
        .first()
    )
    if not appt:
        raise not_found("Rendez-vous introuvable (confirmé ou terminé, avec un patient inscrit)")
    require_started(appt)
    if missing := missing_mentions(doctor):
        raise ApiError("Avant d'adresser un patient, complétez dans « Ordonnances : en-tête et signature » : " + ", ".join(missing) + ".")
    data = body(request)
    to_doctor = None
    if to_id := get_uuid(data, "to_doctor_id", required=False):
        to_doctor = Doctor.objects.filter(id=to_id, user__is_active=True).select_related("user").first()
        if not to_doctor:
            raise not_found("Confrère introuvable")
        if to_doctor.id == doctor.id:
            raise ApiError("Vous ne pouvez pas vous adresser le patient à vous-même")
    structure = get_str(data, "to_structure", max_len=160) or ""
    if not to_doctor and not structure:
        raise ApiError("Indiquez le confrère ou la structure à qui vous adressez le patient")
    specialty = None
    if specialty_id := get_uuid(data, "to_specialty_id", required=False):
        specialty = Specialty.objects.filter(id=specialty_id).first()
        if not specialty:
            raise not_found("Spécialité introuvable")
    documents = _documents(data, appt.patient, doctor)
    with transaction.atomic():
        referral = Referral.objects.create(
            appointment=appt,
            patient=appt.patient,
            relative=appt.relative,
            from_doctor=doctor,
            to_doctor=to_doctor,
            to_specialty=specialty or (to_doctor.specialty if to_doctor else None),
            to_structure=structure,
            to_level=get_choice(data, "to_level", {k for k, _ in LEVELS}, default="centre"),
            to_city=get_str(data, "to_city", max_len=80) or (to_doctor.city if to_doctor else ""),
            urgency=get_choice(data, "urgency", {k for k, _ in URGENCIES}, default="programmee"),
            reason=get_str(data, "reason", required=True, min_len=3, max_len=300),
            summary=get_str(data, "summary", required=True, min_len=10, max_len=3000),
            done=get_str(data, "done", max_len=2000) or "",
            question=get_str(data, "question", max_len=300) or "",
            issuer=issuer_snapshot(doctor, appt),
        )
        referral.documents.set(documents)
        # Le confrère destinataire doit pouvoir ouvrir les documents joints à la lettre.
        for doc in documents:
            if to_doctor:
                DocumentShare.objects.get_or_create(document=doc, doctor=to_doctor)
    audit.log(request, "referral_sent", patient=appt.patient, target=referral, to=referral.destination)
    urgent = referral.urgency != "programmee"
    if to_doctor:
        notify(
            to_doctor.user,
            kind="referral",
            title=f"Patient adressé par {doctor.full_name}",
            body=f"{referral.subject_name} — {referral.reason} ({referral.get_urgency_display().lower()}).",
            link="/pro?onglet=references",
            sms=urgent,
            email=True,
        )
    notify(
        appt.patient,
        kind="referral",
        title="Lettre de référence disponible",
        body=f"{doctor.full_name} vous adresse à {referral.destination}. Présentez la lettre {referral.reference}.",
        link="/dossier#references",
        sms=True,
    )
    return Response(referral_dict(referral))


def _documents(data: dict, patient, doctor) -> list[MedicalDocument]:
    """Documents joints : uniquement ceux que le patient a partagés avec le médecin référent."""
    ids = data.get("document_ids") or []
    if not ids:
        return []
    if not isinstance(ids, list) or len(ids) > MAX_DOCUMENTS:
        raise ApiError(f"Au plus {MAX_DOCUMENTS} documents joints")
    documents = list(MedicalDocument.objects.filter(id__in=ids, patient=patient, shares__doctor=doctor).distinct())
    if len(documents) != len(set(str(i) for i in ids)):
        raise ApiError("Certains documents ne vous ont pas été partagés par le patient")
    return documents


@api_view(["GET"])
def my_referrals(request):
    """Médecin : ?sens=recus (patients qu'on m'adresse) ou ?sens=envoyes (mes références)."""
    doctor = my_doctor(require_user(request))
    sens = request.query_params.get("sens") or "recus"
    if sens == "envoyes":
        qs = _referrals().filter(from_doctor=doctor)
    else:
        qs = _referrals().filter(to_doctor=doctor).exclude(status="cancelled")
    return Response([referral_dict(r) for r in qs[:100]])


@api_view(["POST"])
def cancel_referral(request, referral_id):
    """Le médecin référent annule une lettre tant qu'elle n'a pas reçu de réponse."""
    doctor = my_doctor(require_user(request))
    referral = _referrals().filter(id=referral_id, from_doctor=doctor).first()
    if not referral:
        raise not_found("Lettre introuvable")
    if referral.status == "answered":
        raise ApiError("Une contre-référence est déjà arrivée : la lettre ne peut plus être annulée")
    referral.status = "cancelled"
    referral.save(update_fields=["status", "updated_at"])
    return Response(referral_dict(referral))


@api_view(["POST"])
def record_paper_answer(request, referral_id):
    """
    {answer_diagnosis?, answer_body, answer_treatment?, answer_followup?} : contre-référence revenue sur
    papier (structure hors Fajma). Le référent la saisit pour qu'elle reste dans le dossier du patient.
    """
    doctor = my_doctor(require_user(request))
    referral = _referrals().filter(id=referral_id, from_doctor=doctor).first()
    if not referral:
        raise not_found("Lettre introuvable")
    if referral.status == "answered":
        raise ApiError("Cette lettre a déjà sa contre-référence")
    data = body(request)
    referral.answer_body = get_str(data, "answer_body", required=True, min_len=5, max_len=3000)
    referral.answer_diagnosis = get_str(data, "answer_diagnosis", max_len=300) or ""
    referral.answer_treatment = get_str(data, "answer_treatment", max_len=2000) or ""
    referral.answer_followup = get_str(data, "answer_followup", max_len=300) or ""
    referral.answer_on_paper = True
    referral.status, referral.answered_at = "answered", timezone.now()
    referral.save()
    audit.log(request, "counter_referral", patient=referral.patient, target=referral, on_paper=True)
    return Response(referral_dict(referral))


# ── Médecin destinataire ─────────────────────────────────────────────


def _received(doctor, referral_id) -> Referral:
    referral = _referrals().filter(id=referral_id, to_doctor=doctor).exclude(status="cancelled").first()
    if not referral:
        raise not_found("Lettre introuvable")
    return referral


@api_view(["POST"])
def mark_received(request, referral_id):
    """Le destinataire accuse réception : le référent et le patient savent que la lettre est arrivée."""
    doctor = my_doctor(require_user(request))
    referral = _received(doctor, referral_id)
    if referral.status == "sent":
        referral.status, referral.received_at = "received", timezone.now()
        referral.save(update_fields=["status", "received_at", "updated_at"])
        audit.log(request, "referral_received", patient=referral.patient, target=referral)
        notify(
            referral.from_doctor.user,
            kind="referral",
            title="Référence reçue",
            body=f"{doctor.full_name} a reçu votre lettre {referral.reference} ({referral.subject_name}).",
            link="/pro?onglet=references",
        )
    return Response(referral_dict(referral))


@api_view(["POST"])
def answer_referral(request, referral_id):
    """
    {answer_diagnosis?, answer_body, answer_treatment?, answer_followup?} : contre-référence du confrère.
    Le médecin référent et le patient sont prévenus ; la réponse reste dans le dossier.
    """
    doctor = my_doctor(require_user(request))
    referral = _received(doctor, referral_id)
    if referral.status == "answered":
        raise ApiError("Vous avez déjà répondu à cette lettre")
    if missing := missing_mentions(doctor):
        raise ApiError("Avant de signer une contre-référence, complétez : " + ", ".join(missing) + ".")
    data = body(request)
    referral.answer_body = get_str(data, "answer_body", required=True, min_len=10, max_len=3000)
    referral.answer_diagnosis = get_str(data, "answer_diagnosis", max_len=300) or ""
    referral.answer_treatment = get_str(data, "answer_treatment", max_len=2000) or ""
    referral.answer_followup = get_str(data, "answer_followup", max_len=300) or ""
    referral.answered_by = doctor
    referral.answer_issuer = issuer_snapshot(doctor)
    referral.status, referral.answered_at = "answered", timezone.now()
    referral.received_at = referral.received_at or referral.answered_at
    referral.save()
    audit.log(request, "counter_referral", patient=referral.patient, target=referral)
    notify(
        referral.from_doctor.user,
        kind="referral",
        title=f"Contre-référence : {referral.subject_name}",
        body=f"{doctor.full_name} a répondu — {referral.answer_diagnosis or referral.reason}."
        + (f" À poursuivre : {referral.answer_followup}" if referral.answer_followup else ""),
        link="/pro?onglet=references",
        email=True,
    )
    notify(
        referral.patient,
        kind="referral",
        title="Réponse du spécialiste disponible",
        body=f"{doctor.full_name} a répondu à la lettre de {referral.from_doctor.full_name}.",
        link="/dossier#references",
    )
    return Response(referral_dict(referral))


# ── Patient ──────────────────────────────────────────────────────────


@api_view(["GET"])
def my_patient_referrals(request):
    """Les lettres me concernant : à emporter chez le spécialiste, et la réponse quand elle arrive."""
    user = require_user(request)
    qs = _referrals().filter(patient=user).exclude(status="cancelled")
    return Response([referral_dict(r, for_patient=True) for r in qs[:50]])


@api_view(["GET"])
def get_referral(request, referral_id):
    """Une lettre : le patient, le référent et le destinataire peuvent la lire (et l'imprimer)."""
    user = require_user(request)
    referral = (
        _referrals()
        .filter(Q(patient=user) | Q(from_doctor__user=user) | Q(to_doctor__user=user), id=referral_id)
        .first()
    )
    if not referral:
        raise not_found("Lettre introuvable")
    if referral.patient_id != user.id:
        audit.log(request, "referral_viewed", patient=referral.patient, target=referral)
    return Response(referral_dict(referral, for_patient=referral.patient_id == user.id))


# ── Destinataires proposés au médecin ────────────────────────────────


@api_view(["GET"])
def referral_targets(request):
    """
    ?specialty=&city=&q= : confrères inscrits vers qui adresser un patient (vérifiés, actifs), avec leur
    niveau de plateau quand il est connu. Le médecin peut toujours écrire une structure à la main.
    """
    doctor = my_doctor(require_user(request))
    qs = Doctor.objects.filter(is_verified=True, user__is_active=True).exclude(id=doctor.id).select_related("specialty")
    if slug := (request.query_params.get("specialty") or "").strip():
        qs = qs.filter(specialty__slug=slug)
    if city := (request.query_params.get("city") or "").strip():
        qs = qs.filter(city__icontains=city)
    if q := (request.query_params.get("q") or "").strip():
        qs = qs.filter(full_name__icontains=q)
    return Response(
        {
            "levels": [{"code": code, "label": label} for code, label in LEVELS],
            "urgencies": [{"code": code, "label": label} for code, label in URGENCIES],
            "doctors": [
                {
                    "id": str(d.id),
                    "full_name": d.full_name,
                    "specialty": d.specialty.name if d.specialty_id else None,
                    "specialty_slug": d.specialty.slug if d.specialty_id else None,
                    "city": d.city,
                    "practice_name": d.practice_name or None,
                }
                for d in qs.order_by("full_name")[:60]
            ],
        }
    )
