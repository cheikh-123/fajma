"""
Adhésion et renouvellement CMU payés par mobile money.

Ce que Fajma fait : recueillir la demande du ménage, encaisser la cotisation annuelle en ligne, la
transmettre à la mutuelle, puis enregistrer le numéro d'adhérent délivré — ce qui rend la couverture
immédiatement utilisable dans l'application (tiers payant à la réservation, part patient calculée).

Ce que Fajma ne fait pas : décider de l'adhésion. C'est la mutuelle qui l'accorde ; l'administration
Fajma ne fait que reporter sa réponse. Tant qu'aucune convention n'est signée avec l'Agence de la CMU,
cette transmission reste manuelle, comme les virements aux médecins.

Le patient voit en clair la période d'observation : une adhésion payée aujourd'hui ne couvre pas les
soins de demain, et ne pas le dire serait une tromperie.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.views import require_admin
from audit import log as audit
from notifications.service import notify
from sunusante.api import ApiError, body, get_int, get_str, get_uuid, iso, not_found, require_user

from .models import Insurer, Mutuelle, MutuelleEnrollment, PatientCoverage

MAX_MEMBERS = 15
# Un renouvellement s'ouvre dans les deux mois qui précèdent la fin, et le rappel part à ce moment-là.
RENEWAL_WINDOW_DAYS = 60


def mutuelle_dict(m: Mutuelle) -> dict:
    return {
        "id": str(m.id),
        "name": m.name,
        "region": m.region,
        "department": m.department or None,
        "commune": m.commune,
        "address": m.address or None,
        "phone": m.phone or None,
        "annual_contribution": m.annual_contribution,
        "waiting_period_days": m.waiting_period_days,
        "coverage_percent": m.coverage_percent,
        "is_active": m.is_active,
        "insurer": m.insurer.name,
    }


def enrollment_dict(e: MutuelleEnrollment, *, for_admin: bool = False) -> dict:
    today = timezone.localdate()
    data = {
        "id": str(e.id),
        "reference": e.reference,
        "kind": e.kind,
        "kind_label": e.get_kind_display(),
        "status": e.status,
        "status_label": e.get_status_display(),
        "mutuelle": mutuelle_dict(e.mutuelle),
        "members": e.members or [],
        "people_count": e.people_count,
        "unit_amount": e.unit_amount,
        "amount": e.amount,
        "months": e.months,
        "created_at": iso(e.created_at),
        "paid_at": iso(e.paid_at),
        "checkout_url": e.checkout_url or None,
        "receipt_number": e.receipt_number,
        "member_number": e.member_number or None,
        "valid_from": e.valid_from.isoformat() if e.valid_from else None,
        "valid_until": e.valid_until.isoformat() if e.valid_until else None,
        "refusal_reason": e.refusal_reason or None,
        "covering": bool(e.status == "active" and e.valid_from and e.valid_from <= today and (not e.valid_until or e.valid_until >= today)),
        "days_until_end": (e.valid_until - today).days if e.valid_until else None,
        "renewable": renewable(e, today),
    }
    if for_admin:
        data["holder"] = {"id": str(e.user_id), "full_name": e.user.full_name, "phone": e.user.phone or None}
    return data


def renewable(e: MutuelleEnrollment, today=None) -> bool:
    """Un renouvellement n'a de sens que pour une adhésion active dont la fin approche (ou est passée)."""
    today = today or timezone.localdate()
    if e.status != "active" or not e.valid_until:
        return False
    return (e.valid_until - today).days <= RENEWAL_WINDOW_DAYS


def _members(data: dict, user) -> list[dict]:
    """
    Personnes couvertes : le titulaire, puis les proches qu'il a déclarés (`relative_ids`). Les noms sont
    figés dans la demande : c'est ce qui est transmis à la mutuelle.
    """
    from accounts.models import Relative

    members = [
        {
            "name": user.full_name,
            "birth_date": user.birth_date.isoformat() if user.birth_date else None,
            "relative_id": None,
            "holder": True,
        }
    ]
    ids = data.get("relative_ids") or []
    if not isinstance(ids, list):
        raise ApiError("Liste de proches invalide")
    if len(ids) + 1 > MAX_MEMBERS:
        raise ApiError(f"Au plus {MAX_MEMBERS} personnes par adhésion")
    relatives = list(Relative.objects.filter(id__in=[str(i) for i in ids], owner=user))
    if len(relatives) != len(set(str(i) for i in ids)):
        raise ApiError("Certains proches sont introuvables")
    for r in relatives:
        members.append(
            {
                "name": r.full_name,
                "birth_date": r.birth_date.isoformat() if r.birth_date else None,
                "relative_id": str(r.id),
                "holder": False,
            }
        )
    return members


