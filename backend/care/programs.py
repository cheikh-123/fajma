"""
Protocoles de suivi des maladies chroniques : ce qu'un patient suivi pour l'hypertension, le diabète,
la drépanocytose… doit faire entre deux consultations, et ce que le médecin doit revoir.

Chaque protocole dit :
- quelles mesures le patient relève à domicile et à quelle fréquence (`measurements`) ;
- quels examens de biologie sont à refaire, et tous les combien (`labs`) ;
- à quel rythme revoir le médecin (`visit_days`) ;
- les objectifs chiffrés habituels (`targets`), que le médecin peut adapter patient par patient ;
- les conseils d'éducation thérapeutique affichés au patient (`advice`).

Rythmes et cibles indicatifs, repris des recommandations des programmes nationaux de lutte contre les
maladies non transmissibles et de l'OMS. **À faire valider par un médecin référent avant la mise en
service** : c'est le seul fichier à modifier, comme `medical/medicines.py` pour les médicaments.
"""

from __future__ import annotations

from typing import NamedTuple

# Les mesures que le patient peut relever lui-même (care/models.py : Measurement.KINDS).
BLOOD_PRESSURE, GLUCOSE, WEIGHT = "blood_pressure", "glucose", "weight"


class MeasurementRule(NamedTuple):
    kind: str
    every_days: int
    label: str


class LabRule(NamedTuple):
    code: str  # code d'analyse (labs/analytes.py)
    every_days: int


class Protocol(NamedTuple):
    condition: str  # code de medical/conditions.py
    label: str
    measurements: tuple[MeasurementRule, ...]
    labs: tuple[LabRule, ...]
    visit_days: int
    targets: dict[str, float]
    advice: tuple[str, ...]


YEAR, HALF_YEAR, QUARTER = 365, 183, 91

