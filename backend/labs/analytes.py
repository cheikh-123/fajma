"""
Catalogue des analyses médicales : libellé, unité et intervalle de référence de chaque paramètre.

Les intervalles sont ceux habituellement retenus chez l'adulte (sources : référentiels de biologie
médicale, et distinction homme/femme là où elle existe). Ils ne servent qu'à **proposer** des bornes au
biologiste pendant la saisie : celles qu'il valide sont enregistrées avec le résultat
(`LabResult.ref_low` / `ref_high`), car chaque laboratoire a ses propres normes selon son automate.
Un résultat déjà rendu n'est donc jamais relu à l'aune d'un intervalle modifié plus tard.

Les seuils dits critiques (`critical_low`, `critical_high`) déclenchent une alerte au médecin
prescripteur dès le dépôt du résultat : ce sont des valeurs qui demandent une décision le jour même.

Fichier à faire valider par un biologiste avant la mise en service, comme `medical/medicines.py` pour
les médicaments. C'est le seul endroit à modifier pour ajouter une analyse.
"""

from __future__ import annotations

from typing import NamedTuple

NUMBER, QUALITATIVE = "number", "qualitative"

# Groupes affichés, dans l'ordre d'un compte rendu de laboratoire.
GROUPS = [
    ("hematologie", "Hématologie"),
    ("biochimie", "Biochimie"),
    ("lipides", "Bilan lipidique"),
    ("hormonologie", "Hormonologie"),
    ("inflammation", "Inflammation et immunologie"),
    ("hemostase", "Hémostase"),
    ("microbiologie", "Microbiologie et parasitologie"),
    ("serologie", "Sérologies"),
    ("urines", "Analyses d'urines"),
]
GROUP_LABELS = dict(GROUPS)


class Analyte(NamedTuple):
    code: str
    label: str
    group: str
    unit: str = ""
    # Intervalle de référence adulte. Les variantes _f ne sont renseignées que si elles diffèrent.
    low: float | None = None
    high: float | None = None
    low_f: float | None = None
    high_f: float | None = None
    kind: str = NUMBER
    options: tuple[str, ...] = ()  # analyses qualitatives
    critical_low: float | None = None
    critical_high: float | None = None
    decimals: int = 2
    note: str = ""

    def range_for(self, sex: str = "") -> tuple[float | None, float | None]:
        """Intervalle proposé, selon le sexe de la personne quand il change les bornes."""
        if sex == "F" and (self.low_f is not None or self.high_f is not None):
            return self.low_f, self.high_f
        return self.low, self.high


POSITIVITY = ("Négatif", "Positif", "Douteux")

