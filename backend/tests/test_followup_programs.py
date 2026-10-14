"""
Programme de suivi des maladies chroniques : inscription, échéances calculées, objectifs, rappels au
patient, alerte « perdu de vue » au médecin, arrêt du suivi et droits d'accès.
"""

from datetime import timedelta

from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from audit.models import AuditEvent
from care import programs
from care.followup import due_items, is_lost, send_followup_reminders
from care.models import FollowUpProgram, Measurement
from labs.models import LabOrder, Laboratory, LabResult
from notifications.models import Notification

from .test_security import PASSWORD, ApiTestCase


class ProtocolTests(ApiTestCase):
    def test_protocols_point_to_known_conditions_and_analytes(self):
        from labs import analytes
        from medical.conditions import BY_CODE as CONDITIONS

        for p in programs.PROTOCOLS:
            self.assertIn(p.condition, CONDITIONS, p.condition)
            for rule in p.labs:
                self.assertIn(rule.code, analytes.CODES, f"{p.condition} → {rule.code}")
            for rule in p.measurements:
                self.assertIn(rule.kind, dict(Measurement.KINDS), f"{p.condition} → {rule.kind}")
            for key in p.targets:
                self.assertIn(key, programs.TARGET_LABELS, key)

    def test_catalog_is_for_doctors_only(self):
        self.assertEqual(self.client_for(self.doctor.user).get("/api/pro/followup/protocols").status_code, 200)
        self.assertEqual(self.client_for(self.p1).get("/api/pro/followup/protocols").status_code, 404)


class FollowUpTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        appt_id = self.book(self.p1).data["id"]
        self.set_appointment(appt_id, scheduled_at=self.past_visit(), status="completed")
        self.appt = Appointment.objects.get(id=appt_id)

    def enrol(self, user=None, **payload):
        data = {"patient_id": str(self.p1.id), "condition_code": "hypertension", **payload}
        return self.client_for(user or self.doctor.user).post("/api/pro/followup", data, format="json")

    def measure(self, days_ago=0, systolic=130, diastolic=80):
        m = Measurement.objects.create(
            patient=self.p1, kind="blood_pressure", systolic=systolic, diastolic=diastolic,
            measured_at=timezone.now() - timedelta(days=days_ago),
        )
        return m

    # ── Inscription ──

    def test_doctor_enrols_a_patient_with_the_protocol_copied(self):
        res = self.enrol()
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["label"], "Hypertension artérielle")
        self.assertEqual(res.data["visit_days"], 91)
        self.assertEqual(res.data["targets"], {"systolic_max": 140, "diastolic_max": 90})
        self.assertEqual(res.data["measurement_rules"][0]["kind"], "blood_pressure")
        self.assertTrue(res.data["advice"])
        self.assertTrue(Notification.objects.filter(user=self.p1, kind="followup").exists())
        self.assertTrue(AuditEvent.objects.filter(action="followup_started", patient=self.p1).exists())

    def test_targets_and_rhythm_can_be_adapted(self):
        res = self.enrol(condition_code="insuffisance_renale", visit_days=30, targets={"systolic_max": 125})
        self.assertEqual(res.data["visit_days"], 30)
        self.assertEqual(res.data["targets"]["systolic_max"], 125)
        self.assertEqual(res.data["targets"]["diastolic_max"], 80)  # conservé du protocole

    def test_invalid_enrolment_refused(self):
        self.assertEqual(self.enrol(condition_code="rougeole").status_code, 400)  # pas un suivi chronique
        self.assertEqual(self.enrol(visit_days=3).status_code, 400)
        self.assertEqual(self.enrol(targets={"inconnu": 1}).status_code, 400)
        self.assertEqual(self.enrol(targets={"systolic_max": "beaucoup"}).status_code, 400)
        self.assertEqual(self.enrol(patient_id=str(self.p2.id)).status_code, 404)  # patient non suivi
        self.assertEqual(self.enrol(user=self.p1).status_code, 404)

    def test_no_two_active_programs_for_the_same_condition(self):
        self.assertEqual(self.enrol().status_code, 200)
        res = self.enrol()
        self.assertEqual(res.status_code, 400)
        self.assertIn("déjà suivi", res.data["error"])

    # ── Échéances ──

    def test_due_items_are_computed_from_real_data(self):
        program = FollowUpProgram.objects.get(id=self.enrol().data["id"])
        items = {i["label"]: i for i in due_items(program)}
        # Rien n'a encore été relevé : tout est dû.
        self.assertTrue(items["Tension une fois par semaine, au calme, assis"]["due"])
        # Une mesure d'aujourd'hui éteint l'échéance pendant sept jours.
        self.measure()
        items = {i["kind"]: i for i in due_items(program)}
        self.assertFalse(items["measurement"]["due"])
        # Une mesure de dix jours : à refaire, avec trois jours de retard.
        Measurement.objects.all().update(measured_at=timezone.now() - timedelta(days=10))
        items = {i["kind"]: i for i in due_items(program)}
        self.assertTrue(items["measurement"]["due"])
        self.assertEqual(items["measurement"]["overdue_days"], 3)

    def test_completed_visit_resets_the_consultation_deadline(self):
        program = FollowUpProgram.objects.get(id=self.enrol().data["id"])
        visit = next(i for i in due_items(program) if i["kind"] == "visit")
        # La consultation d'inscription est terminée : la prochaine est dans trois mois.
        self.assertFalse(visit["due"])
        self.assertIsNotNone(visit["last_at"])

    def test_lab_deadline_uses_the_last_completed_result(self):
        program = FollowUpProgram.objects.get(id=self.enrol(condition_code="diabete").data["id"])
        lab = Laboratory.objects.create(name="Labo", city="Dakar", address="x", is_verified=True)
        order = LabOrder.objects.create(
            doctor=self.doctor, patient=self.p1, tests="HbA1c", laboratory=lab,
            status="completed", completed_at=timezone.now() - timedelta(days=30),
        )
        LabResult.objects.create(order=order, code="hba1c", label="HbA1c", unit="%", value=6.5, flag="normal")
        hba1c = next(i for i in due_items(program) if i.get("code") == "hba1c")
        self.assertFalse(hba1c["due"])  # dosée il y a 30 jours, à refaire à 91
        self.assertEqual(hba1c["every_days"], 91)

    # ── Objectifs ──

    def test_target_status_reads_the_last_values(self):
        self.enrol()
        self.measure(systolic=150, diastolic=95)
        mine = self.client_for(self.p1).get("/api/patient/followup").data[0]
        systolic = next(t for t in mine["targets_status"] if t["key"] == "systolic_max")
        self.assertEqual(systolic["value"], "150/95")
        self.assertFalse(systolic["reached"])
        self.measure(systolic=128, diastolic=78)
        mine = self.client_for(self.p1).get("/api/patient/followup").data[0]
        self.assertTrue(next(t for t in mine["targets_status"] if t["key"] == "systolic_max")["reached"])

    def test_target_without_any_value_is_undecided(self):
        self.enrol()
        mine = self.client_for(self.p1).get("/api/patient/followup").data[0]
        systolic = next(t for t in mine["targets_status"] if t["key"] == "systolic_max")
        self.assertIsNone(systolic["reached"])
        self.assertIn("aucune tension", systolic["detail"])

    # ── Rappels et décrochage ──

    def test_reminder_is_sent_once_every_three_days(self):
        self.enrol()
        Measurement.objects.all().delete()
        self.assertEqual(send_followup_reminders(), 1)
        self.assertTrue(Notification.objects.filter(user=self.p1, kind="followup", title__contains="chose(s) à faire").exists())
        self.assertEqual(send_followup_reminders(), 0)  # pas deux fois le même jour
        later = timezone.now() + timedelta(days=4)
        self.assertEqual(send_followup_reminders(later), 1)

    def test_nothing_is_sent_when_everything_is_up_to_date(self):
        program = FollowUpProgram.objects.get(id=self.enrol().data["id"])
        self.measure()
        # Analyses et consultation déjà à jour : seule la tension comptait.
        program.lab_rules = []
        program.save(update_fields=["lab_rules"])
        self.assertEqual(send_followup_reminders(), 0)

    def test_lost_patient_alerts_the_doctor_once_a_month(self):
        program = FollowUpProgram.objects.get(id=self.enrol().data["id"])
        self.assertFalse(is_lost(program, timezone.now()))
        # Plus rien pendant sept mois (deux fois les trois mois prévus).
        far = timezone.now() + timedelta(days=210)
        self.assertTrue(is_lost(program, far))
        send_followup_reminders(far)
        alert = Notification.objects.filter(user=self.doctor.user, title__startswith="Patient perdu de vue").first()
        self.assertIsNotNone(alert)
        self.assertIn("Hypertension", alert.body)
        before = Notification.objects.filter(title__startswith="Patient perdu de vue").count()
        send_followup_reminders(far + timedelta(days=5))
        self.assertEqual(Notification.objects.filter(title__startswith="Patient perdu de vue").count(), before)
        send_followup_reminders(far + timedelta(days=31))
        self.assertEqual(Notification.objects.filter(title__startswith="Patient perdu de vue").count(), before + 1)

    def test_a_measurement_proves_the_patient_is_still_followed(self):
        program = FollowUpProgram.objects.get(id=self.enrol().data["id"])
        far = timezone.now() + timedelta(days=210)
        Measurement.objects.create(patient=self.p1, kind="weight", value=70, measured_at=far - timedelta(days=5))
        program.measurement_rules = [{"kind": "weight", "every_days": 30, "label": "Poids"}]
        program.save(update_fields=["measurement_rules"])
        self.assertFalse(is_lost(program, far))

    # ── Vue médecin, arrêt, droits ──

    def test_doctor_dashboard_shows_late_patients(self):
        self.enrol()
        rows = self.client_for(self.doctor.user).get("/api/pro/followup").data
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["patient"]["full_name"], self.p1.full_name)
        self.assertGreaterEqual(rows[0]["late_count"], 1)

    def test_stop_and_restart(self):
        program_id = self.enrol().data["id"]
        res = self.client_for(self.doctor.user).post(
            f"/api/pro/followup/{program_id}", {"stop": True, "stop_reason": "Suivi repris par le cardiologue"}, format="json"
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(res.data["active"])
        self.assertTrue(AuditEvent.objects.filter(action="followup_stopped").exists())
        self.assertEqual(self.client_for(self.p1).get("/api/patient/followup").data, [])
        # Arrêté : on peut rouvrir un suivi pour la même maladie.
        self.assertEqual(self.enrol().status_code, 200)

    def test_adjust_after_enrolment(self):
        program_id = self.enrol().data["id"]
        res = self.client_for(self.doctor.user).post(
            f"/api/pro/followup/{program_id}", {"visit_days": 30, "note": "Traitement en cours d'adaptation"}, format="json"
        )
        self.assertEqual(res.data["visit_days"], 30)
        self.assertEqual(res.data["note"], "Traitement en cours d'adaptation")

    def test_another_doctor_cannot_touch_the_program(self):
        program_id = self.enrol().data["id"]
        intruder = User.objects.create_user(email="intrus@test.sn", password=PASSWORD, full_name="Intrus")
        from directory.models import Doctor

        Doctor.objects.create(user=intruder, full_name="Dr Intrus", city="Thiès", is_verified=True)
        self.assertEqual(self.client_for(intruder).get("/api/pro/followup").data, [])
        self.assertEqual(
            self.client_for(intruder).post(f"/api/pro/followup/{program_id}", {"visit_days": 365}, format="json").status_code, 404
        )

    def test_patient_sees_only_his_own_programs(self):
        self.enrol()
        self.assertEqual(len(self.client_for(self.p1).get("/api/patient/followup").data), 1)
        self.assertEqual(self.client_for(self.p2).get("/api/patient/followup").data, [])
        self.assertEqual(self.client.get("/api/patient/followup").status_code, 403)
