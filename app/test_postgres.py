"""Integration checks against an explicitly configured disposable test database."""
import os
from pathlib import Path
import unittest

from sqlalchemy import create_engine, make_url, text

from app import create_app


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to a disposable PostgreSQL database")
class PostgresTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = os.environ["TEST_DATABASE_URL"]
        if not make_url(url).database.endswith("_test"):
            raise ValueError("Integration tests require a disposable database ending in _test")
        cls.url = url
        cls.engine = create_engine(url)
        with cls.engine.begin() as connection:
            for migration in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                connection.exec_driver_sql(migration.read_text())

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        with self.engine.begin() as connection:
            for table in ("tasks", "notes", "workspace_settings"):
                connection.execute(text(f"DELETE FROM {table}"))

    def test_changes_survive_new_application_processes(self):
        config = {"TESTING": True, "APP_ENV": "test", "DATABASE_URL": self.url, "SEED_DEMO_DATA": False}
        first = create_app(config)
        task = first.test_client().post("/api/tasks", json={"title": "Persist in PostgreSQL", "due_date": "2026-12-11"}).get_json()
        first.test_client().patch(f"/api/tasks/{task['id']}", json={"completed": True})
        first.extensions["database"].dispose()
        second = create_app(config)
        saved = second.test_client().get("/api/workspace").get_json()["tasks"]
        self.assertEqual((saved[0]["title"], saved[0]["completed"]), ("Persist in PostgreSQL", True))
        self.assertEqual(second.test_client().get("/ready").status_code, 200)
        second.extensions["database"].dispose()

    def test_additive_migrations_preserve_notes_and_can_be_repeated(self):
        with self.engine.begin() as connection:
            connection.execute(text("INSERT INTO notes (body) VALUES (:body)"), {"body": "Keep this existing note"})
            for migration in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                connection.exec_driver_sql(migration.read_text())
            saved = connection.execute(text("SELECT title, body FROM notes")).one()
            self.assertEqual(tuple(saved), ("Untitled note", "Keep this existing note"))
