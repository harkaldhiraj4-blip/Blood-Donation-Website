"""Automated tests for PulseConnect blood donation & blood bank platform."""

import os
import tempfile
import unittest

from app import create_app


class BloodPlatformTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.app = create_app(db_path=self.tmp.name, seed=True)
        self.client = self.app.test_client()

    def tearDown(self):
        if os.path.exists(self.tmp.name):
            os.unlink(self.tmp.name)

    def test_home_page_renders(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("Blood Request Card", html)
        self.assertIn("Sign Up &amp; Add Donor Information", html)
        self.assertIn("Connect a Blood Bank", html)

    def test_donor_registration_requires_consent_and_handles_disease_deferral(self):
        # Missing consent -> 400
        res = self.client.post(
            "/api/auth/register",
            json={
                "name": "Test User",
                "mobile": "+91-90000-00001",
                "email": "noconsent@example.com",
                "password": "password123",
                "blood_group": "O+",
                "location_name": "Connaught Place, Delhi",
                "consent_given": False,
                "disease_conditions": ["None / Healthy"],
            },
        )
        self.assertEqual(res.status_code, 400)

        # Deferral condition -> created but ineligible & unavailable
        res = self.client.post(
            "/api/auth/register",
            json={
                "name": "Deferred Donor",
                "mobile": "+91-90000-00002",
                "email": "deferred@example.com",
                "password": "password123",
                "blood_group": "O+",
                "location_name": "Connaught Place, Delhi",
                "consent_given": True,
                "disease_conditions": ["Anemia / Low Hemoglobin"],
                "disease_notes": "Recovering hemoglobin levels",
            },
        )
        self.assertEqual(res.status_code, 201)
        donor = res.get_json()["donor"]
        self.assertFalse(donor["is_eligible"])
        self.assertFalse(donor["is_available"])

    def test_donor_sign_in_and_profile_update(self):
        res = self.client.post(
            "/api/auth/register",
            json={
                "name": "Maya Singh",
                "mobile": "+91-98888-12345",
                "email": "maya@example.com",
                "password": "secretpassword",
                "blood_group": "A+",
                "location_name": "Indiranagar, Bengaluru",
                "consent_given": True,
                "disease_conditions": ["None / Healthy"],
            },
        )
        self.assertEqual(res.status_code, 201)

        # Logout & login
        self.client.post("/api/auth/logout")
        login_res = self.client.post(
            "/api/auth/login",
            json={"email": "maya@example.com", "password": "secretpassword"},
        )
        self.assertEqual(login_res.status_code, 200)
        self.assertEqual(login_res.get_json()["donor"]["name"], "Maya Singh")

        # Update availability
        upd_res = self.client.put(
            "/api/donor/profile",
            json={"is_available": False},
        )
        self.assertEqual(upd_res.status_code, 200)
        self.assertFalse(upd_res.get_json()["donor"]["is_available"])

    def test_blood_request_auto_fetches_nearby_donors_and_blood_banks(self):
        res = self.client.post(
            "/api/requests",
            json={
                "requester_type": "Hospital",
                "patient_name": "Suresh Raina",
                "hospital_name": "Metro Heart Hospital",
                "contact_mobile": "+91-99111-22334",
                "blood_group": "O+",
                "units_needed": 2,
                "urgency": "Critical",
                "location_name": "Connaught Place, Delhi",
                "radius_km": 25,
            },
        )
        self.assertEqual(res.status_code, 201)
        data = res.get_json()
        self.assertGreaterEqual(len(data["matched_donors"]), 1)
        self.assertGreaterEqual(len(data["matched_blood_banks"]), 1)
        # Verify mobile/phone is included for direct calling
        self.assertTrue(data["matched_donors"][0]["mobile"])
        self.assertTrue(data["matched_blood_banks"][0]["phone"])

    def test_connect_blood_bank_and_reserve_unit(self):
        create_res = self.client.post(
            "/api/blood-banks",
            json={
                "name": "Sunrise Blood Bank",
                "phone": "+91-80-1122-3344",
                "location_name": "Whitefield, Bengaluru",
                "hours": "24x7 Open",
                "inventory": {"B+": 4, "O+": 6},
            },
        )
        self.assertEqual(create_res.status_code, 201)
        bank_id = create_res.get_json()["blood_bank"]["id"]

        reserve_res = self.client.patch(
            f"/api/blood-banks/{bank_id}/inventory",
            json={"reserve_group": "B+", "units": 1},
        )
        self.assertEqual(reserve_res.status_code, 200)
        self.assertEqual(reserve_res.get_json()["blood_bank"]["inventory"]["B+"], 3)

    def test_database_status_and_export_and_empty_location_search(self):
        status_res = self.client.get("/api/db/status")
        self.assertEqual(status_res.status_code, 200)
        status = status_res.get_json()
        self.assertTrue(status["connected"])
        self.assertEqual(status["engine"], "SQLite3")
        self.assertGreaterEqual(status["tables"]["donors"], 1)

        export_res = self.client.get("/api/db/export")
        self.assertEqual(export_res.status_code, 200)
        self.assertIn("donors", export_res.get_json())

        nearby_res = self.client.get("/api/donors/nearby?blood_group=O%2B&location=")
        self.assertEqual(nearby_res.status_code, 200)
        self.assertGreaterEqual(len(nearby_res.get_json()["matched_donors"]), 1)


if __name__ == "__main__":
    unittest.main()
