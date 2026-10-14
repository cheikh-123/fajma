import secrets

from django.conf import settings
from django.db import models

from sunusante.models import BaseModel

# Niveaux de la pyramide sanitaire sénégalaise, du plus proche du patient au plus spécialisé.
LEVELS = [
    ("poste", "Poste de santé"),
    ("centre", "Centre de santé"),
    ("hopital_regional", "Hôpital régional"),
    ("hopital_national", "Hôpital national ou EPS"),
    ("prive", "Cabinet, clinique ou centre privé"),
]
LEVEL_LABELS = dict(LEVELS)

URGENCIES = [
    ("programmee", "Programmée"),
    ("rapide", "Sous 48 heures"),
    ("urgente", "Urgente — le patient part maintenant"),
]
URGENCY_LABELS = dict(URGENCIES)


def new_referral_reference() -> str:
    return f"REF-{secrets.token_hex(4).upper()}"


class Referral(BaseModel):
    """
    Lettre de référence : un soignant adresse son patient à un niveau supérieur ou à un spécialiste, en
    disant ce qu'il a trouvé, ce qu'il a déjà fait et ce qu'il attend. Le médecin qui reçoit répond par
    une **contre-référence** : son diagnostic, son traitement et ce que le référent doit poursuivre.

    C'est le document de liaison de la pyramide sanitaire (poste de santé → centre de santé → hôpital).
    Sans lui, le patient monte avec un bout de papier et redescend sans rien : le premier soignant ne
    sait pas ce qui a été fait, et le suivi se perd.

    Le destinataire peut être un médecin inscrit sur Fajma (il reçoit alors la lettre dans son espace et
    accède aux documents joints) ou une structure nommée librement : la lettre est alors un document que
    le patient emporte, et le référent note la réponse reçue sur papier.

    Les mentions du médecin (`issuer`) sont figées à l'envoi, comme sur une ordonnance ; celles du
    répondant (`answer_issuer`) le sont à la contre-référence.
    """

    STATUSES = [
        ("sent", "Envoyée"),
        ("received", "Reçue par le destinataire"),
        ("answered", "Contre-référence reçue"),
        ("cancelled", "Annulée"),
    ]

    reference = models.CharField(max_length=20, unique=True, default=new_referral_reference)
    appointment = models.ForeignKey(
        "appointments.Appointment", null=True, blank=True, on_delete=models.SET_NULL, related_name="referrals"
    )
    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="referrals")
    relative = models.ForeignKey("accounts.Relative", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    from_doctor = models.ForeignKey("directory.Doctor", on_delete=models.PROTECT, related_name="referrals_sent")

    # Destinataire : un confrère inscrit, ou une structure nommée (hors Fajma).
    to_doctor = models.ForeignKey(
        "directory.Doctor", null=True, blank=True, on_delete=models.SET_NULL, related_name="referrals_received"
    )
    to_specialty = models.ForeignKey("directory.Specialty", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_structure = models.CharField(max_length=160, blank=True, help_text="Nom de la structure si le destinataire n'est pas sur Fajma")
    to_level = models.CharField(max_length=20, choices=LEVELS, default="centre")
    to_city = models.CharField(max_length=80, blank=True)

    urgency = models.CharField(max_length=12, choices=URGENCIES, default="programmee")
    reason = models.CharField(max_length=300, help_text="Motif de la référence")
    summary = models.TextField(max_length=3000, help_text="Histoire de la maladie et examen clinique")
    done = models.TextField(max_length=2000, blank=True, help_text="Examens et traitements déjà réalisés")
    question = models.CharField(max_length=300, blank=True, help_text="Ce qui est attendu du confrère")
    documents = models.ManyToManyField("medical.MedicalDocument", blank=True, related_name="referrals")
    issuer = models.JSONField(default=dict, blank=True)

    status = models.CharField(max_length=10, choices=STATUSES, default="sent", db_index=True)
    received_at = models.DateTimeField(null=True, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    # ── Contre-référence ──
    answered_by = models.ForeignKey("directory.Doctor", null=True, blank=True, on_delete=models.SET_NULL, related_name="counter_referrals")
    answer_diagnosis = models.CharField(max_length=300, blank=True)
    answer_body = models.TextField(max_length=3000, blank=True, help_text="Ce qui a été trouvé et fait")
    answer_treatment = models.TextField(max_length=2000, blank=True)
    answer_followup = models.CharField(max_length=300, blank=True, help_text="Ce que le médecin référent doit poursuivre")
    answer_issuer = models.JSONField(default=dict, blank=True)
    # Contre-référence revenue sur papier : le référent la note lui-même, sans compte du répondant.
    answer_on_paper = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["to_doctor", "status"]),
            models.Index(fields=["from_doctor", "status"]),
        ]

    @property
    def subject_name(self) -> str:
        return self.relative.full_name if self.relative else self.patient.full_name

    @property
    def destination(self) -> str:
        if self.to_doctor_id:
            return self.to_doctor.full_name
        return self.to_structure or LEVEL_LABELS.get(self.to_level, self.to_level)
