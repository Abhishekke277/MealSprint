"""
tests/test_auth.py
==================
Tests for authentication endpoints:
  POST /auth/register
  POST /auth/login
  GET  /auth/me
"""

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# POST /auth/register
# ─────────────────────────────────────────────────────────────────────────────

class TestRegister:

    # ── happy paths ──────────────────────────────────────────────────────────

    def test_register_customer_returns_201_and_token(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Alice",
            "email": "alice@example.com",
            "password": "Pass@1234",
            "role": "customer",
        })
        assert resp.status_code == 201
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["user"]["email"] == "alice@example.com"
        assert data["user"]["role"] == "customer"
        assert isinstance(data["user"]["id"], int)

    def test_register_admin_returns_201(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Bob Admin",
            "email": "bob@example.com",
            "password": "Admin@5678",
            "role": "admin",
        })
        assert resp.status_code == 201
        assert resp.json()["user"]["role"] == "admin"

    def test_register_omitting_role_defaults_to_customer(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Charlie",
            "email": "charlie@example.com",
            "password": "Pass@1234",
        })
        assert resp.status_code == 201
        assert resp.json()["user"]["role"] == "customer"

    def test_register_user_id_is_positive_integer(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Dana",
            "email": "dana@example.com",
            "password": "Pass@1234",
        })
        assert resp.status_code == 201
        assert resp.json()["user"]["id"] > 0

    # ── validation errors (422) ───────────────────────────────────────────────

    def test_register_duplicate_email_returns_400(self, client):
        payload = {
            "full_name": "Eve",
            "email": "eve@example.com",
            "password": "Pass@1234",
            "role": "customer",
        }
        client.post("/auth/register", json=payload)       # first — succeeds
        resp = client.post("/auth/register", json=payload)  # duplicate
        assert resp.status_code == 400
        assert "already registered" in resp.json()["detail"].lower()

    def test_register_invalid_email_returns_422(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Frank",
            "email": "not-an-email",
            "password": "Pass@1234",
        })
        assert resp.status_code == 422

    def test_register_password_too_short_returns_422(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Grace",
            "email": "grace@example.com",
            "password": "abc",           # min_length=6 in schema
        })
        assert resp.status_code == 422

    def test_register_missing_full_name_returns_422(self, client):
        resp = client.post("/auth/register", json={
            "email": "henry@example.com",
            "password": "Pass@1234",
        })
        assert resp.status_code == 422

    def test_register_missing_email_returns_422(self, client):
        resp = client.post("/auth/register", json={
            "full_name": "Ivan",
            "password": "Pass@1234",
        })
        assert resp.status_code == 422

    def test_register_empty_body_returns_422(self, client):
        resp = client.post("/auth/register", json={})
        assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# POST /auth/login
# ─────────────────────────────────────────────────────────────────────────────

class TestLogin:

    def _register(self, client, email="user@test.com", password="Pass@1234", role="customer"):
        client.post("/auth/register", json={
            "full_name": "Test User",
            "email": email,
            "password": password,
            "role": role,
        })

    # ── happy paths ──────────────────────────────────────────────────────────

    def test_login_valid_credentials_returns_200_and_token(self, client):
        self._register(client)
        resp = client.post("/auth/login", json={
            "email": "user@test.com",
            "password": "Pass@1234",
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["user"]["email"] == "user@test.com"

    def test_login_returns_correct_role(self, client):
        self._register(client, email="admin2@test.com", password="Admin@5678", role="admin")
        resp = client.post("/auth/login", json={
            "email": "admin2@test.com",
            "password": "Admin@5678",
        })
        assert resp.status_code == 200
        assert resp.json()["user"]["role"] == "admin"

    def test_login_token_is_non_empty_string(self, client):
        self._register(client)
        resp = client.post("/auth/login", json={
            "email": "user@test.com",
            "password": "Pass@1234",
        })
        assert isinstance(resp.json()["access_token"], str)
        assert len(resp.json()["access_token"]) > 20

    # ── auth errors (401) ────────────────────────────────────────────────────

    def test_login_wrong_password_returns_401(self, client):
        self._register(client)
        resp = client.post("/auth/login", json={
            "email": "user@test.com",
            "password": "WrongPass!",
        })
        assert resp.status_code == 401
        assert "invalid" in resp.json()["detail"].lower()

    def test_login_nonexistent_email_returns_401(self, client):
        resp = client.post("/auth/login", json={
            "email": "nobody@example.com",
            "password": "Pass@1234",
        })
        assert resp.status_code == 401

    # ── validation errors (422) ───────────────────────────────────────────────

    def test_login_malformed_email_returns_422(self, client):
        resp = client.post("/auth/login", json={
            "email": "bad-email",
            "password": "Pass@1234",
        })
        assert resp.status_code == 422

    def test_login_missing_password_returns_422(self, client):
        resp = client.post("/auth/login", json={"email": "user@test.com"})
        assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# GET /auth/me
# ─────────────────────────────────────────────────────────────────────────────

class TestGetMe:

    def test_get_me_returns_own_profile(self, client, customer_headers, customer):
        resp = client.get("/auth/me", headers=customer_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == customer.email
        assert data["role"] == "customer"
        assert data["id"] == customer.id

    def test_get_me_admin_returns_admin_role(self, client, admin_headers, admin):
        resp = client.get("/auth/me", headers=admin_headers)
        assert resp.status_code == 200
        assert resp.json()["role"] == "admin"

    def test_get_me_no_token_returns_401(self, client):
        resp = client.get("/auth/me")
        assert resp.status_code == 401

    def test_get_me_invalid_token_returns_401(self, client):
        resp = client.get("/auth/me", headers={"Authorization": "Bearer garbage.token.here"})
        assert resp.status_code == 401

    def test_get_me_malformed_header_returns_401(self, client):
        resp = client.get("/auth/me", headers={"Authorization": "NotBearer sometoken"})
        assert resp.status_code == 401
