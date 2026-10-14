"""
Référence et contre-référence : rédaction par le référent, réception et réponse du confrère, accès du
patient, documents joints, et saisie d'une réponse revenue sur papier.
"""

from accounts.models import User
from appointments.models import Appointment
from audit.models import AuditEvent
from directory.models import Doctor, Specialty
from medical.models import DocumentShare, MedicalDocument
from notifications.models import Notification
from referrals.models import Referral

from .test_security import PASSWORD, ApiTestCase


class ReferralTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        # Le médecin référent doit porter ses mentions obligatoires (n° d'Ordre et signature).
        for doctor in (self.doctor,):
            doctor.order_number = "SN-1234"
            doctor.signature_path = "signatures/ref.png"
            doctor.save(update_fields=["order_number", "signature_path"])
        self.cardio_specialty, _ = Specialty.objects.get_or_create(slug="cardiologie", defaults={"name": "Cardiologie"})
        self.specialist_user = User.objects.create_user(email="cardio@test.sn", password=PASSWORD, full_name="Dr Fall")
        self.specialist = Doctor.objects.create(
            user=self.specialist_user,
            full_name="Dr Fall",
            specialty=self.cardio_specialty,
            city="Dakar",
            address="Hôpital Fann",
            is_verified=True,
            order_number="SN-9876",
            signature_path="signatures/fall.png",
        )
        # La consultation doit avoir eu lieu : une lettre ne se rédige pas avant d'avoir vu le patient.
        appt_id = self.book(self.p1).data["id"]
        self.set_appointment(appt_id, scheduled_at=self.past_visit(), status="completed")
        self.appt = Appointment.objects.get(id=appt_id)

    def refer(self, user=None, **payload):
        data = {
            "to_doctor_id": str(self.specialist.id),
            "to_level": "hopital_national",
            "urgency": "rapide",
            "reason": "Souffle cardiaque et dyspnée d'effort",
            "summary": "Patient vu ce jour, souffle systolique 3/6, dyspnée au 2e étage depuis un mois.",
            "done": "ECG fait : rythme sinusal. Traitement par furosémide commencé.",
            "question": "Échocardiographie et avis sur la conduite à tenir",
            **payload,
        }
        return self.client_for(user or self.doctor.user).post(
            f"/api/pro/appointments/{self.appt.id}/referral", data, format="json"
        )

    # ── Rédaction ──

    def test_referral_reaches_the_specialist_and_the_patient(self):
        res = self.refer()
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "sent")
        self.assertEqual(res.data["destination"], "Dr Fall")
        self.assertEqual(res.data["to_level_label"], "Hôpital national ou EPS")
        self.assertTrue(res.data["reference"].startswith("REF-"))
        self.assertTrue(Notification.objects.filter(user=self.specialist_user, kind="referral").exists())
        self.assertTrue(Notification.objects.filter(user=self.p1, kind="referral").exists())
        self.assertTrue(AuditEvent.objects.filter(action="referral_sent", patient=self.p1).exists())

    def test_structure_outside_fajma_accepted(self):
        res = self.refer(to_doctor_id=None, to_structure="Centre de santé de Mbour", to_level="centre", to_city="Mbour")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertIsNone(res.data["to_doctor"])
        self.assertEqual(res.data["destination"], "Centre de santé de Mbour")

    def test_destination_is_required(self):
        self.assertEqual(self.refer(to_doctor_id=None).status_code, 400)
        self.assertEqual(self.refer(to_doctor_id=str(self.doctor.id)).status_code, 400)  # soi-même
        self.assertEqual(self.refer(reason="").status_code, 400)
        self.assertEqual(self.refer(summary="trop bref").status_code, 400)

    def test_missing_mentions_block_the_letter(self):
        self.doctor.signature_path = ""
        self.doctor.save(update_fields=["signature_path"])
        res = self.refer()
        self.assertEqual(res.status_code, 400)
        self.assertIn("signature", res.data["error"])

    def test_only_the_doctor_of_the_appointment_can_refer(self):
        other_user = User.objects.create_user(email="autre@test.sn", password=PASSWORD, full_name="Dr Autre")
        Doctor.objects.create(user=other_user, full_name="Dr Autre", city="Thiès", is_verified=True, order_number="X", signature_path="s.png")
        self.assertEqual(self.refer(user=other_user).status_code, 404)
        self.assertEqual(self.refer(user=self.p1).status_code, 404)

    def test_attached_documents_must_be_shared_with_the_referring_doctor(self):
        doc = MedicalDocument.objects.create(
            patient=self.p1, uploaded_by=self.p1, title="Radio thorax", category="imagerie", file_path="x", mime_type="application/pdf", size_bytes=10
        )
        # Pas encore partagé avec le référent : refusé.
        self.assertEqual(self.refer(document_ids=[str(doc.id)]).status_code, 400)
        DocumentShare.objects.create(document=doc, doctor=self.doctor)
        res = self.refer(document_ids=[str(doc.id)])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["documents"][0]["title"], "Radio thorax")
        # Le destinataire y a maintenant accès.
        self.assertTrue(DocumentShare.objects.filter(document=doc, doctor=self.specialist).exists())

    # ── Réception et réponse ──

    def test_specialist_receives_then_answers(self):
        referral_id = self.refer().data["id"]
        received = self.client_for(self.specialist_user).get("/api/pro/referrals").data
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["patient"]["full_name"], self.p1.full_name)
        res = self.client_for(self.specialist_user).post(f"/api/pro/referrals/{referral_id}/received")
        self.assertEqual(res.data["status"], "received")
        self.assertTrue(
            Notification.objects.filter(user=self.doctor.user, kind="referral", title="Référence reçue").exists()
        )
        res = self.client_for(self.specialist_user).post(
            f"/api/pro/referrals/{referral_id}/answer",
            {
                "answer_diagnosis": "Rétrécissement aortique serré",
                "answer_body": "Échocardiographie : surface 0,8 cm². Indication chirurgicale retenue.",
                "answer_treatment": "Furosémide 40 mg/j, bêtabloquant à éviter.",
                "answer_followup": "Surveiller le poids et la tension chaque semaine",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "answered")
        self.assertEqual(res.data["answer"]["diagnosis"], "Rétrécissement aortique serré")
        self.assertFalse(res.data["answer"]["on_paper"])
        note = Notification.objects.filter(user=self.doctor.user, title__startswith="Contre-référence").first()
        self.assertIn("À poursuivre", note.body)
        self.assertTrue(AuditEvent.objects.filter(action="counter_referral", patient=self.p1).exists())

    def test_answer_twice_refused_and_only_recipient_answers(self):
        referral_id = self.refer().data["id"]
        payload = {"answer_body": "Vu, pris en charge, rien de grave à signaler pour l'instant."}
        self.assertEqual(
            self.client_for(self.doctor.user).post(f"/api/pro/referrals/{referral_id}/answer", payload, format="json").status_code, 404
        )
        self.assertEqual(
            self.client_for(self.specialist_user).post(f"/api/pro/referrals/{referral_id}/answer", payload, format="json").status_code, 200
        )
        self.assertEqual(
            self.client_for(self.specialist_user).post(f"/api/pro/referrals/{referral_id}/answer", payload, format="json").status_code, 400
        )

    def test_paper_answer_recorded_by_the_referring_doctor(self):
        referral_id = self.refer(to_doctor_id=None, to_structure="Hôpital de Thiès").data["id"]
        res = self.client_for(self.doctor.user).post(
            f"/api/pro/referrals/{referral_id}/paper-answer",
            {"answer_body": "Compte rendu rapporté par le patient : paludisme grave traité, sortie à J4.", "answer_followup": "Contrôle NFS à J10"},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(res.data["answer"]["on_paper"])
        self.assertEqual(res.data["status"], "answered")

    def test_cancel_before_any_answer(self):
        referral_id = self.refer().data["id"]
        self.assertEqual(self.client_for(self.doctor.user).post(f"/api/pro/referrals/{referral_id}/cancel").data["status"], "cancelled")
        # Annulée : le destinataire ne la voit plus.
        self.assertEqual(self.client_for(self.specialist_user).get("/api/pro/referrals").data, [])

    def test_cannot_cancel_after_the_answer(self):
        referral_id = self.refer().data["id"]
        self.client_for(self.specialist_user).post(
            f"/api/pro/referrals/{referral_id}/answer", {"answer_body": "Pris en charge, compte rendu transmis."}, format="json"
        )
        self.assertEqual(self.client_for(self.doctor.user).post(f"/api/pro/referrals/{referral_id}/cancel").status_code, 400)

    # ── Patient ──

    def test_patient_reads_his_letter_without_the_private_block(self):
        referral_id = self.refer().data["id"]
        mine = self.client_for(self.p1).get("/api/patient/referrals").data
        self.assertEqual(len(mine), 1)
        self.assertNotIn("patient", mine[0])  # sa propre fiche ne lui est pas renvoyée
        self.assertEqual(mine[0]["reason"], "Souffle cardiaque et dyspnée d'effort")
        one = self.client_for(self.p1).get(f"/api/documents/referrals/{referral_id}")
        self.assertEqual(one.status_code, 200)
        self.assertEqual(one.data["issuer"]["order_number"], "SN-1234")

    def test_another_patient_sees_nothing(self):
        referral_id = self.refer().data["id"]
        self.assertEqual(self.client_for(self.p2).get("/api/patient/referrals").data, [])
        self.assertEqual(self.client_for(self.p2).get(f"/api/documents/referrals/{referral_id}").status_code, 404)

    def test_reading_by_a_doctor_is_logged(self):
        referral_id = self.refer().data["id"]
        self.client_for(self.specialist_user).get(f"/api/documents/referrals/{referral_id}")
        self.assertTrue(AuditEvent.objects.filter(action="referral_viewed", patient=self.p1).exists())

    # ── Destinataires proposés ──

    def test_targets_are_filtered_and_exclude_myself(self):
        res = self.client_for(self.doctor.user).get("/api/pro/referrals/targets", {"specialty": "cardiologie"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual([d["full_name"] for d in res.data["doctors"]], ["Dr Fall"])
        self.assertTrue(res.data["levels"])
        everyone = self.client_for(self.doctor.user).get("/api/pro/referrals/targets").data["doctors"]
        self.assertNotIn(str(self.doctor.id), [d["id"] for d in everyone])
        # Un compte sans fiche médecin n'atteint pas la route (404 : rien n'est révélé).
        self.assertEqual(self.client_for(self.p1).get("/api/pro/referrals/targets").status_code, 404)

    def test_sent_list_shows_my_letters(self):
        self.refer()
        sent = self.client_for(self.doctor.user).get("/api/pro/referrals", {"sens": "envoyes"}).data
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["from_doctor"]["full_name"], self.doctor.full_name)
        self.assertEqual(self.client_for(self.doctor.user).get("/api/pro/referrals").data, [])


class ReferralModelTests(ApiTestCase):
    def test_destination_falls_back_to_the_level(self):
        appt = Appointment.objects.get(id=self.book(self.p1).data["id"])
        referral = Referral.objects.create(
            appointment=appt, patient=self.p1, from_doctor=self.doctor, to_level="centre", reason="x", summary="y" * 20
        )
        self.assertEqual(referral.destination, "Centre de santé")
        self.assertEqual(referral.subject_name, self.p1.full_name)