# ── Patient ──────────────────────────────────────────────────────────


@api_view(["GET"])
def list_mutuelles(request):
    """?commune=&region= : mutuelles CMU ouvertes à l'adhésion."""
    require_user(request)
    qs = Mutuelle.objects.filter(is_active=True).select_related("insurer")
    if commune := get_str(request.query_params, "commune", max_len=120):
        qs = qs.filter(commune__icontains=commune)
    if region := get_str(request.query_params, "region", max_len=80):
        qs = qs.filter(region__icontains=region)
    return Response([mutuelle_dict(m) for m in qs[:200]])


@api_view(["GET", "POST"])
def my_enrollments(request):
    """
    GET : mes adhésions (en cours, actives, passées).
    POST {mutuelle_id, relative_ids?, kind?} : nouvelle demande, renvoie le lien de paiement mobile.
    """
    user = require_user(request)
    if request.method == "POST":
        from payments.paydunya import create_invoice

        data = body(request)
        mutuelle = Mutuelle.objects.filter(id=get_uuid(data, "mutuelle_id"), is_active=True).select_related("insurer").first()
        if not mutuelle:
            raise not_found("Mutuelle introuvable")
        kind = get_str(data, "kind", max_len=15) or "adhesion"
        if kind not in {k for k, _ in MutuelleEnrollment.KINDS}:
            raise ApiError("Type de demande invalide")
        if MutuelleEnrollment.objects.filter(user=user, status="pending").exists():
            raise ApiError("Une demande est déjà en attente de paiement : terminez-la ou laissez-la expirer")
        current = MutuelleEnrollment.objects.filter(user=user, status="active").order_by("-valid_until").first()
        if kind == "adhesion" and current and current.valid_until and current.valid_until >= timezone.localdate():
            raise ApiError("Vous avez déjà une adhésion active : utilisez le renouvellement")
        if kind == "renouvellement":
            if not current:
                raise ApiError("Aucune adhésion à renouveler")
            if not renewable(current):
                raise ApiError(f"Le renouvellement s'ouvre {RENEWAL_WINDOW_DAYS} jours avant la fin de l'adhésion")
        members = _members(data, user)
        enrollment = MutuelleEnrollment.objects.create(
            mutuelle=mutuelle,
            user=user,
            kind=kind,
            members=members,
            people_count=len(members),
            unit_amount=mutuelle.annual_contribution,
            amount=mutuelle.annual_contribution * len(members),
            reference=f"CMU-{secrets.token_hex(4).upper()}",
        )
        site = settings.PUBLIC_SITE_URL
        who = "Renouvellement" if kind == "renouvellement" else "Adhésion"
        token, url = create_invoice(
            amount=enrollment.amount,
            description=f"{who} CMU — {mutuelle.name} — {len(members)} personne(s) — réf. {enrollment.reference}",
            payment_id=f"cmu:{enrollment.id}",
            return_url=f"{site}/dossier?cmu={enrollment.id}",
            cancel_url=f"{site}/dossier?cmu={enrollment.id}",
            callback_url=f"{site}/api/payments/paydunya/webhook",
        )
        enrollment.provider_token, enrollment.checkout_url = token, url
        enrollment.save(update_fields=["provider_token", "checkout_url", "updated_at"])
        return Response(enrollment_dict(enrollment))
    qs = MutuelleEnrollment.objects.filter(user=user).select_related("mutuelle__insurer", "user")
    return Response([enrollment_dict(e) for e in qs[:50]])


@api_view(["POST"])
def refresh_enrollment(request, enrollment_id):
    """Relit l'état du paiement chez l'opérateur (retour de la page de paiement)."""
    user = require_user(request)
    enrollment = (
        MutuelleEnrollment.objects.filter(id=enrollment_id, user=user).select_related("mutuelle__insurer", "user").first()
    )
    if not enrollment:
        raise not_found("Demande introuvable")
    sync_enrollment(enrollment)
    enrollment.refresh_from_db()
    return Response(enrollment_dict(enrollment))


def sync_enrollment(enrollment: MutuelleEnrollment) -> str:
    """
    Relit l'état du paiement chez l'opérateur, **seulement tant que la demande attend ce paiement**.

    Au-delà, la demande a sa propre vie : payée (en attente de la mutuelle), active (numéro d'adhérent
    délivré) ou refusée. Relire la facture à ce moment-là la ramènerait à « payée » — une adhésion
    active redeviendrait en attente, une demande refusée reviendrait d'entre les morts, et le ménage
    comme l'administration recevraient une seconde fois l'avis de cotisation reçue. Le patient pouvant
    appeler le rafraîchissement lui-même, la garde est posée ici et non chez l'appelant.
    """
    from payments.paydunya import sync_invoice

    if enrollment.status != "pending":
        return enrollment.status
    return sync_invoice(enrollment, on_paid)