ANALYTES: list[Analyte] = [
    # ── Hématologie ──
    Analyte("hemoglobine", "Hémoglobine", "hematologie", "g/dL", 13, 17, 12, 15, critical_low=7, critical_high=20, decimals=1),
    Analyte("hematocrite", "Hématocrite", "hematologie", "%", 40, 52, 36, 46, decimals=1),
    Analyte("globules_rouges", "Globules rouges", "hematologie", "millions/mm³", 4.5, 5.9, 4.0, 5.2),
    Analyte("vgm", "Volume globulaire moyen (VGM)", "hematologie", "fL", 80, 100, decimals=1),
    Analyte("tcmh", "Teneur corpusculaire moyenne en hémoglobine (TCMH)", "hematologie", "pg", 27, 32, decimals=1),
    Analyte("ccmh", "Concentration corpusculaire moyenne en hémoglobine (CCMH)", "hematologie", "%", 32, 36, decimals=1),
    Analyte("leucocytes", "Leucocytes", "hematologie", "/mm³", 4000, 10000, critical_low=1500, critical_high=30000, decimals=0),
    Analyte("neutrophiles", "Polynucléaires neutrophiles", "hematologie", "/mm³", 1800, 7000, critical_low=500, decimals=0),
    Analyte("lymphocytes", "Lymphocytes", "hematologie", "/mm³", 1000, 4000, decimals=0),
    Analyte("eosinophiles", "Polynucléaires éosinophiles", "hematologie", "/mm³", 50, 500, decimals=0),
    Analyte("monocytes", "Monocytes", "hematologie", "/mm³", 200, 1000, decimals=0),
    Analyte("plaquettes", "Plaquettes", "hematologie", "/mm³", 150000, 400000, critical_low=50000, critical_high=1000000, decimals=0),
    Analyte("reticulocytes", "Réticulocytes", "hematologie", "/mm³", 25000, 75000, decimals=0),
    Analyte("vs_1h", "Vitesse de sédimentation (1 h)", "hematologie", "mm", None, 10, None, 15, decimals=0),
    Analyte("groupe_sanguin", "Groupe sanguin et rhésus", "hematologie", kind=QUALITATIVE,
            options=("O+", "O−", "A+", "A−", "B+", "B−", "AB+", "AB−")),
    Analyte("electrophorese_hb", "Électrophorèse de l'hémoglobine", "hematologie", kind=QUALITATIVE,
            options=("AA (normale)", "AS (trait drépanocytaire)", "SS (drépanocytose)", "AC", "SC", "Autre"),
            note="Dépistage de la drépanocytose."),
    # ── Biochimie ──
    Analyte("glycemie", "Glycémie à jeun", "biochimie", "g/L", 0.70, 1.10, critical_low=0.50, critical_high=4.00, decimals=2),
    Analyte("hba1c", "Hémoglobine glyquée (HbA1c)", "biochimie", "%", 4.0, 6.0, decimals=1,
            note="Objectif habituel sous traitement : inférieur à 7 %."),
    Analyte("creatinine", "Créatinine", "biochimie", "mg/L", 7, 13, 6, 11, critical_high=50, decimals=1),
    Analyte("dfg", "Débit de filtration glomérulaire estimé", "biochimie", "mL/min/1,73 m²", 90, None, critical_low=15, decimals=0),
    Analyte("uree", "Urée", "biochimie", "g/L", 0.15, 0.45, decimals=2),
    Analyte("acide_urique", "Acide urique", "biochimie", "mg/L", 35, 70, 25, 60, decimals=0),
    Analyte("sodium", "Sodium (Na+)", "biochimie", "mmol/L", 135, 145, critical_low=120, critical_high=160, decimals=0),
    Analyte("potassium", "Potassium (K+)", "biochimie", "mmol/L", 3.5, 5.0, critical_low=2.5, critical_high=6.5, decimals=1),
    Analyte("chlore", "Chlore (Cl−)", "biochimie", "mmol/L", 98, 107, decimals=0),
    Analyte("calcium", "Calcium", "biochimie", "mg/L", 88, 105, critical_low=70, critical_high=130, decimals=0),
    Analyte("asat", "ASAT (TGO)", "biochimie", "UI/L", 5, 40, critical_high=400, decimals=0),
    Analyte("alat", "ALAT (TGP)", "biochimie", "UI/L", 5, 40, critical_high=400, decimals=0),
    Analyte("ggt", "Gamma-GT", "biochimie", "UI/L", 10, 50, 7, 32, decimals=0),
    Analyte("pal", "Phosphatases alcalines", "biochimie", "UI/L", 40, 130, decimals=0),
    Analyte("bilirubine_totale", "Bilirubine totale", "biochimie", "mg/L", 3, 12, decimals=1),
    Analyte("proteines_totales", "Protéines totales", "biochimie", "g/L", 65, 80, decimals=0),
    Analyte("albumine", "Albumine", "biochimie", "g/L", 35, 50, decimals=0),
    Analyte("fer_serique", "Fer sérique", "biochimie", "µg/dL", 60, 160, decimals=0),
    Analyte("ferritine", "Ferritine", "biochimie", "ng/mL", 30, 300, 15, 150, decimals=0),
    # ── Bilan lipidique ──
    Analyte("cholesterol_total", "Cholestérol total", "lipides", "g/L", None, 2.00, decimals=2),
    Analyte("ldl", "Cholestérol LDL", "lipides", "g/L", None, 1.60, decimals=2,
            note="Cible plus basse en cas de diabète ou de risque cardiovasculaire élevé."),
    Analyte("hdl", "Cholestérol HDL", "lipides", "g/L", 0.40, None, 0.50, None, decimals=2),
    Analyte("triglycerides", "Triglycérides", "lipides", "g/L", None, 1.50, critical_high=10.00, decimals=2),
    # ── Hormonologie ──
    Analyte("tsh", "TSH", "hormonologie", "mUI/L", 0.4, 4.0, decimals=2),
    Analyte("t4l", "T4 libre", "hormonologie", "pmol/L", 9, 19, decimals=1),
    Analyte("bhcg", "β-HCG (grossesse)", "hormonologie", "UI/L", None, 5, decimals=0),
    Analyte("psa", "PSA total", "hormonologie", "ng/mL", None, 4.0, decimals=2),
    Analyte("vitamine_d", "Vitamine D (25-OH)", "hormonologie", "ng/mL", 30, 60, decimals=0),
    # ── Inflammation et immunologie ──
    Analyte("crp", "Protéine C réactive (CRP)", "inflammation", "mg/L", None, 6, decimals=1),
    Analyte("procalcitonine", "Procalcitonine", "inflammation", "ng/mL", None, 0.5, decimals=2),
    Analyte("aslo", "ASLO (antistreptolysines O)", "inflammation", "UI/mL", None, 200, decimals=0),
    Analyte("facteur_rhumatoide", "Facteur rhumatoïde", "inflammation", kind=QUALITATIVE, options=POSITIVITY),
    # ── Hémostase ──
    Analyte("tp", "Taux de prothrombine (TP)", "hemostase", "%", 70, 100, critical_low=30, decimals=0),
    Analyte("inr", "INR", "hemostase", "", 0.8, 1.2, critical_high=5.0, decimals=2,
            note="Sous antivitamine K, la cible est fixée par le médecin (souvent 2 à 3)."),
    Analyte("tca", "Temps de céphaline activée (TCA)", "hemostase", "s", 25, 35, decimals=1),
    Analyte("fibrinogene", "Fibrinogène", "hemostase", "g/L", 2.0, 4.0, decimals=1),
    Analyte("d_dimeres", "D-dimères", "hemostase", "ng/mL", None, 500, decimals=0),
    # ── Microbiologie et parasitologie ──
    Analyte("goutte_epaisse", "Goutte épaisse (paludisme)", "microbiologie", kind=QUALITATIVE,
            options=("Négatif", "Positif"), note="Préciser l'espèce et la densité parasitaire en commentaire."),
    Analyte("tdr_paludisme", "Test de diagnostic rapide du paludisme", "microbiologie", kind=QUALITATIVE, options=("Négatif", "Positif")),
    Analyte("densite_parasitaire", "Densité parasitaire", "microbiologie", "parasites/µL", None, None, critical_high=100000, decimals=0),
    Analyte("bacilloscopie", "Recherche de BAAR (tuberculose)", "microbiologie", kind=QUALITATIVE,
            options=("Négatif", "Positif 1+", "Positif 2+", "Positif 3+")),
    Analyte("genexpert", "GeneXpert MTB/RIF", "microbiologie", kind=QUALITATIVE,
            options=("MTB non détecté", "MTB détecté, rifampicine sensible", "MTB détecté, résistance à la rifampicine")),
    Analyte("selles_parasites", "Examen parasitologique des selles", "microbiologie", kind=QUALITATIVE,
            options=("Négatif", "Positif"), note="Préciser le parasite trouvé en commentaire."),
    Analyte("hemoculture", "Hémoculture", "microbiologie", kind=QUALITATIVE,
            options=("Stérile", "Positive"), note="Germe et antibiogramme en commentaire ou en pièce jointe."),
    # ── Sérologies ──
    Analyte("vih", "Sérologie VIH", "serologie", kind=QUALITATIVE, options=POSITIVITY,
            note="Résultat remis en main propre, avec counseling (programme national)."),
    Analyte("agHBs", "Antigène HBs (hépatite B)", "serologie", kind=QUALITATIVE, options=POSITIVITY),
    Analyte("ac_vhc", "Anticorps anti-VHC (hépatite C)", "serologie", kind=QUALITATIVE, options=POSITIVITY),
    Analyte("tpha", "TPHA (syphilis)", "serologie", kind=QUALITATIVE, options=POSITIVITY),
    Analyte("vdrl", "VDRL / RPR (syphilis)", "serologie", kind=QUALITATIVE, options=POSITIVITY),
    Analyte("widal", "Sérodiagnostic de Widal et Félix", "serologie", kind=QUALITATIVE, options=POSITIVITY,
            note="Préciser les titres (TO, TH) en commentaire."),
    Analyte("toxoplasmose", "Sérologie toxoplasmose", "serologie", kind=QUALITATIVE,
            options=("Immunisée (IgG+ IgM−)", "Non immunisée", "Infection récente possible (IgM+)")),
    Analyte("rubeole", "Sérologie rubéole", "serologie", kind=QUALITATIVE, options=("Immunisée", "Non immunisée", "Douteux")),
    # ── Urines ──
    Analyte("ecbu", "ECBU (examen cytobactériologique des urines)", "urines", kind=QUALITATIVE,
            options=("Stérile", "Infection urinaire", "Flore polymorphe (à recontrôler)"),
            note="Germe, numération et antibiogramme en commentaire ou en pièce jointe."),
    Analyte("proteinurie_24h", "Protéinurie des 24 heures", "urines", "g/24 h", None, 0.15, critical_high=3.00, decimals=2),
    Analyte("albuminurie", "Albuminurie (bandelette)", "urines", kind=QUALITATIVE,
            options=("Négative", "Traces", "1+", "2+", "3+")),
    Analyte("glycosurie", "Glycosurie (bandelette)", "urines", kind=QUALITATIVE, options=("Négative", "Traces", "1+", "2+", "3+")),
    Analyte("leucocyturie", "Leucocytes urinaires", "urines", "/mL", None, 10000, decimals=0),
]

