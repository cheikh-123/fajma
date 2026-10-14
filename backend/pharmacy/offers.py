"""
Prix et disponibilités des médicaments en officine, et proposition du générique le moins cher.

Deux sources, toutes deux renseignées par les pharmaciens eux-mêmes — Fajma n'invente aucun prix :
1. le catalogue de l'officine (`MedicineStock`) : présentations, prix de la boîte, disponibilité ;
2. les réponses aux questions « avez-vous ce médicament ? » des trois derniers mois, quand un prix y a
   été indiqué (`MedicineAnswer.price`).

Un prix de plus de `MedicineStock.PRICE_STALE_DAYS` jours est marqué « à confirmer » : il reste utile
comme ordre de grandeur, mais l'écran dit qu'il doit être vérifié auprès de l'officine.

Règle absolue : aucune proposition quand le médecin a coché « non substituable » sur la ligne. La mention
du prescripteur s'impose au pharmacien ; l'écran l'affiche alors en clair au patient.
"""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from medical import substitution as subst
from medical.medicines import BY_CODE, normalize

from .models import MedicineStock

ANSWER_MAX_AGE_DAYS = 90
MAX_OFFERS_PER_LINE = 10
MAX_LINES = 15


def _pharmacy_dict(p) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "city": p.city,
        "district": p.district or None,
        "address": p.address,
        "phone": p.phone or None,
        "latitude": p.latitude,
        "longitude": p.longitude,
        "is_on_duty": p.on_duty_now,
    }


def is_stale(moment) -> bool:
    return moment < timezone.now() - timedelta(days=MedicineStock.PRICE_STALE_DAYS)


def stock_offers(codes: set[str], *, city: str | None = None, pharmacy_ids=None) -> list[dict]:
    """Lignes de catalogue déclarées par les officines, pour ces médicaments."""
    if not codes:
        return []
    qs = MedicineStock.objects.filter(code__in=codes, pharmacy__is_verified=True).select_related("pharmacy")
    if pharmacy_ids is not None:
        qs = qs.filter(pharmacy_id__in=pharmacy_ids)
    elif city:
        qs = qs.filter(pharmacy__city__iexact=city)
    return [
        {
            "code": s.code,
            "presentation": s.presentation,
            "is_generic": s.is_generic,
            "price": s.price,
            "available": s.available,
            "note": s.note or None,
            "updated_at": s.updated_at.isoformat(),
            "stale": is_stale(s.updated_at),
            "source": "catalogue",
            "pharmacy": _pharmacy_dict(s.pharmacy),
        }
        for s in qs[:400]
    ]


def answer_offers(codes: set[str], *, city: str | None = None) -> list[dict]:
    """Prix communiqués dans les réponses récentes aux questions de disponibilité."""
    from .models import MedicineAnswer

    if not codes:
        return []
    since = timezone.now() - timedelta(days=ANSWER_MAX_AGE_DAYS)
    qs = (
        MedicineAnswer.objects.filter(
            status="available", price__isnull=False, answered_at__gte=since, pharmacy__is_verified=True
        )
        .select_related("pharmacy", "query")
        .order_by("-answered_at")
    )
    if city:
        qs = qs.filter(pharmacy__city__iexact=city)
    out = []
    for a in qs[:300]:
        found = subst.find_presentation(a.query.medicine)
        if not found or found.code not in codes:
            continue
        out.append(
            {
                "code": found.code,
                "presentation": found.label,
                "is_generic": found.is_generic,
                "price": a.price,
                "available": True,
                "note": a.note or None,
                "updated_at": a.answered_at.isoformat(),
                "stale": is_stale(a.answered_at),
                "source": "reponse",
                "pharmacy": _pharmacy_dict(a.pharmacy),
            }
        )
    return out


def collect_offers(codes: set[str], *, city: str | None, pharmacy_ids=None) -> dict[str, list[dict]]:
    """Toutes les offres connues, par code de médicament, de la moins chère à la plus chère."""
    by_code: dict[str, list[dict]] = {c: [] for c in codes}
    seen: set[tuple] = set()
    for offer in stock_offers(codes, city=city, pharmacy_ids=pharmacy_ids) + answer_offers(codes, city=city):
        # Le catalogue de l'officine (lu en premier) prime sur une réponse plus ancienne pour le même produit.
        key = (offer["pharmacy"]["id"], offer["code"], normalize(offer["presentation"]))
        if key in seen:
            continue
        seen.add(key)
        by_code.setdefault(offer["code"], []).append(offer)
    for offers in by_code.values():
        offers.sort(key=lambda o: (not o["available"], o["price"]))
    return by_code


