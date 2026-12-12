import os
import unittest
from unittest.mock import Mock, patch

import psycopg

from app import create_app
from database import RDSConnection, Task


class DatabaseTest(unittest.TestCase):
    def test_password_rotation_refreshes_secret_without_storing_it_in_environment(self):
        client = Mock()
        client.get_secret_value.side_effect = [
            {"SecretString": '{"username":"dbadmin","password":"old-test-value"}'},
            {"SecretString": '{"username":"dbadmin","password":"new-test-value"}'},
        ]
        connection = object()
        with patch.dict(os.environ, {"AWS_DEFAULT_REGION": "us-east-1", "DB_HOST": "postgres.example", "DB_SECRET_ARN": "test-secret-arn",
                                      "DB_SSLROOTCERT": "/test/rds.pem"}), \
                patch("boto3.client", return_value=client), \
                patch("psycopg.connect", side_effect=[psycopg.OperationalError("connection rejected"), connection, connection]) as connect:
            provider = RDSConnection()
            self.assertIs(provider(), connection)
            self.assertIs(provider(), connection)
            self.assertEqual(client.get_secret_value.call_count, 2)
            self.assertEqual(connect.call_args.kwargs["password"], "new-test-value")
            self.assertEqual(connect.call_args.kwargs["sslmode"], "verify-full")
            self.assertEqual(connect.call_args.kwargs["sslrootcert"], "/test/rds.pem")
            self.assertNotIn("DB_PASSWORD", os.environ)

    def test_database_failure_does_not_turn_liveness_into_an_asg_restart_loop(self):
        app = create_app({"TESTING": True, "APP_ENV": "test", "DATABASE_URL": "sqlite:///:memory:", "SEED_DEMO_DATA": False})
        engine = app.extensions["database"]
        try:
            Task.__table__.drop(engine)
            client = app.test_client()
            self.assertEqual(client.get("/health").status_code, 200)
            with self.assertLogs(app.logger, level="WARNING"):
                response = client.get("/ready")
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("sqlite", response.get_data(as_text=True))
        finally:
            engine.dispose()
