"""
Substitution générique : reconnaître ce qui est écrit sur une ligne d'ordonnance, dire s'il s'agit d'une
marque ou de la dénomination commune (le générique), et lister les présentations équivalentes.

Deux produits sont équivalents ici quand ils ont la **même dénomination commune internationale** (même
code dans `medical/medicines.py`) : c'est la règle de la substitution en officine. Le choix reste celui du
pharmacien et du patient ; Fajma ne fait qu'informer, et se tait dès que le médecin a coché
« non substituable » sur la ligne.

Aucun accès à la base ici : les prix et les disponibilités viennent de `pharmacy/offers.py`.
"""

from __future__ import annotations

from typing import NamedTuple

from .medicines import BY_CODE, MEDICINES, Medicine, normalize

# Une présentation : le nom sous lequel le produit est vendu, et sa nature.
GENERIC, BRAND = "generique", "marque"


class Presentation(NamedTuple):
    code: str  # code du médicament (sa DCI)
    label: str  # « Amoxicilline » ou « Clamoxyl »
    kind: str  # generique | marque

    @property
    def is_generic(self) -> bool:
        return self.kind == GENERIC


def presentations(code: str) -> list[Presentation]:
    """Toutes les façons d'acheter ce médicament : la DCI (générique) puis les marques."""
    med = BY_CODE.get(code)
    if not med:
        return []
    return [Presentation(med.code, med.dci, GENERIC), *(Presentation(med.code, b, BRAND) for b in med.brands)]


def find_presentation(text: str) -> Presentation | None:
    """La présentation écrite sur une ligne d'ordonnance (« Clamoxyl 500 mg » → marque Clamoxyl)."""
    norm = f" {normalize(text)} "
    best: tuple[int, Presentation] | None = None
    for med in MEDICINES:
        for p in presentations(med.code):
            term = normalize(p.label)
            if term and f" {term} " in norm and (best is None or len(term) > best[0]):
                best = (len(term), p)
    return best[1] if best else None


def medicine_of(text: str) -> Medicine | None:
    found = find_presentation(text)
    return BY_CODE.get(found.code) if found else None


def equivalents(text: str) -> tuple[Presentation | None, list[Presentation]]:
    """(ce qui est prescrit, les autres présentations du même médicament)."""
    found = find_presentation(text)
    if not found:
        return None, []
    return found, [p for p in presentations(found.code) if p.label != found.label]


def item_label(item: dict) -> str:
    """Nom + dosage tels que le médecin les a écrits (sert à chercher le produit)."""
    return " ".join(filter(None, [str(item.get("name") or ""), str(item.get("dosage") or "")])).strip()
