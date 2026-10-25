"""
End-to-end test suite for MedMetrics Web UI and Authentication.
Validates session auth, role switching, and all 5 user flows:
1. Data Entry
2. Search
3. Tabular View
4. Detailed View (with AI & Audit Trail)
5. Analytics Dashboard
"""

import io
import unittest
from app import create_app
from lab_import.sample_pdf import SAMPLE_LINES, build_text_pdf


class TestUIAndAuthFlows(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.client = self.app.test_client()

    def test_unauthenticated_redirect(self):
        """Unauthenticated user accessing protected routes must redirect to login."""
        res = self.client.get("/dashboard")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

        res = self.client.get("/biomarkers-view")
        self.assertEqual(res.status_code, 302)

    def test_quick_login_and_role_switching(self):
        """Validates 1-click quick login for Patient and Clinician personas."""
        # Login as Patient
        res = self.client.get("/login/quick/patient-001", follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("דנה לוי", html)
        self.assertIn("מטופל", html)

        # Switch to Clinician
        res = self.client.get("/login/quick/doc-101", follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("יוסי כהן", html)
        self.assertIn("קלינאי", html)

    def test_user_registration_and_login_flow(self):
        """Validates user registration, password hashing, and authentication."""
        # 1. Register new clinician user
        reg_res = self.client.post("/register", data={
            "name": "רוני קלינאי",
            "username": "roni_doc",
            "password": "secret123",
            "confirm_password": "secret123",
            "role": "CLINICIAN",
        }, follow_redirects=True)
        self.assertEqual(reg_res.status_code, 200)
        html = reg_res.get_data(as_text=True)
        self.assertIn("רוני קלינאי", html)
        self.assertIn("קלינאי", html)

        # 2. Logout
        self.client.get("/logout")

        # 3. Login with wrong password should fail
        bad_login = self.client.post("/login", data={
            "username": "roni_doc",
            "password": "wrong_password",
        }, follow_redirects=True)
        self.assertEqual(bad_login.status_code, 200)
        self.assertIn("שם משתמש או סיסמה שגויים", bad_login.get_data(as_text=True))

        # 4. Login with correct password should succeed
        good_login = self.client.post("/login", data={
            "username": "roni_doc",
            "password": "secret123",
        }, follow_redirects=True)
        self.assertEqual(good_login.status_code, 200)
        self.assertIn("רוני קלינאי", good_login.get_data(as_text=True))

    def test_registration_validation(self):
        """Validates error cases during user registration."""
        # Mismatched passwords
        mismatch_res = self.client.post("/register", data={
            "name": "בדיקה",
            "username": "test_user",
            "password": "password123",
            "confirm_password": "different_password",
            "role": "PATIENT",
        }, follow_redirects=True)
        self.assertIn("אימות הסיסמה אינו תואם", mismatch_res.get_data(as_text=True))

        # Duplicate username (dana is seeded)
        dup_res = self.client.post("/register", data={
            "name": "דנה אחרת",
            "username": "dana",
            "password": "password123",
            "confirm_password": "password123",
            "role": "PATIENT",
        }, follow_redirects=True)
        self.assertIn("כבר קיים במערכת", dup_res.get_data(as_text=True))

    def test_full_five_user_flows(self):
        """
        Executes complete lifecycle across all 5 user flows:
        1. Login as Patient
        2. Flow 1: Data Entry (Record Glucose 210 mg/dL with auto-evaluate)
        3. Flow 4: Detailed View (measurement, summary, and history)
        4. Flow 2 & 3: Tabular View & Search
        5. Flow 5: Dashboard Analytics
        6. Switch to Clinician -> Review & Approve Biomarker
        """
        # 1. Login as Patient
        self.client.get("/login/quick/patient-001")

        # 2. Flow 1: Data Entry
        entry_page = self.client.get("/biomarkers-view/new")
        self.assertEqual(entry_page.status_code, 200)
        self.assertIn("מדד חדש", entry_page.get_data(as_text=True))

        record_res = self.client.post("/biomarkers-view/new", data={
            "name": "Glucose",
            "value": "210.0",
            "unit": "mg/dL",
            "patient_id": "patient-001",
            "notes": "Postprandial test after breakfast",
            "auto_evaluate": "yes",
        }, follow_redirects=True)
        self.assertEqual(record_res.status_code, 200)
        detail_html = record_res.get_data(as_text=True)

        # 3. Flow 4: Detailed View Verification
        self.assertIn("GLUCOSE", detail_html)
        self.assertIn("210", detail_html)
        self.assertIn("השוואה לבדיקות קודמות", detail_html)
        self.assertIn("אין בדיקות קודמות", detail_html)
        self.assertIn("הבדיקה נרשמה", detail_html)
        self.assertNotIn("הבדיקה נבדקה", detail_html)
        self.assertNotIn("Gemini", detail_html)
        self.assertNotIn("LangGraph", detail_html)

        self.assertIn("מספר בדיקה: bio-", detail_html)
        bio_id_start = detail_html.find("מספר בדיקה: ") + len("מספר בדיקה: ")
        bio_id = detail_html[bio_id_start:bio_id_start + 12].strip()

        waiting = self.client.post("/dashboard/run-ai-worker", follow_redirects=True)
        self.assertIn("הרשומות יתעדכנו בעוד רגע.", waiting.get_data(as_text=True))
        worker = self.app.extensions["ai_worker"]
        worker.agent._call_gemini_json = lambda prompt: (
            '{"risk_level":"ELEVATED","reference_range":{"min":70,"max":99,"unit":"mg/dL"},'
            '"clinical_summary":"גלוקוז 210 דורש מעקב","rag_sources":[]}'
        )
        self.assertGreaterEqual(worker.process_pending_once(), 1)
        evaluated = self.client.get(f"/biomarkers-view/{bio_id}")
        evaluated_html = evaluated.get_data(as_text=True)
        self.assertIn("הבדיקה נבדקה", evaluated_html)
        self.assertNotIn("Tavily", evaluated_html)

        # 4. Flows 2 & 3: Tabular View & Search
        table_res = self.client.get("/biomarkers-view")
        self.assertEqual(table_res.status_code, 200)
        table_html = table_res.get_data(as_text=True)
        self.assertIn("Glucose", table_html)
        self.assertIn("210", table_html)

        # Search filter
        search_res = self.client.get("/biomarkers-view?name=Glucose")
        self.assertEqual(search_res.status_code, 200)
        self.assertIn("Glucose", search_res.get_data(as_text=True))

        # 5. Flow 5: Dashboard Analytics
        dash_res = self.client.get("/dashboard")
        self.assertEqual(dash_res.status_code, 200)
        dash_html = dash_res.get_data(as_text=True)
        self.assertIn("מדדים שנרשמו", dash_html)
        self.assertIn("התראות קריטיות", dash_html)
        self.assertNotIn("LangGraph", dash_html)
        self.assertNotIn("ChromaDB", dash_html)

        # 6. Switch to Clinician & Review Biomarker
        self.client.get("/login/quick/doc-101")
        review_res = self.client.post(f"/biomarkers-view/{bio_id}/review", data={
            "decision": "APPROVED",
            "clinician_notes": "Prescribed Metformin 500mg. Schedule repeat test in 30 days.",
        }, follow_redirects=True)
        self.assertEqual(review_res.status_code, 200)
        reviewed_html = review_res.get_data(as_text=True)
        self.assertIn("נסקר ואושר", reviewed_html)
        self.assertIn("נסקר על ידי רופא", reviewed_html)
        self.assertIn("Prescribed Metformin", reviewed_html)

        replay_res = self.client.post("/dashboard/rebuild-projections", follow_redirects=True)
        self.assertEqual(replay_res.status_code, 200)
        self.assertIn("הנתונים רועננו.", replay_res.get_data(as_text=True))

        # 8. Logout
        logout_res = self.client.get("/logout", follow_redirects=True)
        self.assertEqual(logout_res.status_code, 200)
        self.assertIn("כניסה למערכת MedMetrics", logout_res.get_data(as_text=True))

    def test_search_filters_by_report_name(self):
        self.client.get("/login/quick/patient-001")
        self.client.post("/biomarkers-view/new", data={
            "name": "Hemoglobin",
            "value": "13.4",
            "unit": "g/dL",
        })
        self.client.post("/biomarkers-view/new", data={
            "name": "Platelets",
            "value": "246.5",
            "unit": "10^3/uL",
        })

        by_label = self.client.get("/biomarkers-view?q=HGB")
        label_html = by_label.get_data(as_text=True)
        self.assertIn("HGB", label_html)
        self.assertIn("13.4", label_html)
        self.assertNotIn("246.5", label_html)

        by_choice = self.client.get("/biomarkers-view?name=PLT")
        choice_html = by_choice.get_data(as_text=True)
        self.assertIn("PLT", choice_html)
        self.assertIn("246.5", choice_html)
        self.assertNotIn("13.4", choice_html)

    def test_entry_form_offers_full_panel(self):
        self.client.get("/login/quick/patient-001")
        page = self.client.get("/biomarkers-view/new")
        html = page.get_data(as_text=True)
        self.assertEqual(page.status_code, 200)
        for label in ("LDL-C", "HGB", "TSH", "VITAMIN D (25-OH)", "מדד שלא ברשימה"):
            self.assertIn(label, html)
        self.assertNotIn("ויטמין D", html)
        self.assertGreaterEqual(html.count("<option "), 40)
        self.assertNotIn(">מטופל<", html)

        recorded = self.client.post("/biomarkers-view/new", data={
            "name": "TSH",
            "value": "2.4",
            "unit": "mIU/L",
            "patient_id": "someone-else",
        }, follow_redirects=True)
        recorded_html = recorded.get_data(as_text=True)
        self.assertIn("TSH", recorded_html)
        self.assertIn("patient-001", recorded_html)
        self.assertNotIn("someone-else", recorded_html)

        custom = self.client.post("/biomarkers-view/new", data={
            "name": "__other__",
            "other_name": "Lipase",
            "value": "40",
            "unit": "IU/L",
        }, follow_redirects=True)
        self.assertIn("Lipase", custom.get_data(as_text=True))

        rejected = self.client.post("/biomarkers-view/new", data={
            "name": "Not A Real Option",
            "value": "1",
            "unit": "mg/dL",
        }, follow_redirects=True)
        self.assertIn("נא לבחור מדד מהרשימה", rejected.get_data(as_text=True))

    def test_clinician_opens_one_patient_at_a_time(self):
        """A clinician sees the patient list first, then only the chosen patient's tests."""
        self.client.get("/login/quick/patient-001")
        self.client.post("/biomarkers-view/new", data={
            "name": "Glucose",
            "value": "210.0",
            "unit": "mg/dL",
        })
        self.client.get("/logout")

        self.client.post("/register", data={
            "name": "נעמה",
            "username": "naama_clinician_view",
            "password": "secret123",
            "confirm_password": "secret123",
            "role": "PATIENT",
        })
        with self.client.session_transaction() as sess:
            naama_id = sess["user"]["id"]
        self.client.post("/biomarkers-view/new", data={
            "name": "Hemoglobin",
            "value": "13.4",
            "unit": "g/dL",
        })
        self.client.get("/logout")

        self.client.get("/login/quick/doc-101")
        dashboard = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("מטופלים", dashboard)
        self.assertIn("דנה לוי", dashboard)
        self.assertIn("נעמה", dashboard)
        self.assertNotIn("210.0", dashboard)
        self.assertNotIn("13.4", dashboard)
        self.assertNotIn("GLUCOSE", dashboard)

        patients_page = self.client.get("/biomarkers-view").get_data(as_text=True)
        self.assertIn("בחרו מטופל כדי לראות את הבדיקות שלו", patients_page)
        self.assertIn("דנה לוי", patients_page)
        self.assertNotIn("210.0", patients_page)
        self.assertNotIn("13.4", patients_page)

        dana = self.client.get("/biomarkers-view?patient_id=patient-001").get_data(as_text=True)
        self.assertIn("הבדיקות של דנה לוי", dana)
        self.assertIn("210.0", dana)
        self.assertIn("GLUCOSE", dana)
        self.assertNotIn("13.4", dana)
        self.assertNotIn("מדד חדש", dana)

        naama = self.client.get(f"/biomarkers-view?patient_id={naama_id}").get_data(as_text=True)
        self.assertIn("הבדיקות של נעמה", naama)
        self.assertIn("13.4", naama)
        self.assertNotIn("210.0", naama)

        filtered = self.client.get("/biomarkers-view?name=Glucose")
        self.assertNotIn("210.0", filtered.get_data(as_text=True))

    def test_new_patient_sees_only_own_data(self):
        self.client.get("/login/quick/patient-001")
        record = self.client.post("/biomarkers-view/new", data={
            "name": "Glucose",
            "value": "210.0",
            "unit": "mg/dL",
            "patient_id": "patient-001",
        })
        dana_detail_url = record.headers["Location"]
        self.client.get("/logout")

        self.client.post("/register", data={
            "name": "נעמה",
            "username": "naama",
            "password": "secret123",
            "confirm_password": "secret123",
            "role": "PATIENT",
        })
        html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("אין עדיין מדדים.", html)
        self.assertNotIn("Glucose", html)
        self.assertEqual(html.count('mt-1">0</div>'), 5)

        blocked = self.client.get(dana_detail_url, follow_redirects=True)
        self.assertIn("מדד לא נמצא במערכת.", blocked.get_data(as_text=True))

    def test_pdf_upload_preview_and_confirm(self):
        self.client.get("/login/quick/patient-001")
        page = self.client.get("/biomarkers-view/import")
        self.assertEqual(page.status_code, 200)
        self.assertIn("ייבוא דוח בדיקות דם", page.get_data(as_text=True))

        pdf = build_text_pdf(SAMPLE_LINES)
        preview = self.client.post(
            "/biomarkers-view/import",
            data={"file": (io.BytesIO(pdf), "labs.pdf")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        html = preview.get_data(as_text=True)
        self.assertEqual(preview.status_code, 200)
        self.assertIn("אישור השורות שחולצו", html)
        self.assertIn("Glucose", html)
        self.assertIn("Hemoglobin", html)
        self.assertIn("MedMetrics Demo Lab Report", html)

        confirmed = self.client.post(
            "/biomarkers-view/import/confirm",
            data={
                "include": "0",
                "name_0": "Glucose",
                "value_0": "145.0",
                "unit_0": "mg/dL",
                "patient_id": "patient-001",
            },
            follow_redirects=True,
        )
        confirmed_html = confirmed.get_data(as_text=True)
        self.assertEqual(confirmed.status_code, 200)
        self.assertIn("נרשמו", confirmed_html)
        self.assertIn("Glucose", confirmed_html)


if __name__ == "__main__":
    unittest.main()
