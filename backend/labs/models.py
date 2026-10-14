import secrets

from django.conf import settings
from django.db import models

from sunusante.models import BaseModel


class Laboratory(BaseModel):
    """Plateau technique : laboratoire d'analyses, centre d'imagerie, ou les deux."""

    KINDS = [("analyses", "Analyses médicales"), ("imagerie", "Imagerie médicale"), ("both", "Analyses et imagerie")]

    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=10, choices=KINDS, default="analyses")
    # Examens d'imagerie réalisés (codes de labs/imaging.py) ; vide pour un laboratoire d'analyses seul.
    modalities = models.JSONField(default=list, blank=True)
    city = models.CharField(max_length=80)
    district = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=200)
    phone = models.CharField(max_length=30, blank=True)
    opening_hours = models.CharField(max_length=160, blank=True, help_text="Ex. lun.–sam. 7 h 30 – 18 h, prélèvements jusqu'à 11 h")
    # Reçoit les demandes d'analyses en ligne seulement après contrôle de ses justificatifs par Fajma.
    is_verified = models.BooleanField(default=False)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["city", "name"]
        verbose_name_plural = "laboratories"


class LaboratoryMember(BaseModel):
    """Compte du personnel d'un laboratoire, rattaché par l'administration après vérification."""

    laboratory = models.ForeignKey(Laboratory, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lab_memberships")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["laboratory", "user"], name="unique_lab_member")]


def new_lab_reference() -> str:
    return f"LAB-{secrets.token_hex(4).upper()}"


class LabOrder(BaseModel):
    """
    Prescription d'analyses. Cycle : prescrite → envoyée (au laboratoire choisi par le patient) → prélèvement
    reçu → résultats disponibles. Les résultats sont des documents du dossier du patient, partagés
    automatiquement avec le médecin prescripteur.
    """

    STATUSES = [
        ("prescribed", "Prescrite"),
        ("sent", "Envoyée au laboratoire"),
        ("received", "Prélèvement effectué"),
        ("completed", "Résultats disponibles"),
        ("cancelled", "Annulée"),
    ]

    KINDS = [("analyses", "Analyses"), ("imagerie", "Imagerie")]

    reference = models.CharField(max_length=16, unique=True, default=new_lab_reference)
    kind = models.CharField(max_length=10, choices=KINDS, default="analyses", db_index=True)
    # Imagerie seulement : type d'examen (labs/imaging.py) et injection d'un produit de contraste.
    modality = models.CharField(max_length=14, blank=True)
    contrast = models.BooleanField(default=False)
    appointment = models.ForeignKey("appointments.Appointment", null=True, blank=True, on_delete=models.SET_NULL, related_name="lab_orders")
    doctor = models.ForeignKey("directory.Doctor", on_delete=models.PROTECT, related_name="lab_orders")
    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="lab_orders")
    relative = models.ForeignKey("accounts.Relative", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tests = models.TextField(max_length=2000)
    # Analyses demandées par leur code (labs/analytes.py), quand le médecin a coché des bilans : le
    # laboratoire retrouve alors exactement les lignes à remplir. `tests` reste le texte de la demande.
    requested = models.JSONField(default=list, blank=True)
    instructions = models.CharField(max_length=300, blank=True, help_text="Ex. à jeun depuis 12 h")
    urgent = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=STATUSES, default="prescribed", db_index=True)
    laboratory = models.ForeignKey(Laboratory, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    sent_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    result_note = models.TextField(blank=True, max_length=2000)
    results = models.ManyToManyField("medical.MedicalDocument", blank=True, related_name="lab_orders")

    class Meta:
        ordering = ["-created_at"]


class LabResult(BaseModel):
    """
    Un paramètre d'un compte rendu d'analyses : sa valeur, son unité et l'intervalle de référence
    **du laboratoire qui l'a rendu**, figés à la validation. Le libellé l'est aussi : un résultat déjà
    remis au patient ne change plus, même si le catalogue (`labs/analytes.py`) évolue ensuite.

    Une analyse quantitative remplit `value` ; une analyse qualitative (sérologie, ECBU, groupe sanguin)
    remplit `text_value`, et c'est le laboratoire qui dit si le résultat est anormal.
    """

    order = models.ForeignKey(LabOrder, on_delete=models.CASCADE, related_name="values")
    code = models.CharField(max_length=60, db_index=True, help_text="Code de l'analyse (labs/analytes.py)")
    label = models.CharField(max_length=160)
    unit = models.CharField(max_length=24, blank=True)
    value = models.FloatField(null=True, blank=True)
    text_value = models.CharField(max_length=80, blank=True)
    ref_low = models.FloatField(null=True, blank=True)
    ref_high = models.FloatField(null=True, blank=True)
    # normal | bas | haut | critique_bas | critique_haut (labs/analytes.py)
    flag = models.CharField(max_length=14, default="normal")
    comment = models.CharField(max_length=300, blank=True)
    position = models.PositiveSmallIntegerField(default=0, help_text="Ordre d'affichage dans le compte rendu")
    entered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["position", "label"]
        constraints = [models.UniqueConstraint(fields=["order", "code"], name="unique_result_per_order")]
        indexes = [models.Index(fields=["code", "created_at"])]