def _francs(amount: int) -> str:
    return f"{amount:,}".replace(",", " ")


def _advice(prescribed, cheapest, saving, *, non_substitutable: bool, has_offer: bool) -> str:
    if non_substitutable:
        return "Le médecin a écrit « non substituable » : la pharmacie doit délivrer exactement ce produit."
    if not prescribed:
        return "Produit non reconnu dans le catalogue national : demandez à votre pharmacien s'il existe un générique."
    if not has_offer:
        return "Aucun prix communiqué pour l'instant. Demandez à votre pharmacien le prix du générique équivalent."
    if cheapest and saving:
        return (
            f"{cheapest['presentation']} contient la même substance et coûte {_francs(saving)} F de moins. "
            "Votre pharmacien peut vous le délivrer sans nouvelle ordonnance."
        )
    if prescribed.is_generic:
        return "C'est déjà le générique : c'est en général la présentation la moins chère."
    return "Aucun équivalent moins cher parmi les prix communiqués."


def line_substitution(item: dict, by_code: dict[str, list[dict]]) -> dict:
    """Ce qu'on peut dire d'une ligne d'ordonnance : équivalents, prix connus, économie possible."""
    prescribed, others = subst.equivalents(subst.item_label(item))
    non_substitutable = bool(item.get("non_substitutable"))
    med = BY_CODE.get(prescribed.code) if prescribed else None
    offers = [] if (non_substitutable or not prescribed) else by_code.get(prescribed.code, [])
    available = [o for o in offers if o["available"]]
    mine = normalize(prescribed.label) if prescribed else ""
    same = [o for o in available if normalize(o["presentation"]) == mine]
    others_offers = [o for o in available if normalize(o["presentation"]) != mine]
    prescribed_price = same[0]["price"] if same else None
    cheapest, saving = None, None
    if others_offers:
        candidate = others_offers[0]
        if prescribed_price is not None and candidate["price"] < prescribed_price:
            cheapest, saving = candidate, prescribed_price - candidate["price"]
        elif prescribed_price is None:
            # Le produit prescrit n'a pas de prix connu : on montre l'équivalent sans annoncer d'économie.
            cheapest = candidate
    return {
        "name": str(item.get("name") or ""),
        "dosage": str(item.get("dosage") or "") or None,
        "non_substitutable": non_substitutable,
        "known": bool(prescribed),
        "prescribed": (
            {"label": prescribed.label, "kind": prescribed.kind, "is_generic": prescribed.is_generic} if prescribed else None
        ),
        "medicine": {"code": med.code, "dci": med.dci, "group": med.group, "essential": med.essential} if med else None,
        "equivalents": [{"label": p.label, "kind": p.kind, "is_generic": p.is_generic} for p in others],
        "prescribed_price": prescribed_price,
        "cheapest": cheapest,
        "saving": saving,
        "offers": (same + others_offers)[:MAX_OFFERS_PER_LINE],
        "advice": _advice(prescribed, cheapest, saving, non_substitutable=non_substitutable, has_offer=bool(available)),
    }


def substitutions(items: list[dict], *, city: str | None = None, pharmacy_ids=None) -> dict:
    """Une entrée par ligne d'ordonnance, et l'économie totale possible."""
    items = [i for i in (items or [])[:MAX_LINES] if isinstance(i, dict)]
    codes = set()
    for item in items:
        if item.get("non_substitutable"):
            continue
        found = subst.find_presentation(subst.item_label(item))
        if found:
            codes.add(found.code)
    by_code = collect_offers(codes, city=city, pharmacy_ids=pharmacy_ids)
    lines = [line_substitution(item, by_code) for item in items]
    return {
        "city": city or None,
        "lines": lines,
        "total_saving": sum(line["saving"] or 0 for line in lines),
        "prices_known": any(line["offers"] for line in lines),
    }