def on_paid(enrollment: MutuelleEnrollment) -> None:
    """Cotisation encaissée : la demande part à la mutuelle (transmission par l'administration)."""
    from accounts.models import User

    enrollment.status = "paid"
    enrollment.save(update_fields=["status", "updated_at"])
    notify(
        enrollment.user,
        kind="cmu",
        title="Cotisation CMU reçue",
        body=f"Réf. {enrollment.reference} — {enrollment.amount:,} F pour {enrollment.people_count} personne(s). ".replace(",", " ")
        + "Votre demande est transmise à la mutuelle ; vous recevrez votre numéro d'adhérent.",
        link="/dossier#cmu",
        sms=True,
        email=True,
    )
    for admin in User.objects.filter(is_staff=True, is_active=True)[:10]:
        notify(
            admin,
            kind="cmu",
            title="Adhésion CMU à transmettre",
            body=f"{enrollment.user.full_name} — {enrollment.mutuelle.name} — réf. {enrollment.reference}.",
            link="/admin",
        )


# ── Administration ───────────────────────────────────────────────────


@api_view(["GET", "POST"])
def admin_mutuelles(request):
    """GET : toutes les mutuelles. POST {name, region, commune, …} : en créer une ; {id, …} : la modifier."""
    require_admin(request)
    if request.method == "POST":
        from .reference import ensure_insurers

        data = body(request)
        ensure_insurers(Insurer)
        insurer = Insurer.objects.filter(slug="cmu-mutuelle").first()
        if not insurer:
            raise ApiError("Organisme CMU introuvable dans la liste des organismes")
        if existing_id := get_uuid(data, "id", required=False):
            m = Mutuelle.objects.filter(id=existing_id).first()
            if not m:
                raise not_found("Mutuelle introuvable")
        else:
            m = Mutuelle(insurer=insurer)
        if "name" in data or not m.pk:
            m.name = get_str(data, "name", required=True, min_len=2, max_len=160)
        if "region" in data or not m.pk:
            m.region = get_str(data, "region", required=True, min_len=2, max_len=80)
        if "commune" in data or not m.pk:
            m.commune = get_str(data, "commune", required=True, min_len=2, max_len=120)
        if "department" in data:
            m.department = get_str(data, "department", max_len=80) or ""
        if "address" in data:
            m.address = get_str(data, "address", max_len=200) or ""
        if "phone" in data:
            m.phone = get_str(data, "phone", max_len=30) or ""
        if "annual_contribution" in data:
            m.annual_contribution = get_int(data, "annual_contribution", min_value=100, max_value=500_000) or m.annual_contribution
        if "waiting_period_days" in data:
            value = get_int(data, "waiting_period_days", min_value=0, max_value=365)
            m.waiting_period_days = value if value is not None else m.waiting_period_days
        if "coverage_percent" in data:
            m.coverage_percent = get_int(data, "coverage_percent", min_value=1, max_value=100) or m.coverage_percent
        if "is_active" in data:
            m.is_active = bool(data.get("is_active"))
        m.save()
        audit.log(request, "admin_mutuelle_saved", mutuelle=str(m.id))
    return Response([mutuelle_dict(m) for m in Mutuelle.objects.select_related("insurer")[:300]])


@api_view(["GET"])
def admin_enrollments(request):
    """Demandes CMU : d'abord celles qui attendent d'être transmises et validées."""
    require_admin(request)
    qs = MutuelleEnrollment.objects.select_related("mutuelle__insurer", "user")
    if status := get_str(request.query_params, "statut", max_len=10):
        qs = qs.filter(status=status)
    else:
        qs = qs.exclude(status__in=("pending", "failed"))
    return Response([enrollment_dict(e, for_admin=True) for e in qs[:200]])


