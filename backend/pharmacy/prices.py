"""
Prix et disponibilités : le pharmacien tient le catalogue de son officine, le patient compare.

- Pharmacien : liste, ajoute, met à jour ou retire une présentation (générique ou marque) avec son prix.
- Patient : pour une de ses ordonnances, l'équivalent générique le moins cher et les officines qui l'ont.
- Médecin : pendant la rédaction, le prix indicatif du produit et de son générique (sans identité d'officine
  imposée au patient : c'est une information de coût, pas une orientation commerciale).
"""

from __future__ import annotations

from django.db.models import Q
from rest_framework.decorators import api_view
from rest_framework.response import Response

from audit import log as audit
from directory.models import Pharmacy
from medical import substitution as subst
from medical.medicines import BY_CODE
from medical.models import Prescription
from sunusante.api import ApiError, body, forbidden, get_int, get_str, get_uuid, iso, not_found, require_user

from . import offers as offers_mod
from .models import MedicineStock

MAX_STOCK_LINES = 600


def stock_dict(s: MedicineStock) -> dict:
    med = BY_CODE.get(s.code)
    return {
        "id": str(s.id),
        "pharmacy_id": str(s.pharmacy_id),
        "code": s.code,
        "dci": med.dci if med else s.code,
        "group": med.group if med else None,
        "presentation": s.presentation,
        "is_generic": s.is_generic,
        "price": s.price,
        "available": s.available,
        "note": s.note or None,
        "updated_at": iso(s.updated_at),
        "stale": offers_mod.is_stale(s.updated_at),
    }


def _my_pharmacies(user) -> list:
    from .views import _my_pharmacy_ids

    ids = _my_pharmacy_ids(user)
    if not ids:
        raise forbidden("Compte non rattaché à une pharmacie")
    return ids


# ── Pharmacien : catalogue de l'officine ─────────────────────────────


@api_view(["GET", "POST"])
def my_stock(request):
    """
    GET : les présentations déclarées par mes officines.
    POST {pharmacy_id, code, presentation, price, available?, note?} : ajoute ou met à jour une ligne.
    POST {delete_id} : retire une ligne.
    """
    user = require_user(request)
    ids = _my_pharmacies(user)
    if request.method == "POST":
        data = body(request)
        if delete_id := get_uuid(data, "delete_id", required=False):
            deleted, _ = MedicineStock.objects.filter(id=delete_id, pharmacy_id__in=ids).delete()
            if not deleted:
                raise not_found("Ligne introuvable")
            return Response({"ok": True})
        pharmacy_id = get_uuid(data, "pharmacy_id", required=False) or ids[0]
        if pharmacy_id not in ids:
            raise forbidden("Cette officine n'est pas la vôtre")
        code = get_str(data, "code", required=True, max_len=60)
        med = BY_CODE.get(code)
        if not med:
            raise ApiError("Médicament inconnu du catalogue national")
        wanted = get_str(data, "presentation", required=True, max_len=120)
        match = next((p for p in subst.presentations(code) if p.label.lower() == wanted.lower()), None)
        if not match:
            raise ApiError(f"« {wanted} » n'est pas une présentation connue de {med.dci}")
        price = get_int(data, "price", min_value=1, max_value=10_000_000)
        if price is None:
            raise ApiError("Indiquez le prix de la boîte en F CFA")
        count = MedicineStock.objects.filter(pharmacy_id=pharmacy_id).count()
        line = MedicineStock.objects.filter(pharmacy_id=pharmacy_id, code=code, presentation=match.label).first()
        if not line and count >= MAX_STOCK_LINES:
            raise ApiError(f"Catalogue limité à {MAX_STOCK_LINES} lignes par officine")
        line = line or MedicineStock(pharmacy_id=pharmacy_id, code=code, presentation=match.label)
        line.is_generic = match.is_generic
        line.price = price
        line.available = bool(data.get("available", True))
        line.note = get_str(data, "note", max_len=120) or ""
        line.updated_by = user
        line.save()
        audit.log(request, "pharmacy_price_updated", pharmacy=str(pharmacy_id), medicine=code, presentation=match.label)
    qs = MedicineStock.objects.filter(pharmacy_id__in=ids).select_related("pharmacy")
    return Response(
        {
            "pharmacies": [{"id": str(p.id), "name": p.name, "city": p.city} for p in Pharmacy.objects.filter(id__in=ids)],
            "stock": [stock_dict(s) for s in qs[:MAX_STOCK_LINES]],
        }
    )


@api_view(["GET"])
def medicine_presentations(request):
    """Catalogue national vu par le pharmacien : un produit, ses présentations (générique et marques)."""
    require_user(request)
    _my_pharmacies(request.user)
    return Response(
        {
            "medicines": [
                {
                    "code": med.code,
                    "dci": med.dci,
                    "group": med.group,
                    "forms": med.forms,
                    "essential": med.essential,
                    "presentations": [{"label": p.label, "kind": p.kind, "is_generic": p.is_generic} for p in subst.presentations(med.code)],
                }
                for med in sorted(BY_CODE.values(), key=lambda m: m.dci)
            ]
        }
    )


# ── Patient : équivalents et prix de mon ordonnance ──────────────────


@api_view(["GET"])
def prescription_substitutions(request, prescription_id):
    """
    ?city= : pour chaque ligne de l'ordonnance, l'équivalent générique le moins cher et où le trouver.
    Accessible au patient, au médecin prescripteur, et au pharmacien qui a l'ordonnance en cours.
    """
    user = require_user(request)
    p = (
        Prescription.objects.filter(
            Q(patient=user) | Q(doctor__user=user) | Q(orders__pharmacy__members__user=user, orders__status__in=("sent", "preparing", "ready")),
            id=prescription_id,
        )
        .distinct()
        .select_related("patient")
        .first()
    )
    if not p:
        raise not_found("Ordonnance introuvable")
    city = get_str(request.query_params, "city", max_len=80)
    if city is None and p.patient_id == user.id:
        city = user.city or None
    result = offers_mod.substitutions(p.items or [], city=city)
    result["prescription"] = {"id": str(p.id), "reference": p.reference}
    return Response(result)


# ── Recherche publique d'un prix (patient) ───────────────────────────


@api_view(["GET"])
def medicine_prices(request):
    """?q=amoxicilline&city=Dakar : prix et disponibilités déclarés pour un produit et ses équivalents."""
    require_user(request)
    query = get_str(request.query_params, "q", required=True, min_len=2, max_len=120)
    city = get_str(request.query_params, "city", max_len=80)
    found = subst.find_presentation(query)
    if not found:
        return Response({"found": False, "query": query, "offers": [], "presentations": []})
    med = BY_CODE[found.code]
    by_code = offers_mod.collect_offers({found.code}, city=city)
    return Response(
        {
            "found": True,
            "query": query,
            "city": city or None,
            "medicine": {"code": med.code, "dci": med.dci, "group": med.group, "forms": med.forms, "essential": med.essential},
            "presentations": [{"label": pres.label, "kind": pres.kind, "is_generic": pres.is_generic} for pres in subst.presentations(med.code)],
            "offers": by_code.get(found.code, [])[: offers_mod.MAX_OFFERS_PER_LINE * 2],
        }
    )
