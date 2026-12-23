"""Tests for local H01 CEO PBKDF2 password hashing and loopback auth guards."""
from __future__ import annotations

import os
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.local_ceo_host import _hash_password, _verify_password, build_local_auth_router


class TestLocalCeoAuthHelpers(TestCase):
    def test_pbkdf2_hash_and_verify(self):
        salt = b"0123456789abcdef"
        digest_hex = _hash_password("StrongCeoPass!2026", salt, 100_000)
        self.assertTrue(_verify_password("StrongCeoPass!2026", salt.hex(), digest_hex, 100_000))
        self.assertFalse(_verify_password("WrongPassword!", salt.hex(), digest_hex, 100_000))
        self.assertNotIn("StrongCeoPass", digest_hex)

    def test_auth_routes_disabled_by_default(self):
        app = FastAPI()
        app.include_router(build_local_auth_router(lambda: None))
        client = TestClient(app)
        with patch.dict(os.environ, {"AICOS_LOCAL_CEO_AUTH": "0"}, clear=False):
            self.assertEqual(client.get("/api/v1/auth/status").status_code, 404)
            self.assertEqual(client.post("/api/v1/auth/login", json={"password": "x"}).status_code, 404)
            self.assertEqual(client.post("/api/v1/auth/setup", json={"password": "x"}).status_code, 404)
