from django.conf import settings
from django.db import models

from sunusante.models import BaseModel


class Measurement(BaseModel):
    """
    Mesure saisie par le patient (ou pour son proche) : tension, glycémie ou poids. Visible par les médecins
    qui le suivent (mêmes règles que le profil de santé).
    """

    KINDS = [("blood_pressure", "Tension artérielle"), ("glucose", "Glycémie"), ("weight", "Poids")]
    CONTEXTS = [("", "—"), ("fasting", "À jeun"), ("after_meal", "Après un repas"), ("random", "Autre moment")]

    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="measurements")
    relative = models.ForeignKey("accounts.Relative", null=True, blank=True, on_delete=models.CASCADE, related_name="measurements")
    kind = models.CharField(max_length=15, choices=KINDS)
    systolic = models.PositiveSmallIntegerField(null=True, blank=True)  # mmHg
    diastolic = models.PositiveSmallIntegerField(null=True, blank=True)  # mmHg
    pulse = models.PositiveSmallIntegerField(null=True, blank=True)  # battements par minute
    value = models.FloatField(null=True, blank=True)  # glycémie en g/L, poids en kg
    context = models.CharField(max_length=12, choices=CONTEXTS, blank=True)
    measured_at = models.DateTimeField()
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-measured_at"]
        indexes = [models.Index(fields=["patient", "kind", "measured_at"])]


class MedicationReminder(BaseModel):
    """Rappel de prise d'un médicament, aux heures choisies (heure de Dakar), du début à la fin du traitement."""

    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="medication_reminders")
    relative = models.ForeignKey("accounts.Relative", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    prescription = models.ForeignKey("medical.Prescription", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    medicine = models.CharField(max_length=160)
    dosage = models.CharField(max_length=160, blank=True, help_text="Ex. 1 comprimé")
    times = models.JSONField(default=list)  # ["08:00", "20:00"]
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    sms = models.BooleanField(default=False, help_text="Aussi par SMS/WhatsApp (sinon notification gratuite sur le téléphone)")
    active = models.BooleanField(default=True)
    sent_keys = models.JSONField(default=list)  # « AAAA-MM-JJ HH:MM » déjà envoyés (les 30 derniers)

    class Meta:
        ordering = ["-created_at"]


class FollowUpProgram(BaseModel):
    """
    Programme de suivi d'une maladie chronique : le médecin inscrit son patient, et Fajma tient le
    calendrier à sa place — mesures à relever, examens à refaire, consultation à reprendre.

    Le protocole de départ vient de `care/programs.py` ; les rythmes et les objectifs sont **copiés dans
    la fiche** à l'inscription, parce qu'un médecin les adapte souvent (une tension cible plus basse chez
    un insuffisant rénal, un contrôle plus rapproché au début). Modifier le protocole plus tard ne change
    donc pas les programmes déjà ouverts.

    Un patient « perdu de vue » (ni mesure ni consultation depuis deux fois l'intervalle prévu) est
    signalé au médecin : c'est le premier problème du suivi au long cours, bien avant les objectifs.
    """

    patient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="followup_programs")
    relative = models.ForeignKey("accounts.Relative", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    doctor = models.ForeignKey("directory.Doctor", on_delete=models.PROTECT, related_name="followup_programs")
    condition_code = models.CharField(max_length=30, help_text="Code de medical/conditions.py")
    label = models.CharField(max_length=120)
    started_on = models.DateField()
    active = models.BooleanField(default=True)
    stopped_on = models.DateField(null=True, blank=True)
    stop_reason = models.CharField(max_length=200, blank=True)

    # Protocole retenu pour ce patient (copié puis modifiable).
    measurement_rules = models.JSONField(default=list, blank=True)  # [{kind, every_days, label}]
    lab_rules = models.JSONField(default=list, blank=True)  # [{code, every_days}]
    visit_days = models.PositiveSmallIntegerField(default=91)
    targets = models.JSONField(default=dict, blank=True)
    note = models.CharField(max_length=300, blank=True)

    # Suivi des rappels : pas plus d'un rappel patient tous les trois jours, ni plus d'une alerte
    # « perdu de vue » par mois au médecin.
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    lost_alert_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "relative", "condition_code"],
                condition=models.Q(active=True),
                name="one_active_program_per_condition",
            )
        ]
        indexes = [models.Index(fields=["doctor", "active"]), models.Index(fields=["patient", "active"])]

    @property
    def subject_name(self) -> str:
        return self.relative.full_name if self.relative else self.patient.full_name
