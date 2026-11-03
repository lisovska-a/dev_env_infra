import unittest

from app import app


class AppTest(unittest.TestCase):
    def test_home_and_health_are_available(self):
        with app.test_client() as client:
            home = client.get("/")
            self.assertEqual(home.status_code, 200)
            self.assertIn(b"Hello from app-dev!", home.data)
            health = client.get("/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.get_json(), {"status": "ok"})


if __name__ == "__main__":
    unittest.main()
