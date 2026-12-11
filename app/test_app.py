import unittest
from unittest.mock import patch

from app import create_app


class AppTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "APP_ENV": "test", "DATABASE_URL": "sqlite:///:memory:", "SEED_DEMO_DATA": False})
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.extensions["database"].dispose()

    def test_home_and_health_are_available(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b"Daylight", home.data)
        self.assertEqual(self.client.get("/health").get_json(), {"status": "ok"})
        self.assertEqual(self.client.get("/ready").get_json(), {"status": "ok", "database": "connected"})
        with self.client.get("/static/app.js") as asset:
            self.assertEqual(asset.status_code, 200)

    def test_task_create_complete_edit_and_delete(self):
        result = self.client.post("/api/tasks", json={"title": "Plan a good day", "due_date": "2026-12-11", "category": "personal"})
        self.assertEqual(result.status_code, 201)
        task = result.get_json()
        url = f"/api/tasks/{task['id']}"
        self.assertFalse(task["completed"])
        self.assertTrue(self.client.patch(url, json={"completed": True}).get_json()["completed"])
        self.client.patch(url, json={"title": "Plan a good week", "due_date": "2026-12-15", "completed": False})
        saved = self.client.get("/api/workspace").get_json()["tasks"][0]
        self.assertEqual((saved["title"], saved["due_date"], saved["completed"]), ("Plan a good week", "2026-12-15", False))
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get("/api/workspace").get_json()["tasks"], [])
        self.assertEqual(self.client.patch(url, json={"completed": True}).status_code, 404)

    def test_note_round_trip_and_edit(self):
        body = "A thought with <script> and 'quotes' stays plain text."
        result = self.client.post("/api/notes", json={"title": "Remember", "body": body, "color": "peach"})
        self.assertEqual(result.status_code, 201)
        note = result.get_json()
        self.assertEqual(note["body"], body)
        url = f"/api/notes/{note['id']}"
        self.client.patch(url, json={"body": "A new thought", "color": "lavender"})
        saved = self.client.get("/api/workspace").get_json()["notes"][0]
        self.assertEqual((saved["body"], saved["color"]), ("A new thought", "lavender"))
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get("/api/workspace").get_json()["notes"], [])

    def test_validation_and_cross_site_requests_do_not_change_data(self):
        for payload in ({"title": "", "due_date": "2026-12-11"},
                        {"title": "Task", "due_date": "2026-02-30"},
                        {"title": "Task", "due_date": "2026-12-11", "completed": "false"},
                        {"title": "Task", "due_date": "2026-12-11", "category": ["work"]},
                        {"id": 3, "title": "Task", "due_date": "2026-12-11"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/api/tasks", json=payload).status_code, 422)
        self.assertEqual(self.client.post("/api/tasks", json={"title": "Task", "due_date": "2026-12-11"},
                                         headers={"Origin": "https://another.example"}).status_code, 403)
        self.assertEqual(self.client.post("/api/tasks", data="not-json").status_code, 415)
        self.assertEqual(self.client.get("/api/workspace").get_json()["tasks"], [])

    def test_demo_seeding_runs_once_and_does_not_restore_deleted_tasks(self):
        self.app.config["SEED_DEMO_DATA"] = True
        runner = self.app.test_cli_runner()
        self.assertEqual(runner.invoke(args=["seed-demo"]).exit_code, 0)
        workspace = self.client.get("/api/workspace").get_json()
        self.assertEqual((len(workspace["tasks"]), len(workspace["notes"])), (10, 3))
        self.client.delete(f"/api/tasks/{workspace['tasks'][0]['id']}")
        self.assertEqual(runner.invoke(args=["seed-demo"]).exit_code, 0)
        self.assertEqual(len(self.client.get("/api/workspace").get_json()["tasks"]), 9)

    def test_production_never_falls_back_to_local_storage(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "Missing production database"):
                create_app({"APP_ENV": "production", "DATABASE_URL": None})


if __name__ == "__main__":
    unittest.main()