BY_CODE: dict[str, Analyte] = {a.code: a for a in ANALYTES}
CODES = set(BY_CODE)


class Panel(NamedTuple):
    code: str
    label: str
    analytes: tuple[str, ...]


# Bilans courants : le biologiste charge toutes les lignes d'un coup, le médecin les prescrit d'un clic.
PANELS: list[Panel] = [
    Panel("nfs", "Numération formule sanguine (NFS)",
          ("hemoglobine", "hematocrite", "globules_rouges", "vgm", "tcmh", "ccmh", "leucocytes",
           "neutrophiles", "lymphocytes", "eosinophiles", "monocytes", "plaquettes")),
    Panel("glycemie_hba1c", "Bilan du diabète", ("glycemie", "hba1c", "creatinine", "dfg", "proteinurie_24h")),
    Panel("bilan_renal", "Bilan rénal", ("creatinine", "dfg", "uree", "sodium", "potassium", "chlore", "calcium")),
    Panel("bilan_hepatique", "Bilan hépatique", ("asat", "alat", "ggt", "pal", "bilirubine_totale", "albumine", "proteines_totales")),
    Panel("bilan_lipidique", "Bilan lipidique", ("cholesterol_total", "ldl", "hdl", "triglycerides")),
    Panel("ionogramme", "Ionogramme sanguin", ("sodium", "potassium", "chlore", "calcium")),
    Panel("paludisme", "Recherche de paludisme", ("tdr_paludisme", "goutte_epaisse", "densite_parasitaire", "hemoglobine", "plaquettes")),
    Panel("bilan_inflammatoire", "Bilan inflammatoire", ("crp", "vs_1h", "leucocytes", "neutrophiles")),
    Panel("bilan_prenatal", "Bilan prénatal",
          ("groupe_sanguin", "hemoglobine", "glycemie", "vih", "agHBs", "tpha", "toxoplasmose", "rubeole", "albuminurie", "ecbu")),
    Panel("bilan_hemostase", "Bilan d'hémostase", ("tp", "inr", "tca", "fibrinogene")),
    Panel("bilan_thyroide", "Bilan thyroïdien", ("tsh", "t4l")),
    Panel("drepanocytose", "Dépistage de la drépanocytose", ("electrophorese_hb", "hemoglobine", "reticulocytes")),
]

