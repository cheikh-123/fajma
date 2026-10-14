"""
Substitution générique et prix : reconnaissance du produit prescrit, catalogue de l'officine,
équivalent le moins cher proposé au patient, et respect de la mention « non substituable ».
"""

from datetime import timedelta

from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from audit.models import AuditEvent
from directory.models import Pharmacy
from medical import substitution as subst
from medical.models import Prescription
from pharmacy.models import MedicineAnswer, MedicineQuery, MedicineStock, PharmacyMember

from .test_security import PASSWORD, ApiTestCase


class RecognitionTests(ApiTestCase):
    """Aucune base de données : seule la reconnaissance du texte écrit par le médecin."""

    def test_brand_and_generic_are_told_apart(self):
        brand = subst.find_presentation("Clamoxyl 500 mg")
        self.assertEqual((brand.code, brand.label, brand.is_generic), ("amoxicilline", "Clamoxyl", False))
        generic = subst.find_presentation("Amoxicilline 1 g")
        self.assertEqual((generic.code, generic.is_generic), ("amoxicilline", True))

    def test_longest_name_wins(self):
        # « Amoxicilline + acide clavulanique » ne doit pas être confondu avec l'amoxicilline seule.
        self.assertEqual(subst.find_presentation("Augmentin 1 g").code, "amoxicilline_clavulanate")
        self.assertEqual(subst.find_presentation("Amoxicilline 1 g").code, "amoxicilline")

    def test_unknown_product(self):
        self.assertIsNone(subst.find_presentation("Sirop maison au citron"))

    def test_equivalents_exclude_the_prescribed_one(self):
        prescribed, others = subst.equivalents("Clamoxyl")
        self.assertEqual(prescribed.label, "Clamoxyl")
        labels = [p.label for p in others]
        self.assertIn("Amoxicilline", labels)
        self.assertNotIn("Clamoxyl", labels)


class PharmacyStockTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.pharmacy = Pharmacy.objects.create(
            name="Pharmacie Guigon", city="Dakar", address="Plateau", latitude=14.6, longitude=-17.4, is_verified=True
        )
        self.pharmacist = User.objects.create_user(email="ph@test.sn", password=PASSWORD, full_name="Pharmacien")
        PharmacyMember.objects.create(pharmacy=self.pharmacy, user=self.pharmacist)

    def post(self, payload, user=None):
        return self.client_for(user or self.pharmacist).post("/api/pharmacy/stock", payload, format="json")

    def test_pharmacist_declares_a_price_and_sees_it(self):
        res = self.post({"code": "amoxicilline", "presentation": "Amoxicilline", "price": 1500})
        self.assertEqual(res.status_code, 200, res.data)
        line = res.data["stock"][0]
        self.assertEqual((line["presentation"], line["price"], line["is_generic"]), ("Amoxicilline", 1500, True))
        self.assertFalse(line["stale"])
        self.assertTrue(AuditEvent.objects.filter(action="pharmacy_price_updated").exists())

    def test_same_presentation_is_updated_not_duplicated(self):
        self.post({"code": "amoxicilline", "presentation": "Amoxicilline", "price": 1500})
        res = self.post({"code": "amoxicilline", "presentation": "Amoxicilline", "price": 1200, "available": False})
        self.assertEqual(len(res.data["stock"]), 1)
        self.assertEqual((res.data["stock"][0]["price"], res.data["stock"][0]["available"]), (1200, False))

    def test_unknown_medicine_or_presentation_refused(self):
        self.assertEqual(self.post({"code": "sirop-maison", "presentation": "X", "price": 100}).status_code, 400)
        self.assertEqual(self.post({"code": "amoxicilline", "presentation": "Doliprane", "price": 100}).status_code, 400)
        self.assertEqual(self.post({"code": "amoxicilline", "presentation": "Amoxicilline"}).status_code, 400)

    def test_line_can_be_deleted_and_belongs_to_the_pharmacy(self):
        line_id = self.post({"code": "paracetamol", "presentation": "Doliprane", "price": 900}).data["stock"][0]["id"]
        intruder = User.objects.create_user(email="intrus@test.sn", password=PASSWORD, full_name="Intrus")
        self.assertEqual(self.post({"delete_id": line_id}, user=intruder).status_code, 403)
        self.assertEqual(self.post({"delete_id": line_id}).status_code, 200)
        self.assertFalse(MedicineStock.objects.filter(id=line_id).exists())

    def test_patient_cannot_use_the_pharmacist_catalog(self):
        self.assertEqual(self.client_for(self.p1).get("/api/pharmacy/stock").status_code, 403)
        self.assertEqual(self.client_for(self.pharmacist).get("/api/pharmacy/medicines").status_code, 200)


class SubstitutionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.cheap = Pharmacy.objects.create(
            name="Pharmacie du Marché", city="Dakar", address="Sandaga", latitude=14.6, longitude=-17.4, is_verified=True
        )
        self.dear = Pharmacy.objects.create(
            name="Pharmacie Centrale", city="Dakar", address="Plateau", latitude=14.6, longitude=-17.4, is_verified=True
        )
        self.far = Pharmacy.objects.create(
            name="Pharmacie de Thiès", city="Thiès", address="Centre", latitude=14.7, longitude=-16.9, is_verified=True
        )
        for p in (self.cheap, self.dear, self.far):
            PharmacyMember.objects.create(pharmacy=p, user=User.objects.create_user(email=f"{p.id}@test.sn", password=PASSWORD, full_name="Ph"))
        # Le princeps à 6 500 F dans les deux officines de Dakar, le générique à 1 500 F dans une seule.
        MedicineStock.objects.create(pharmacy=self.dear, code="amoxicilline", presentation="Clamoxyl", is_generic=False, price=6500)
        MedicineStock.objects.create(pharmacy=self.cheap, code="amoxicilline", presentation="Clamoxyl", is_generic=False, price=6000)
        MedicineStock.objects.create(pharmacy=self.cheap, code="amoxicilline", presentation="Amoxicilline", is_generic=True, price=1500)
        MedicineStock.objects.create(pharmacy=self.far, code="amoxicilline", presentation="Amoxicilline", is_generic=True, price=900)
        self.p1.city = "Dakar"
        self.p1.save(update_fields=["city"])

    def prescribe(self, items):
        appt = Appointment.objects.get(id=self.book(self.p1).data["id"])
        return Prescription.objects.create(
            appointment=appt,
            patient=self.p1,
            doctor=self.doctor,
            content="x",
            items=items,
            valid_until=timezone.localdate() + timedelta(days=30),
        )

    def ask(self, prescription, user=None, **query):
        url = f"/api/documents/prescriptions/{prescription.id}/substitutions"
        return self.client_for(user or self.p1).get(url, query)

    def test_cheaper_generic_is_proposed_with_the_saving(self):
        p = self.prescribe([{"name": "Clamoxyl", "dosage": "500 mg", "posology": "1 x 3/j", "non_substitutable": False}])
        res = self.ask(p)
        self.assertEqual(res.status_code, 200, res.data)
        line = res.data["lines"][0]
        self.assertEqual(line["prescribed"]["label"], "Clamoxyl")
        self.assertEqual(line["medicine"]["dci"], "Amoxicilline")
        self.assertEqual(line["prescribed_price"], 6000)  # le moins cher des deux princeps de Dakar
        self.assertEqual(line["cheapest"]["presentation"], "Amoxicilline")
        self.assertEqual(line["cheapest"]["price"], 1500)
        self.assertEqual(line["saving"], 4500)
        self.assertEqual(res.data["total_saving"], 4500)
        self.assertIn("même substance", line["advice"])

    def test_city_of_the_patient_limits_the_offers(self):
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j"}])
        # Par défaut, la ville du patient (Dakar) : le générique à 900 F de Thiès n'est pas proposé.
        self.assertEqual(self.ask(p).data["lines"][0]["cheapest"]["price"], 1500)
        self.assertEqual(self.ask(p, city="Thiès").data["lines"][0]["cheapest"]["price"], 900)
        self.assertEqual(self.ask(p, city="Saint-Louis").data["lines"][0]["offers"], [])

    def test_non_substitutable_line_proposes_nothing(self):
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j", "non_substitutable": True}])
        line = self.ask(p).data["lines"][0]
        self.assertTrue(line["non_substitutable"])
        self.assertIsNone(line["cheapest"])
        self.assertEqual(line["offers"], [])
        self.assertIn("non substituable", line["advice"])

    def test_generic_already_prescribed(self):
        p = self.prescribe([{"name": "Amoxicilline", "posology": "1 x 3/j"}])
        line = self.ask(p).data["lines"][0]
        self.assertTrue(line["prescribed"]["is_generic"])
        self.assertIsNone(line["saving"])
        self.assertIn("déjà le générique", line["advice"])

    def test_unknown_product_says_so_without_crashing(self):
        p = self.prescribe([{"name": "Sirop maison", "posology": "1 cuillère"}])
        line = self.ask(p).data["lines"][0]
        self.assertFalse(line["known"])
        self.assertIsNone(line["medicine"])
        self.assertIn("pharmacien", line["advice"])

    def test_unavailable_stock_is_not_proposed(self):
        MedicineStock.objects.filter(pharmacy=self.cheap, presentation="Amoxicilline").update(available=False)
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j"}])
        self.assertIsNone(self.ask(p).data["lines"][0]["cheapest"])

    def test_old_price_is_flagged_to_confirm(self):
        old = timezone.now() - timedelta(days=MedicineStock.PRICE_STALE_DAYS + 5)
        MedicineStock.objects.filter(pharmacy=self.cheap).update(updated_at=old)
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j"}])
        cheapest = self.ask(p).data["lines"][0]["cheapest"]
        self.assertTrue(cheapest["stale"])

    def test_price_given_in_an_availability_answer_counts(self):
        MedicineStock.objects.all().delete()
        query = MedicineQuery.objects.create(patient=self.p1, medicine="Clamoxyl 500 mg", expires_at=timezone.now() + timedelta(hours=24))
        MedicineAnswer.objects.create(query=query, pharmacy=self.dear, status="available", price=6500, answered_at=timezone.now())
        query2 = MedicineQuery.objects.create(patient=self.p1, medicine="Amoxicilline 500 mg", expires_at=timezone.now() + timedelta(hours=24))
        MedicineAnswer.objects.create(query=query2, pharmacy=self.cheap, status="available", price=1400, answered_at=timezone.now())
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j"}])
        line = self.ask(p).data["lines"][0]
        self.assertEqual(line["saving"], 5100)
        self.assertEqual(line["cheapest"]["source"], "reponse")

    def test_another_patient_cannot_read_the_prescription(self):
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j"}])
        self.assertEqual(self.ask(p, user=self.p2).status_code, 404)

    def test_pharmacist_sees_equivalents_of_his_own_stock_only(self):
        p = self.prescribe([{"name": "Clamoxyl", "posology": "1 x 3/j"}])
        pharmacist = self.cheap.members.first().user
        self.client_for(self.p1).post(
            "/api/pharmacy/orders", {"prescription_id": str(p.id), "pharmacy_id": str(self.cheap.id)}, format="json"
        )
        board = self.client_for(pharmacist).get("/api/pharmacy/dashboard").data
        lines = board["orders"][0]["prescription"]["substitutions"]
        self.assertEqual(lines[0]["cheapest"]["price"], 1500)
        self.assertTrue(all(o["pharmacy"]["name"] == "Pharmacie du Marché" for o in lines[0]["offers"]))
        # Et il a bien accès à la comparaison complète de l'ordonnance qu'il traite.
        self.assertEqual(self.ask(p, user=pharmacist).status_code, 200)

    def test_public_price_search(self):
        res = self.client_for(self.p1).get("/api/pharmacy/prices", {"q": "Clamoxyl", "city": "Dakar"})
        self.assertTrue(res.data["found"])
        self.assertEqual(res.data["medicine"]["dci"], "Amoxicilline")
        self.assertEqual(res.data["offers"][0]["price"], 1500)
        self.assertFalse(self.client_for(self.p1).get("/api/pharmacy/prices", {"q": "zzzzz"}).data["found"])
