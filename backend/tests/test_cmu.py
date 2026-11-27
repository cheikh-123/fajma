"""
Adhésion et renouvellement CMU par mobile money : demande, paiement, transmission à la mutuelle,
validation avec période d'observation, couverture créée pour tout le ménage, rappel d'échéance.
"""

from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from accounts.models import Relative, User
from audit.models import AuditEvent
from insurance.cmu import send_cmu_reminders, sync_enrollment
from insurance.models import Insurer, Mutuelle, MutuelleEnrollment, PatientCoverage
from insurance.reference import ensure_insurers
from notifications.models import Notification

from .test_security import PASSWORD, ApiTestCase

CHECKOUT_URL = "https://paydunya.test/checkout/cmu"


def fake_invoice(**_kwargs):
    """Facture simulée : un jeton différent à chaque appel, comme chez l'opérateur."""
    import secrets

    return f"tok-{secrets.token_hex(4)}", CHECKOUT_URL


class CmuTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        ensure_insurers(Insurer)
        self.insurer = Insurer.objects.get(slug="cmu-mutuelle")
        self.mutuelle = Mutuelle.objects.create(
            insurer=self.insurer,
            name="Mutuelle de santé de Grand-Yoff",
            region="Dakar",
            department="Dakar",
            commune="Grand-Yoff",
            annual_contribution=3500,
            waiting_period_days=90,
            coverage_percent=80,
        )
        self.admin = User.objects.create_user(email="admin@test.sn", password=PASSWORD, full_name="Admin", is_staff=True)
        self.child = Relative.objects.create(owner=self.p1, full_name="Fatou Enfant", birth_date="2019-05-02")

    def ask(self, user=None, **payload):
        data = {"mutuelle_id": str(self.mutuelle.id), **payload}
        with patch("payments.paydunya.create_invoice", side_effect=fake_invoice):
            return self.client_for(user or self.p1).post("/api/insurance/cmu", data, format="json")

    def pay(self, enrollment_id):
        """Simule le retour de l'opérateur : facture réglée."""
        with patch("payments.paydunya.confirm_invoice", return_value=("completed", None)):
            enrollment = MutuelleEnrollment.objects.select_related("mutuelle__insurer", "user").get(id=enrollment_id)
            sync_enrollment(enrollment)
        return MutuelleEnrollment.objects.get(id=enrollment_id)

    def validate(self, enrollment_id, **payload):
        return self.client_for(self.admin).post(
            f"/api/admin/cmu/{enrollment_id}", {"member_number": "CMU-GY-001234", **payload}, format="json"
        )

    # ── Demande et paiement ──

    def test_household_amount_is_per_person(self):
        res = self.ask(relative_ids=[str(self.child.id)])
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["people_count"], 2)
        self.assertEqual(res.data["unit_amount"], 3500)
        self.assertEqual(res.data["amount"], 7000)
        self.assertEqual(res.data["status"], "pending")
        self.assertEqual(res.data["checkout_url"], CHECKOUT_URL)
        self.assertEqual([m["name"] for m in res.data["members"]], [self.p1.full_name, "Fatou Enfant"])
        self.assertTrue(res.data["members"][0]["holder"])

    def test_mutuelles_are_listed_and_filtered(self):
        Mutuelle.objects.create(insurer=self.insurer, name="Mutuelle de Thiès", region="Thiès", commune="Thiès Est")
        res = self.client_for(self.p1).get("/api/insurance/mutuelles", {"commune": "Grand"})
        self.assertEqual([m["name"] for m in res.data], ["Mutuelle de santé de Grand-Yoff"])
        self.assertEqual(len(self.client_for(self.p1).get("/api/insurance/mutuelles").data), 2)
        self.assertEqual(self.client.get("/api/insurance/mutuelles").status_code, 403)

    def test_one_pending_request_at_a_time(self):
        self.assertEqual(self.ask().status_code, 200)
        res = self.ask()
        self.assertEqual(res.status_code, 400)
        self.assertIn("déjà en attente", res.data["error"])

    def test_unknown_relative_refused(self):
        other_child = Relative.objects.create(owner=self.p2, full_name="Enfant de p2")
        self.assertEqual(self.ask(relative_ids=[str(other_child.id)]).status_code, 400)

    def test_payment_notifies_the_household_and_the_admin(self):
        enrollment_id = self.ask().data["id"]
        enrollment = self.pay(enrollment_id)
        self.assertEqual(enrollment.status, "paid")
        self.assertIsNotNone(enrollment.receipt_number)  # reçu numéroté
        self.assertTrue(Notification.objects.filter(user=self.p1, kind="cmu", title="Cotisation CMU reçue").exists())
        self.assertTrue(Notification.objects.filter(user=self.admin, title="Adhésion CMU à transmettre").exists())

    # ── Validation par l'administration ──

    def test_validation_applies_the_waiting_period_and_creates_coverages(self):
        enrollment_id = self.ask(relative_ids=[str(self.child.id)]).data["id"]
        self.pay(enrollment_id)
        res = self.validate(enrollment_id)
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["status"], "active")
        self.assertEqual(res.data["member_number"], "CMU-GY-001234")
        # Période d'observation de 90 jours : la prise en charge ne commence pas aujourd'hui.
        start = timezone.localdate() + timedelta(days=90)
        self.assertEqual(res.data["valid_from"], start.isoformat())
        self.assertFalse(res.data["covering"])
        # Couverture créée pour le titulaire et pour l'enfant : le tiers payant marche sans ressaisie.
        coverages = PatientCoverage.objects.filter(user=self.p1, insurer=self.insurer)
        self.assertEqual(coverages.count(), 2)
        self.assertEqual({c.member_number for c in coverages}, {"CMU-GY-001234"})
        self.assertEqual({c.coverage_percent for c in coverages}, {80})
        self.assertTrue(Notification.objects.filter(user=self.p1, title="Adhésion CMU active").exists())
        self.assertTrue(AuditEvent.objects.filter(action="admin_cmu_validated", patient=self.p1).exists())

    def test_admin_can_set_the_start_date_himself(self):
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        res = self.validate(enrollment_id, valid_from=timezone.localdate().isoformat(), months=6)
        self.assertEqual(res.data["valid_from"], timezone.localdate().isoformat())
        self.assertTrue(res.data["covering"])
        self.assertEqual(res.data["months"], 6)

    def test_refusal_tells_the_patient_why(self):
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        res = self.client_for(self.admin).post(
            f"/api/admin/cmu/{enrollment_id}", {"refuse": True, "reason": "Commune hors du ressort de la mutuelle"}, format="json"
        )
        self.assertEqual(res.data["status"], "refused")
        self.assertEqual(PatientCoverage.objects.filter(user=self.p1).count(), 0)
        note = Notification.objects.filter(user=self.p1, title="Adhésion CMU refusée").first()
        self.assertIn("Commune hors du ressort", note.body)
        self.assertEqual(self.client_for(self.admin).post(f"/api/admin/cmu/{enrollment_id}", {"refuse": True}, format="json").status_code, 400)

    def test_unpaid_request_cannot_be_validated(self):
        enrollment_id = self.ask().data["id"]
        self.assertEqual(self.validate(enrollment_id).status_code, 400)

    def test_only_an_admin_decides(self):
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        self.assertEqual(
            self.client_for(self.p1).post(f"/api/admin/cmu/{enrollment_id}", {"member_number": "X"}, format="json").status_code, 403
        )
        self.assertEqual(self.client_for(self.p1).get("/api/admin/cmu").status_code, 403)

    # ── Renouvellement ──

    def test_renewal_opens_only_near_the_end(self):
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        self.validate(enrollment_id, valid_from=timezone.localdate().isoformat())
        # Adhésion toute neuve : pas de renouvellement, et pas de seconde adhésion non plus.
        self.assertEqual(self.ask(kind="renouvellement").status_code, 400)
        self.assertEqual(self.ask().status_code, 400)
        MutuelleEnrollment.objects.filter(id=enrollment_id).update(valid_until=timezone.localdate() + timedelta(days=20))
        res = self.ask(kind="renouvellement")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.data["kind"], "renouvellement")

    def test_renewal_has_no_waiting_period(self):
        first_id = self.ask().data["id"]
        self.pay(first_id)
        self.validate(first_id, valid_from=timezone.localdate().isoformat())
        MutuelleEnrollment.objects.filter(id=first_id).update(valid_until=timezone.localdate() + timedelta(days=20))
        renewal_id = self.ask(kind="renouvellement").data["id"]
        self.pay(renewal_id)
        res = self.validate(renewal_id)
        self.assertEqual(res.data["valid_from"], timezone.localdate().isoformat())
        self.assertTrue(res.data["covering"])

    def test_renewal_without_any_membership_refused(self):
        self.assertEqual(self.ask(kind="renouvellement").status_code, 400)

    def test_reminder_is_sent_once_before_the_end(self):
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        self.validate(enrollment_id, valid_from=timezone.localdate().isoformat())
        self.assertEqual(send_cmu_reminders(), 0)  # échéance encore loin
        MutuelleEnrollment.objects.filter(id=enrollment_id).update(valid_until=timezone.localdate() + timedelta(days=30))
        self.assertEqual(send_cmu_reminders(), 1)
        note = Notification.objects.filter(user=self.p1, title="Renouvellement CMU").first()
        self.assertIn("dans 30 jours", note.body)
        self.assertEqual(send_cmu_reminders(), 0)  # jamais deux fois

    # ── Mutuelles (administration) ──

    def test_admin_creates_and_updates_a_mutuelle(self):
        res = self.client_for(self.admin).post(
            "/api/admin/mutuelles",
            {"name": "Mutuelle de Pikine", "region": "Dakar", "commune": "Pikine", "annual_contribution": 3500},
            format="json",
        )
        self.assertEqual(res.status_code, 200, res.data)
        created = next(m for m in res.data if m["name"] == "Mutuelle de Pikine")
        res = self.client_for(self.admin).post(
            "/api/admin/mutuelles", {"id": created["id"], "waiting_period_days": 30, "is_active": False}, format="json"
        )
        updated = next(m for m in res.data if m["id"] == created["id"])
        self.assertEqual(updated["waiting_period_days"], 30)
        self.assertFalse(updated["is_active"])
        # Inactive : plus proposée à l'adhésion.
        self.assertNotIn("Mutuelle de Pikine", [m["name"] for m in self.client_for(self.p1).get("/api/insurance/mutuelles").data])
        self.assertTrue(AuditEvent.objects.filter(action="admin_mutuelle_saved").exists())

    def test_inactive_mutuelle_refuses_new_requests(self):
        self.mutuelle.is_active = False
        self.mutuelle.save(update_fields=["is_active"])
        self.assertEqual(self.ask().status_code, 404)

    # ── Vue du patient ──

    def test_patient_sees_his_own_enrollments_only(self):
        self.ask()
        self.assertEqual(len(self.client_for(self.p1).get("/api/insurance/cmu").data), 1)
        self.assertEqual(self.client_for(self.p2).get("/api/insurance/cmu").data, [])

    def test_refresh_never_undoes_a_decided_enrollment(self):
        """
        Une adhesion validee (ou refusee) ne se relit plus chez l'operateur : la relire la ramenait a
        « payee », effacant le numero d'adherent cote demande et renvoyant les avis de cotisation.
        """
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        self.validate(enrollment_id)
        before = Notification.objects.filter(user=self.p1, title="Cotisation CMU reçue").count()
        with patch("payments.paydunya.confirm_invoice", return_value=("completed", None)) as confirm:
            res = self.client_for(self.p1).post(f"/api/insurance/cmu/{enrollment_id}/refresh")
        self.assertEqual(res.data["status"], "active")
        self.assertEqual(res.data["member_number"], "CMU-GY-001234")
        confirm.assert_not_called()  # l'operateur n'est meme pas interroge
        self.assertEqual(Notification.objects.filter(user=self.p1, title="Cotisation CMU reçue").count(), before)

    def test_refresh_never_revives_a_refused_enrollment(self):
        enrollment_id = self.ask().data["id"]
        self.pay(enrollment_id)
        self.client_for(self.admin).post(
            f"/api/admin/cmu/{enrollment_id}", {"refuse": True, "reason": "Hors ressort"}, format="json"
        )
        with patch("payments.paydunya.confirm_invoice", return_value=("completed", None)):
            res = self.client_for(self.p1).post(f"/api/insurance/cmu/{enrollment_id}/refresh")
        self.assertEqual(res.data["status"], "refused")

    def test_refresh_reads_the_provider_state(self):
        enrollment_id = self.ask().data["id"]
        with patch("payments.paydunya.confirm_invoice", return_value=("completed", None)):
            res = self.client_for(self.p1).post(f"/api/insurance/cmu/{enrollment_id}/refresh")
        self.assertEqual(res.data["status"], "paid")
        self.assertEqual(self.client_for(self.p2).post(f"/api/insurance/cmu/{enrollment_id}/refresh").status_code, 404)