@api_view(["POST"])
def admin_decide_enrollment(request, enrollment_id):
    """
    {member_number, valid_from?, months?} : la mutuelle a accordé l'adhésion → elle devient active et la
    couverture est créée pour chaque personne, ce qui active le tiers payant dans Fajma.
    {refuse: true, reason} : la mutuelle a refusé.
    """
    require_admin(request)
    enrollment = (
        MutuelleEnrollment.objects.filter(id=enrollment_id).select_related("mutuelle__insurer", "user").first()
    )
    if not enrollment:
        raise not_found("Demande introuvable")
    if enrollment.status not in ("paid", "active"):
        raise ApiError("Cette demande n'est pas payée : rien à transmettre")
    data = body(request)
    if data.get("refuse"):
        enrollment.status = "refused"
        enrollment.refusal_reason = get_str(data, "reason", required=True, min_len=3, max_len=200)
        enrollment.validated_by, enrollment.validated_at = request.user, timezone.now()
        enrollment.save()
        audit.log(request, "admin_cmu_refused", patient=enrollment.user, target=enrollment)
        notify(
            enrollment.user,
            kind="cmu",
            title="Adhésion CMU refusée",
            body=f"{enrollment.refusal_reason} Votre cotisation vous sera remboursée : l'équipe Fajma vous contacte.",
            link="/dossier#cmu",
            sms=True,
            email=True,
        )
        return Response(enrollment_dict(enrollment, for_admin=True))

    number = get_str(data, "member_number", required=True, min_len=2, max_len=40)
    months = get_int(data, "months", default=enrollment.months, min_value=1, max_value=36)
    start = _date(data, "valid_from")
    if not start:
        # Adhésion : la prise en charge commence après la période d'observation. Renouvellement : tout de suite.
        base = (enrollment.paid_at or timezone.now()).date()
        wait = enrollment.mutuelle.waiting_period_days if enrollment.kind == "adhesion" else 0
        start = base + timedelta(days=wait)
    with transaction.atomic():
        enrollment.member_number = number
        enrollment.months = months
        enrollment.valid_from = start
        enrollment.valid_until = start + timedelta(days=round(months * 30.44))
        enrollment.status = "active"
        enrollment.validated_by, enrollment.validated_at = request.user, timezone.now()
        enrollment.refusal_reason = ""
        enrollment.save()
        _apply_coverages(enrollment)
    audit.log(request, "admin_cmu_validated", patient=enrollment.user, target=enrollment, member_number=number)
    notify(
        enrollment.user,
        kind="cmu",
        title="Adhésion CMU active",
        body=f"Numéro d'adhérent {number}. Prise en charge à {enrollment.mutuelle.coverage_percent} % "
        f"du {start.isoformat()} au {enrollment.valid_until.isoformat()}.",
        link="/dossier#cmu",
        sms=True,
        email=True,
    )
    return Response(enrollment_dict(enrollment, for_admin=True))


def _date(data: dict, key: str):
    from datetime import date

    raw = data.get(key)
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError as err:
        raise ApiError("Date invalide") from err


def _apply_coverages(enrollment: MutuelleEnrollment) -> int:
    """
    Crée (ou met à jour) la prise en charge de chaque personne couverte, pour que la réservation d'un
    rendez-vous propose la CMU sans ressaisie. Le numéro d'adhérent est celui du ménage.
    """
    from accounts.models import Relative

    count = 0
    for member in enrollment.members or []:
        relative = None
        if member.get("relative_id"):
            relative = Relative.objects.filter(id=member["relative_id"], owner=enrollment.user).first()
            if not relative:
                continue
        coverage = PatientCoverage.objects.filter(
            user=enrollment.user, relative=relative, insurer=enrollment.mutuelle.insurer
        ).first()
        if not coverage:
            coverage = PatientCoverage(user=enrollment.user, relative=relative, insurer=enrollment.mutuelle.insurer)
        coverage.member_number = enrollment.member_number
        coverage.coverage_percent = enrollment.mutuelle.coverage_percent
        coverage.valid_until = enrollment.valid_until
        coverage.save()
        count += 1
    return count


# ── Rappel de renouvellement (manage.py send_reminders) ──────────────


def send_cmu_reminders(now=None) -> int:
    """Prévient le ménage quand son adhésion arrive à échéance, une seule fois par adhésion."""
    now = now or timezone.now()
    today = now.date()
    limit = today + timedelta(days=RENEWAL_WINDOW_DAYS)
    qs = MutuelleEnrollment.objects.filter(
        status="active", renewal_reminded_at__isnull=True, valid_until__isnull=False, valid_until__lte=limit, user__is_active=True
    ).select_related("user", "mutuelle")
    sent = 0
    for e in qs:
        days = (e.valid_until - today).days
        when = f"dans {days} jours" if days > 0 else "est terminée"
        notify(
            e.user,
            kind="cmu",
            title="Renouvellement CMU",
            body=f"Votre adhésion à {e.mutuelle.name} {when}. Renouvelez-la en ligne pour ne pas perdre la prise en charge"
            + (f" (période d'observation de {e.mutuelle.waiting_period_days} jours en cas de réadhésion)." if e.mutuelle.waiting_period_days else "."),
            link="/dossier#cmu",
            sms=True,
            email=True,
        )
        e.renewal_reminded_at = now
        e.save(update_fields=["renewal_reminded_at", "updated_at"])
        sent += 1
    return sent