BY_PANEL: dict[str, Panel] = {p.code: p for p in PANELS}


# ── Interprétation d'une valeur ──────────────────────────────────────

NORMAL, LOW, HIGH, CRITICAL_LOW, CRITICAL_HIGH = "normal", "bas", "haut", "critique_bas", "critique_haut"
CRITICAL = (CRITICAL_LOW, CRITICAL_HIGH)
ABNORMAL = (LOW, HIGH, CRITICAL_LOW, CRITICAL_HIGH)

FLAG_LABELS = {
    NORMAL: "Normal",
    LOW: "Bas",
    HIGH: "Élevé",
    CRITICAL_LOW: "Très bas",
    CRITICAL_HIGH: "Très élevé",
}


def flag_for(analyte: Analyte, value: float | None, low: float | None, high: float | None) -> str:
    """Repère d'une valeur numérique face aux bornes retenues par le laboratoire."""
    if value is None:
        return NORMAL
    if analyte.critical_low is not None and value <= analyte.critical_low:
        return CRITICAL_LOW
    if analyte.critical_high is not None and value >= analyte.critical_high:
        return CRITICAL_HIGH
    if low is not None and value < low:
        return LOW
    if high is not None and value > high:
        return HIGH
    return NORMAL


def analyte_dict(a: Analyte) -> dict:
    return {
        "code": a.code,
        "label": a.label,
        "group": a.group,
        "group_label": GROUP_LABELS.get(a.group, a.group),
        "unit": a.unit,
        "kind": a.kind,
        "options": list(a.options),
        "low": a.low,
        "high": a.high,
        "low_f": a.low_f,
        "high_f": a.high_f,
        "decimals": a.decimals,
        "note": a.note,
    }


def catalog() -> dict:
    return {
        "groups": [{"code": c, "label": label} for c, label in GROUPS],
        "analytes": [analyte_dict(a) for a in ANALYTES],
        "panels": [{"code": p.code, "label": p.label, "analytes": list(p.analytes)} for p in PANELS],
    }


def label_of(code: str) -> str:
    a = BY_CODE.get(code)
    return a.label if a else code
