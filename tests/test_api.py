"""
tests/test_api.py
------------------
Integration tests for all REST API endpoints.
Tests the full HTTP layer from request to response.
"""

from __future__ import annotations

import pytest


class TestHealthEndpoint:
    def test_health_check(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] in ("healthy", "degraded")
        assert "database" in data


class TestUserAPI:
    def test_create_user(self, client):
        resp = client.post(
            "/api/users",
            json={"name": "John Doe", "email": "john@example.com"},
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["success"] is True
        assert data["data"]["email"] == "john@example.com"

    def test_create_user_duplicate_email(self, client):
        client.post("/api/users", json={"name": "A", "email": "dup@example.com"})
        resp = client.post("/api/users", json={"name": "B", "email": "dup@example.com"})
        assert resp.status_code == 409

    def test_create_user_invalid_email(self, client):
        resp = client.post(
            "/api/users", json={"name": "X", "email": "not-an-email"}
        )
        assert resp.status_code == 422

    def test_get_user_not_found(self, client):
        resp = client.get("/api/users/nonexistent-id")
        assert resp.status_code == 404

    def test_get_user_balance(self, client, sample_user):
        resp = client.get(f"/api/users/{sample_user.id}/balance")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "withdrawable_balance" in data["data"]
        assert "net_withdrawable" in data["data"]

    def test_list_users(self, client, sample_user):
        resp = client.get("/api/users")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["success"] is True
        assert isinstance(data["data"], list)


class TestBrandAPI:
    def test_create_brand(self, client):
        resp = client.post(
            "/api/brands",
            json={"name": "SuperBrand", "description": "A test brand"},
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["data"]["name"] == "SuperBrand"

    def test_create_brand_duplicate(self, client):
        client.post("/api/brands", json={"name": "UniqueBrand"})
        resp = client.post("/api/brands", json={"name": "UniqueBrand"})
        assert resp.status_code == 409

    def test_list_brands(self, client, sample_brand):
        resp = client.get("/api/brands")
        assert resp.status_code == 200


class TestSaleAPI:
    def test_create_sale(self, client, sample_user, sample_brand):
        resp = client.post(
            "/api/sales",
            json={
                "user_id": sample_user.id,
                "brand_id": sample_brand.id,
                "earning": 100.0,
                "reference_id": "API-TEST-001",
            },
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["data"]["status"] == "pending"
        assert data["data"]["advance_paid"] is False

    def test_create_sale_missing_fields(self, client):
        resp = client.post("/api/sales", json={"earning": 100.0})
        assert resp.status_code == 422

    def test_create_sale_negative_earning(self, client, sample_user, sample_brand):
        resp = client.post(
            "/api/sales",
            json={
                "user_id": sample_user.id,
                "brand_id": sample_brand.id,
                "earning": -10.0,
            },
        )
        assert resp.status_code == 422

    def test_get_sale(self, client, sample_sale):
        resp = client.get(f"/api/sales/{sample_sale.id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["data"]["id"] == sample_sale.id

    def test_list_sales(self, client, sample_sale):
        resp = client.get("/api/sales")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "pagination" in data["meta"]

    def test_update_sale_status_approved(self, client, sample_sale):
        resp = client.put(
            f"/api/sales/{sample_sale.id}/status",
            json={"status": "approved"},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["data"]["action"] == "approved"

    def test_update_sale_status_rejected(self, client, sample_sale):
        resp = client.put(
            f"/api/sales/{sample_sale.id}/status",
            json={"status": "rejected"},
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["data"]["action"] == "rejected"

    def test_update_sale_status_invalid(self, client, sample_sale):
        resp = client.put(
            f"/api/sales/{sample_sale.id}/status",
            json={"status": "pending"},
        )
        assert resp.status_code == 422

    def test_double_reconciliation_returns_409(self, client, sample_sale):
        client.put(f"/api/sales/{sample_sale.id}/status", json={"status": "approved"})
        resp = client.put(
            f"/api/sales/{sample_sale.id}/status", json={"status": "rejected"}
        )
        assert resp.status_code == 409


class TestPayoutAPI:
    def test_advance_payout_batch(self, client, sample_sale):
        resp = client.post("/api/payouts/advance")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "processed" in data["data"]
        assert "skipped" in data["data"]

    def test_advance_payout_idempotent(self, client, sample_sale):
        first = client.post("/api/payouts/advance").get_json()
        second = client.post("/api/payouts/advance").get_json()
        assert first["data"]["processed"] == 1
        # Second run: advance_paid=True means no eligible sales returned
        assert second["data"]["processed"] == 0
        assert second["data"]["failed"] == 0

    def test_get_payouts(self, client, sample_sale):
        client.post("/api/payouts/advance")
        resp = client.get("/api/payouts")
        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["data"]) >= 1

    def test_update_payout_status_failed(self, client, sample_sale, sample_user):
        client.post("/api/payouts/advance")
        resp = client.get("/api/payouts")
        payout = resp.get_json()["data"][0]

        fail_resp = client.put(
            f"/api/payouts/{payout['id']}/status",
            json={"status": "failed", "failure_reason": "Gateway timeout"},
        )
        assert fail_resp.status_code == 200


class TestWithdrawalAPI:
    def test_create_withdrawal(self, client, sample_user_with_balance):
        resp = client.post(
            "/api/withdrawals",
            json={"user_id": sample_user_with_balance.id, "amount": 100.0},
        )
        assert resp.status_code == 201
        data = resp.get_json()
        assert data["data"]["amount"] == 100.0

    def test_withdrawal_insufficient_balance(self, client, sample_user):
        resp = client.post(
            "/api/withdrawals",
            json={"user_id": sample_user.id, "amount": 9999.0},
        )
        assert resp.status_code == 422

    def test_withdrawal_invalid_amount(self, client, sample_user_with_balance):
        resp = client.post(
            "/api/withdrawals",
            json={"user_id": sample_user_with_balance.id, "amount": -50.0},
        )
        assert resp.status_code == 422

    def test_update_withdrawal_to_success(self, client, sample_user_with_balance):
        w_resp = client.post(
            "/api/withdrawals",
            json={"user_id": sample_user_with_balance.id, "amount": 50.0},
        )
        wid = w_resp.get_json()["data"]["id"]

        # Directly to success (valid with updated state machine)
        resp = client.put(f"/api/withdrawals/{wid}/status", json={"status": "success"})
        assert resp.status_code == 200

    def test_withdrawal_failure_restores_balance(self, client, sample_user_with_balance):
        w_resp = client.post(
            "/api/withdrawals",
            json={"user_id": sample_user_with_balance.id, "amount": 200.0},
        )
        wid = w_resp.get_json()["data"]["id"]

        client.put(f"/api/withdrawals/{wid}/status", json={"status": "failed"})

        bal_resp = client.get(f"/api/users/{sample_user_with_balance.id}/balance")
        balance = bal_resp.get_json()["data"]["withdrawable_balance"]
        assert balance == 500.0


class TestAuditAPI:
    def test_get_audit_logs(self, client, sample_sale):
        client.post("/api/payouts/advance")
        resp = client.get("/api/audit")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data["data"], list)

    def test_get_audit_logs_filtered(self, client, sample_sale):
        client.post("/api/payouts/advance")
        resp = client.get("/api/audit?entity_type=payout")
        assert resp.status_code == 200