PROTOCOLS: list[Protocol] = [
    Protocol(
        condition="hypertension",
        label="Hypertension artérielle",
        measurements=(MeasurementRule(BLOOD_PRESSURE, 7, "Tension une fois par semaine, au calme, assis"),),
        labs=(LabRule("creatinine", YEAR), LabRule("potassium", YEAR), LabRule("glycemie", YEAR), LabRule("cholesterol_total", YEAR)),
        visit_days=QUARTER,
        targets={"systolic_max": 140, "diastolic_max": 90},
        advice=(
            "Prenez le traitement tous les jours, même quand vous vous sentez bien : l'hypertension ne fait pas mal.",
            "Réduisez le sel : pas de cube ni de sel ajouté à table.",
            "Marchez 30 minutes par jour si vous pouvez.",
        ),
    ),
    Protocol(
        condition="diabete",
        label="Diabète",
        measurements=(
            MeasurementRule(GLUCOSE, 3, "Glycémie trois fois par semaine, dont une à jeun"),
            MeasurementRule(WEIGHT, 30, "Poids une fois par mois"),
        ),
        labs=(
            LabRule("hba1c", QUARTER),
            LabRule("creatinine", YEAR),
            LabRule("dfg", YEAR),
            LabRule("proteinurie_24h", YEAR),
            LabRule("cholesterol_total", YEAR),
        ),
        visit_days=QUARTER,
        targets={"glucose_fasting_max": 1.30, "hba1c_max": 7.0},
        advice=(
            "Regardez vos pieds chaque soir : une plaie qui ne fait pas mal peut s'aggraver vite.",
            "Ne sautez pas de repas quand vous prenez un traitement : risque d'hypoglycémie.",
            "Examen des yeux une fois par an, même sans gêne pour voir.",
        ),
    ),
    Protocol(
        condition="drepanocytose",
        label="Drépanocytose",
        measurements=(MeasurementRule(WEIGHT, 30, "Poids une fois par mois (surtout chez l'enfant)"),),
        labs=(LabRule("hemoglobine", HALF_YEAR), LabRule("reticulocytes", YEAR), LabRule("creatinine", YEAR)),
        visit_days=QUARTER,
        targets={"hemoglobin_min": 7.0},
        advice=(
            "Buvez beaucoup d'eau, surtout quand il fait chaud : la déshydratation déclenche les crises.",
            "Évitez le froid brutal et les efforts épuisants.",
            "Toute fièvre doit être vue le jour même : le risque d'infection grave est réel.",
        ),
    ),
    Protocol(
        condition="asthme",
        label="Asthme",
        measurements=(),
        labs=(),
        visit_days=HALF_YEAR,
        targets={},
        advice=(
            "Gardez toujours le bronchodilatateur de secours sur vous.",
            "Le traitement de fond se prend tous les jours, même sans crise : c'est lui qui évite les crises.",
            "Si vous utilisez le secours plus de deux fois par semaine, reconsultez : le traitement doit être revu.",
        ),
    ),
    Protocol(
        condition="insuffisance_renale",
        label="Maladie rénale chronique",
        measurements=(MeasurementRule(BLOOD_PRESSURE, 7, "Tension une fois par semaine"), MeasurementRule(WEIGHT, 7, "Poids une fois par semaine")),
        labs=(LabRule("creatinine", QUARTER), LabRule("dfg", QUARTER), LabRule("potassium", QUARTER), LabRule("hemoglobine", HALF_YEAR)),
        visit_days=QUARTER,
        targets={"systolic_max": 130, "diastolic_max": 80},
        advice=(
            "Évitez les anti-inflammatoires (ibuprofène, diclofénac…) : ils abîment les reins.",
            "Ne prenez aucun médicament ni plante sans en parler à votre médecin ou pharmacien.",
            "Pesez-vous chaque semaine : une prise de poids rapide signale une rétention d'eau.",
        ),
    ),
    Protocol(
        condition="vih",
        label="Infection à VIH",
        measurements=(MeasurementRule(WEIGHT, 30, "Poids une fois par mois"),),
        labs=(LabRule("hemoglobine", HALF_YEAR), LabRule("creatinine", HALF_YEAR), LabRule("alat", HALF_YEAR)),
        visit_days=QUARTER,
        targets={},
        advice=(
            "Le traitement se prend tous les jours à la même heure, sans interruption.",
            "Vos résultats sont confidentiels : seuls vous et les soignants que vous autorisez les voient.",
        ),
    ),
    Protocol(
        condition="tuberculose",
        label="Tuberculose (traitement en cours)",
        measurements=(MeasurementRule(WEIGHT, 14, "Poids tous les quinze jours : il doit remonter"),),
        labs=(LabRule("bacilloscopie", 60), LabRule("alat", 60)),
        visit_days=30,
        targets={},
        advice=(
            "Le traitement dure au moins six mois : l'arrêter plus tôt fait revenir la maladie, plus résistante.",
            "Signalez tout jaunissement des yeux, vomissement ou éruption : le traitement doit être adapté.",
        ),
    ),
    Protocol(
        condition="anemie",
        label="Anémie chronique",
        measurements=(MeasurementRule(WEIGHT, 30, "Poids une fois par mois"),),
        labs=(LabRule("hemoglobine", QUARTER), LabRule("ferritine", HALF_YEAR)),
        visit_days=QUARTER,
        targets={"hemoglobin_min": 12.0},
        advice=("Prenez le fer à distance du thé et du café, qui empêchent son absorption.",),
    ),
    Protocol(
        condition="sante_mentale",
        label="Suivi en santé mentale",
        measurements=(),
        labs=(),
        visit_days=60,
        targets={},
        advice=(
            "N'arrêtez pas le traitement d'un coup : parlez-en d'abord à votre médecin.",
            "En cas d'idées noires, appelez votre médecin ou présentez-vous aux urgences le jour même.",
        ),
    ),
]

BY_CONDITION: dict[str, Protocol] = {p.condition: p for p in PROTOCOLS}

TARGET_LABELS = {
    "systolic_max": "Tension systolique au plus (mmHg)",
    "diastolic_max": "Tension diastolique au plus (mmHg)",
    "glucose_fasting_max": "Glycémie à jeun au plus (g/L)",
    "hba1c_max": "HbA1c au plus (%)",
    "hemoglobin_min": "Hémoglobine au moins (g/dL)",
}


def protocol_dict(p: Protocol) -> dict:
    from labs import analytes

    return {
        "condition": p.condition,
        "label": p.label,
        "visit_days": p.visit_days,
        "measurements": [{"kind": m.kind, "every_days": m.every_days, "label": m.label} for m in p.measurements],
        "labs": [
            {"code": rule.code, "label": analytes.label_of(rule.code), "every_days": rule.every_days} for rule in p.labs
        ],
        "targets": dict(p.targets),
        "advice": list(p.advice),
    }


def catalog() -> dict:
    return {
        "protocols": [protocol_dict(p) for p in PROTOCOLS],
        "target_labels": TARGET_LABELS,
    }
