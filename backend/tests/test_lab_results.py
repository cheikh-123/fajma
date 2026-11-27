"""
Résultats d'analyses chiffrés : prescription par bilans, saisie au laboratoire, repères hors normes,
alerte au médecin sur une valeur critique, courbe d'évolution et droits d'accès.
"""

from datetime import time, timedelta

from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from labs import analytes
from labs.models import LabOrder, Laboratory, LaboratoryMember, LabResult
from notifications.models import Notification

from .test_security import PASSWORD, ApiTestCase


class CatalogTests(ApiTestCase):
    def test_every_panel_points_to_known_analytes(self):
        for panel in analytes.PANELS:
            for code in panel.analytes:
                self.assertIn(code, analytes.CODES, f"{panel.code} → {code}")

    def test_reference_range_follows_sex_when_it_differs(self):
        hb = analytes.BY_CODE["hemoglobine"]
        self.assertEqual(hb.range_for("M"), (13, 17))
        self.assertEqual(hb.range_for("F"), (12, 15))
        # Sans différence homme/femme, les mêmes bornes pour tout le monde.
        self.assertEqual(analytes.BY_CODE["potassium"].range_for("F"), (3.5, 5.0))

    def test_flags(self):
        hb = analytes.BY_CODE["hemoglobine"]
        self.assertEqual(analytes.flag_for(hb, 14, 13, 17), analytes.NORMAL)
        self.assertEqual(analytes.flag_for(hb, 11, 13, 17), analytes.LOW)
        self.assertEqual(analytes.flag_for(hb, 18, 13, 17), analytes.HIGH)
        self.assertEqual(analytes.flag_for(hb, 6, 13, 17), analytes.CRITICAL_LOW)

    def test_catalog_is_served_to_a_logged_in_user(self):
        res = self.client_for(self.p1).get("/api/labs/analytes")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["panels"])
        self.assertEqual(self.client.get("/api/labs/analytes").status_code, 403)


class LabResultTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.lab = Laboratory.objects.create(
            name="Labo Pasteur", city="Dakar", address="Plateau", is_verified=True, kind="both", modalities=["radio"]
        )
        self.biologist = User.objects.create_user(email="bio@test.sn", password=PASSWORD, full_name="Biologiste")
        LaboratoryMember.objects.create(laboratory=self.lab, user=self.biologist)
        self.p1.sex = "F"
        self.p1.save(update_fields=["sex"])
        self.appt = Appointment.objects.get(id=self.book(self.p1).data["id"])
        self.appt.status = "completed"
        self.appt.save(update_fields=["status"])

    def prescribe(self, **payload):
        return self.client_for(self.doctor.user).post(
            f"/api/pro/appointments/{self.appt.id}/lab-order", payload, format="json"
        )

    def order_sent(self, **payload):
        res = self.prescribe(**(payload or {"panels": ["nfs"]}))
        self.assertEqual(res.status_code, 200, res.data)
        order = LabOrder.objects.get(id=res.data["id"])
        self.client_for(self.p1).post(f"/api/labs/orders/{order.id}/send", {"laboratory_id": str(self.lab.id)}, format="json")
        order.refresh_from_db()
        return order

    def enter(self, order, values, user=None, **extra):
        return self.client_for(user or self.biologist).post(
            f"/api/labs/orders/{order.id}/values", {"values": values, **extra}, format="json"
        )

    # ── Prescription par bilans ──

    def test_doctor_prescribes_a_panel_and_the_lab_knows_what_to_fill(self):
        order = self.order_sent(panels=["nfs"], codes=["crp"])
        self.assertIn("crp", order.requested)
        self.assertIn("hemoglobine", order.requested)
        self.assertIn("Numération formule sanguine (NFS)", order.tests)
        self.assertIn("Protéine C réactive (CRP)", order.tests)
        # L'ordre du catalogue est respecté : l'hémoglobine avant la CRP.
        self.assertLess(order.requested.index("hemoglobine"), order.requested.index("crp"))

    def test_free_text_still_accepted_and_unknown_panel_refused(self):
        order = self.order_sent(tests="Glycémie à jeun et créatinine")
        self.assertEqual(order.requested, [])
        self.assertEqual(self.prescribe(panels=["inconnu"]).status_code, 400)
        self.assertEqual(self.prescribe().status_code, 400)  # ni texte ni bilan

    # ── Saisie ──

    def test_lab_enters_values_and_flags_are_computed(self):
        order = self.order_sent(panels=["nfs"])
        res = self.enter(order, [
            {"code": "hemoglobine", "value": 9.5},
            {"code": "plaquettes", "value": 250000},
            {"code": "leucocytes", "value": 12000},
        ])
        self.assertEqual(res.status_code, 200, res.data)
        values = {v["code"]: v for v in res.data["values"]}
        # Patiente : bornes 12–15, donc 9,5 g/dL est bas (et les bornes sont enregistrées).
        self.assertEqual(values["hemoglobine"]["flag"], "bas")
        self.assertEqual((values["hemoglobine"]["ref_low"], values["hemoglobine"]["ref_high"]), (12, 15))
        self.assertEqual(values["hemoglobine"]["unit"], "g/dL")
        self.assertEqual(values["plaquettes"]["flag"], "normal")
        self.assertEqual(values["leucocytes"]["flag"], "haut")
        order.refresh_from_db()
        self.assertEqual(order.status, "completed")

    def test_lab_can_override_the_reference_range(self):
        order = self.order_sent()
        res = self.enter(order, [{"code": "hemoglobine", "value": 11.5, "ref_low": 11, "ref_high": 16}])
        value = res.data["values"][0]
        self.assertEqual(value["flag"], "normal")  # normal selon les normes de ce laboratoire
        self.assertEqual((value["ref_low"], value["ref_high"]), (11, 16))

    def test_qualitative_result(self):
        order = self.order_sent(codes=["vih"])
        res = self.enter(order, [{"code": "vih", "text_value": "Négatif"}])
        value = res.data["values"][0]
        self.assertEqual(value["text_value"], "Négatif")
        self.assertIsNone(value["value"])
        self.assertFalse(value["abnormal"])
        # Une valeur hors liste est refusée.
        self.assertEqual(self.enter(order, [{"code": "vih", "text_value": "peut-être"}]).status_code, 400)

    def test_invalid_entries_refused(self):
        order = self.order_sent()
        self.assertEqual(self.enter(order, []).status_code, 400)
        self.assertEqual(self.enter(order, [{"code": "zzz", "value": 1}]).status_code, 400)
        self.assertEqual(self.enter(order, [{"code": "hemoglobine"}]).status_code, 400)
        self.assertEqual(self.enter(order, [{"code": "hemoglobine", "value": "beaucoup"}]).status_code, 400)
        self.assertEqual(
            self.enter(order, [{"code": "hemoglobine", "value": 12, "ref_low": 15, "ref_high": 12}]).status_code, 400
        )
        self.assertEqual(
            self.enter(order, [{"code": "hemoglobine", "value": 12}, {"code": "hemoglobine", "value": 13}]).status_code, 400
        )

    def test_correction_replaces_the_previous_entry(self):
        order = self.order_sent()
        self.enter(order, [{"code": "hemoglobine", "value": 9.5}])
        self.enter(order, [{"code": "hemoglobine", "value": 13.5}])
        self.assertEqual(LabResult.objects.filter(order=order).count(), 1)
        self.assertEqual(LabResult.objects.get(order=order).value, 13.5)

    def test_another_lab_cannot_enter_results(self):
        order = self.order_sent()
        other = User.objects.create_user(email="autre@test.sn", password=PASSWORD, full_name="Autre")
        LaboratoryMember.objects.create(
            laboratory=Laboratory.objects.create(name="Autre labo", city="Thiès", address="x", is_verified=True), user=other
        )
        self.assertEqual(self.enter(order, [{"code": "hemoglobine", "value": 12}], user=other).status_code, 404)
        # Le patient ne voit même pas la route : 404, sans dire si la demande existe.
        self.assertEqual(self.enter(order, [{"code": "hemoglobine", "value": 12}], user=self.p1).status_code, 404)

    def test_imaging_order_refuses_numeric_entry(self):
        order = self.order_sent(kind="imagerie", modality="radio", tests="Thorax face")
        self.assertEqual(self.enter(order, [{"code": "hemoglobine", "value": 12}]).status_code, 400)

    # ── Alertes et notifications ──

    def test_critical_value_alerts_the_prescribing_doctor(self):
        order = self.order_sent()
        self.enter(order, [{"code": "potassium", "value": 7.1}])
        alert = Notification.objects.filter(user=self.doctor.user, kind="lab_result", title__startswith="Résultat critique").first()
        self.assertIsNotNone(alert)
        self.assertIn("Potassium", alert.body)
        self.assertIn(order.reference, alert.body)

    def test_normal_results_do_not_alert_but_do_notify(self):
        order = self.order_sent()
        self.enter(order, [{"code": "potassium", "value": 4.1}])
        self.assertFalse(Notification.objects.filter(title__startswith="Résultat critique").exists())
        self.assertTrue(Notification.objects.filter(user=self.p1, kind="lab_result").exists())
        doctor_note = Notification.objects.filter(user=self.doctor.user, kind="lab_result").first()
        self.assertIn("tout est dans les normes", doctor_note.body)

    def test_draft_entry_does_not_notify(self):
        order = self.order_sent()
        self.enter(order, [{"code": "hemoglobine", "value": 12}], final=False)
        self.assertFalse(Notification.objects.filter(user=self.p1, kind="lab_result").exists())
        order.refresh_from_db()
        self.assertNotEqual(order.status, "completed")

    # ── Lecture et courbes ──

    def test_patient_reads_his_values(self):
        order = self.order_sent()
        self.enter(order, [{"code": "hemoglobine", "value": 9.5}])
        mine = self.client_for(self.p1).get("/api/labs/orders").data
        self.assertEqual(mine[0]["values"][0]["label"], "Hémoglobine")
        self.assertTrue(mine[0]["values"][0]["abnormal"])

    def test_history_and_trend(self):
        for value, days in ((9.0, 200), (10.5, 100), (12.5, 2)):
            order = self.order_sent()
            self.enter(order, [{"code": "hemoglobine", "value": value}])
            moment = timezone.now() - timedelta(days=days)
            LabOrder.objects.filter(id=order.id).update(completed_at=moment)
            LabResult.objects.filter(order=order).update(created_at=moment)
        res = self.client_for(self.p1).get("/api/patient/lab-history", {"code": "hemoglobine"})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual([p["value"] for p in res.data["points"]], [9.0, 10.5, 12.5])
        self.assertEqual(res.data["trend"], "hausse")
        self.assertEqual(res.data["unit"], "g/dL")
        self.assertEqual(self.client_for(self.p1).get("/api/patient/lab-history", {"code": "zzz"}).status_code, 400)

    def test_doctor_sees_the_curve_and_the_followed_parameters(self):
        for value in (9.0, 12.5):
            order = self.order_sent()
            self.enter(order, [{"code": "hemoglobine", "value": value}])
        res = self.client_for(self.doctor.user).get(f"/api/pro/patients/{self.p1.id}/lab-history", {"code": "hemoglobine"})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(res.data["points"]), 2)
        file = self.client_for(self.doctor.user).get(f"/api/pro/patients/{self.p1.id}").data
        self.assertEqual([t["code"] for t in file["lab_trends"]], ["hemoglobine"])

    def test_doctor_sees_only_the_analyses_he_prescribed(self):
        """
        Un confrere qui a vu le patient une fois n'ouvre pas pour autant toute sa biologie : la courbe
        et la liste des parametres suivis se limitent a ses propres prescriptions.
        """
        from directory.models import Doctor, DoctorAvailability
        from medical.models import DocumentShare, MedicalDocument

        for value in (9.0, 12.5):
            order = self.order_sent()
            self.enter(order, [{"code": "hemoglobine", "value": value}])

        # Un second medecin, qui a lui aussi recu le patient (il a donc acces a sa fiche).
        other_user = User.objects.create_user(email="confrere@test.sn", password=PASSWORD, full_name="Dr Confrere")
        other = Doctor.objects.create(
            user=other_user, full_name="Dr Confrere", specialty=self.spec, city="Dakar",
            consultation_price=10000, is_verified=True, order_number="SN-777", signature_path="s.png",
        )
        for weekday in range(1, 6):
            DoctorAvailability.objects.create(doctor=other, weekday=weekday, start_time=time(14), end_time=time(16))
        appt = Appointment.objects.create(
            doctor=other, patient=self.p1, scheduled_at=self.past_visit(), duration_minutes=30,
            mode="in_person", status="completed", price=10000,
        )
        self.assertTrue(appt.pk)

        curve = self.client_for(other_user).get(f"/api/pro/patients/{self.p1.id}/lab-history", {"code": "hemoglobine"})
        self.assertEqual(curve.status_code, 200)
        self.assertEqual(curve.data["points"], [])
        file = self.client_for(other_user).get(f"/api/pro/patients/{self.p1.id}").data
        self.assertEqual(file["lab_trends"], [])

        # Le prescripteur, lui, voit bien les deux valeurs.
        mine = self.client_for(self.doctor.user).get(f"/api/pro/patients/{self.p1.id}/lab-history", {"code": "hemoglobine"})
        self.assertEqual(len(mine.data["points"]), 2)

        # Et si le patient partage le compte rendu avec le confrere, celui-ci le voit.
        doc = MedicalDocument.objects.create(
            patient=self.p1, uploaded_by=self.p1, title="Resultats", category="analyse",
            file_path="x", mime_type="application/pdf", size_bytes=10,
        )
        last = LabOrder.objects.filter(patient=self.p1).order_by("-created_at").first()
        last.results.add(doc)
        DocumentShare.objects.create(document=doc, doctor=other)
        curve = self.client_for(other_user).get(f"/api/pro/patients/{self.p1.id}/lab-history", {"code": "hemoglobine"})
        self.assertEqual(len(curve.data["points"]), 1)

    def test_patient_always_sees_his_whole_series(self):
        """Le patient, lui, voit tout son historique : la restriction ne vise que les medecins."""
        for value in (9.0, 12.5):
            order = self.order_sent()
            self.enter(order, [{"code": "hemoglobine", "value": value}])
        mine = self.client_for(self.p1).get("/api/patient/lab-history", {"code": "hemoglobine"})
        self.assertEqual(len(mine.data["points"]), 2)

    def test_another_doctor_cannot_read_the_curve(self):
        order = self.order_sent()
        self.enter(order, [{"code": "hemoglobine", "value": 9.5}])
        intruder = User.objects.create_user(email="intrus@test.sn", password=PASSWORD, full_name="Intrus")
        res = self.client_for(intruder).get(f"/api/pro/patients/{self.p1.id}/lab-history", {"code": "hemoglobine"})
        self.assertIn(res.status_code, (403, 404))
        self.assertEqual(
            self.client_for(self.p2).get("/api/patient/lab-history", {"code": "hemoglobine"}).data["points"], []
        )
