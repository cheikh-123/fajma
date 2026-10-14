from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models

from payments.models import ReceiptNumbered
from sunusante.models import BaseModel


class Insurer(BaseModel):
    """Organisme qui rembourse les soins : IPM d'entreprise, mutuelle (CMU), assureur privé."""

    KINDS = [("ipm", "IPM"), ("mutuelle", "Mutuelle de santé / CMU"), ("assurance", "Assurance privée"), ("public", "Programme public")]

    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=120)
    kind = models.CharField(max_length=10, choices=KINDS)
    default_coverage_percent = models.PositiveSmallIntegerField(default=80, validators=[MaxValueValidator(100)])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "name"]

    def __str__(self):
        return self.name


class PatientCoverage(BaseModel):
    """Prise en charge déclarée par le patient, pour lui ou pour un proche (numéro d'adhérent, taux)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="coverages")
    relative = models.ForeignKey("accounts.Relative", null=True, blank=True, on_delete=models.CASCADE, related_name="coverages")
    insurer = models.ForeignKey(Insurer, on_delete=models.PROTECT, related_name="coverages")
    member_number = models.CharField(max_length=40)
    coverage_percent = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    valid_until = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]


class DoctorInsurer(BaseModel):
    """
    Organisme accepté par le médecin. Avec tiers payant, le patient ne règle que sa part ;
    le reste est facturé par le cabinet à l'organisme.
    """

    doctor = models.ForeignKey("directory.Doctor", on_delete=models.CASCADE, related_name="accepted_insurers")
    insurer = models.ForeignKey(Insurer, on_delete=models.CASCADE, related_name="doctors")
    tiers_payant = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["doctor", "insurer"], name="doctor_insurer_unique")]


class ActLetter(BaseModel):
    """
    Valeur en F CFA d'une lettre-clé de la nomenclature (insurance/acts.py). Fixée par convention avec les
    organismes et modifiable par l'administration : le code n'a pas à changer quand les tarifs évoluent.
    """

    code = models.CharField(max_length=8, unique=True)
    value = models.PositiveIntegerField()
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["code"]


class PerformedAct(BaseModel):
    """
    Acte réalisé pendant une consultation, codé selon la nomenclature. Le libellé, la lettre, le coefficient
    et la valeur de la lettre sont **figés à l'enregistrement** : un changement de tarif ultérieur ne modifie
    pas une facture déjà remise à un organisme.
    """

    appointment = models.ForeignKey("appointments.Appointment", on_delete=models.CASCADE, related_name="acts")
    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="performed_acts")
    doctor = models.ForeignKey("directory.Doctor", on_delete=models.PROTECT, related_name="performed_acts")
    code = models.CharField(max_length=16)
    label = models.CharField(max_length=160)
    letter = models.CharField(max_length=8)
    coefficient = models.DecimalField(max_digits=6, decimal_places=2)
    unit_value = models.PositiveIntegerField(help_text="Valeur de la lettre-clé au moment de l'acte (F CFA)")
    amount = models.PositiveIntegerField(help_text="Base de remboursement : coefficient × valeur de la lettre")
    quantity = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["created_at"]


class Mutuelle(BaseModel):
    """
    Mutuelle de santé communautaire (CMU) : la structure à laquelle un ménage adhère, rattachée à une
    commune. Les mutuelles sont créées par l'administration Fajma après vérification, comme les
    pharmacies et les laboratoires — Fajma ne se substitue pas à l'Agence de la CMU : elle recueille la
    demande, encaisse la cotisation et la transmet, puis enregistre le numéro d'adhérent que la mutuelle
    délivre.

    `annual_contribution` est la part payée par le ménage et par personne (le reste étant subventionné) ;
    `waiting_period_days` est la période d'observation avant que les soins soient pris en charge. Les deux
    sont réglables par l'administration, parce qu'ils changent par décision nationale, pas par code.
    """

    insurer = models.ForeignKey(Insurer, on_delete=models.PROTECT, related_name="mutuelles")
    name = models.CharField(max_length=160)
    region = models.CharField(max_length=80)
    department = models.CharField(max_length=80, blank=True)
    commune = models.CharField(max_length=120)
    address = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    annual_contribution = models.PositiveIntegerField(default=3500, help_text="Part du ménage, par personne et par an (F CFA)")
    waiting_period_days = models.PositiveSmallIntegerField(default=90, help_text="Période d'observation avant prise en charge")
    coverage_percent = models.PositiveSmallIntegerField(default=80, validators=[MaxValueValidator(100)])
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["region", "commune", "name"]
        constraints = [models.UniqueConstraint(fields=["name", "commune"], name="unique_mutuelle_per_commune")]

    def __str__(self):
        return f"{self.name} ({self.commune})"


class MutuelleEnrollment(ReceiptNumbered, BaseModel):
    """
    Adhésion (ou renouvellement) d'un ménage à une mutuelle CMU, payée par mobile money.

    Cycle : demande créée → paiement en ligne → « payée, à transmettre » → l'administration enregistre le
    numéro d'adhérent délivré par la mutuelle → l'adhésion devient active et une `PatientCoverage` est
    créée pour chaque personne couverte, si bien que le tiers payant fonctionne tout de suite dans Fajma.

    Les cas de gratuité (bénéficiaires du programme national de bourses de sécurité familiale, enfants de
    moins de cinq ans, Plan Sésame) ne passent pas par ici : la couverture est déclarée directement.
    """

    KINDS = [("adhesion", "Adhésion"), ("renouvellement", "Renouvellement")]
    STATUSES = [
        ("pending", "Paiement en attente"),
        ("paid", "Payée, à transmettre à la mutuelle"),
        ("active", "Adhésion active"),
        ("refused", "Refusée"),
        ("failed", "Paiement échoué"),
    ]

    mutuelle = models.ForeignKey(Mutuelle, on_delete=models.PROTECT, related_name="enrollments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="mutuelle_enrollments")
    kind = models.CharField(max_length=15, choices=KINDS, default="adhesion")
    # Personnes couvertes : [{name, birth_date, relative_id}] — le titulaire est toujours le premier.
    members = models.JSONField(default=list, blank=True)
    people_count = models.PositiveSmallIntegerField(default=1)
    unit_amount = models.PositiveIntegerField(help_text="Cotisation par personne au moment de la demande")
    amount = models.PositiveIntegerField()
    months = models.PositiveSmallIntegerField(default=12)
    status = models.CharField(max_length=10, choices=STATUSES, default="pending", db_index=True)
    reference = models.CharField(max_length=40, unique=True)
    provider_token = models.CharField(max_length=128, null=True, blank=True, unique=True)
    checkout_url = models.URLField(max_length=500, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    # Renseignés par l'administration à partir de ce que la mutuelle délivre.
    member_number = models.CharField(max_length=40, blank=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    validated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    validated_at = models.DateTimeField(null=True, blank=True)
    refusal_reason = models.CharField(max_length=200, blank=True)
    renewal_reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "status"]), models.Index(fields=["status", "valid_until"])]
