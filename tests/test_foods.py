"""
tests/test_foods.py
===================
Tests for food-item (menu) CRUD endpoints:

  Public
  ------
  GET /foods              – list, optional filter by restaurant_id

  Admin-only
  ----------
  POST   /admin/foods
  PUT    /admin/foods/{id}
  DELETE /admin/foods/{id}
"""

import pytest


# ── helpers ───────────────────────────────────────────────────────────────────
def _food_payload(restaurant_id: int) -> dict:
    return {
        "restaurant_id": restaurant_id,
        "name": "Paneer Tikka",
        "description": "Grilled cottage cheese",
        "price": 249.0,
        "is_available": True,
    }


# ─────────────────────────────────────────────────────────────────────────────
# GET /foods
# ─────────────────────────────────────────────────────────────────────────────

class TestListFoods:

    def test_empty_db_returns_empty_list(self, client):
        resp = client.get("/foods")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_food_item_appears_in_list(self, client, food_item):
        resp = client.get("/foods")
        assert resp.status_code == 200
        assert len(resp.json()) >= 1

    def test_schema_fields_present(self, client, food_item):
        resp = client.get("/foods")
        item = resp.json()[0]
        for field in ("id", "name", "price", "is_available", "restaurant_id"):
            assert field in item, f"Missing field: {field}"

    def test_filter_by_restaurant_id_returns_only_that_restaurant(
        self, client, food_item, restaurant
    ):
        resp = client.get("/foods", params={"restaurant_id": restaurant.id})
        assert resp.status_code == 200
        assert len(resp.json()) == 1
        assert resp.json()[0]["restaurant_id"] == restaurant.id

    def test_filter_by_wrong_restaurant_id_returns_empty(self, client, food_item):
        resp = client.get("/foods", params={"restaurant_id": 99999})
        assert resp.status_code == 200
        assert resp.json() == []

    def test_no_filter_returns_all_items(self, client, db, restaurant):
        from backend.models import FoodItem
        for i in range(3):
            db.add(FoodItem(
                restaurant_id=restaurant.id,
                name=f"Item {i}", price=100.0 + i, is_available=True,
            ))
        db.commit()
        resp = client.get("/foods")
        assert resp.status_code == 200
        assert len(resp.json()) == 3


# ─────────────────────────────────────────────────────────────────────────────
# POST /admin/foods
# ─────────────────────────────────────────────────────────────────────────────

class TestCreateFood:

    def test_admin_can_create_returns_201(self, client, admin_headers, restaurant):
        resp = client.post("/admin/foods", json=_food_payload(restaurant.id), headers=admin_headers)
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "Paneer Tikka"
        assert data["restaurant_id"] == restaurant.id
        assert isinstance(data["id"], int)

    def test_price_persisted_correctly(self, client, admin_headers, restaurant):
        resp = client.post("/admin/foods", json=_food_payload(restaurant.id), headers=admin_headers)
        assert resp.status_code == 201
        assert resp.json()["price"] == 249.0

    def test_default_is_available_is_true(self, client, admin_headers, restaurant):
        payload = {
            "restaurant_id": restaurant.id,
            "name": "Soup",
            "price": 99.0,
            # is_available omitted – defaults to True in schema
        }
        resp = client.post("/admin/foods", json=payload, headers=admin_headers)
        assert resp.status_code == 201
        assert resp.json()["is_available"] is True

    # ── RBAC errors ───────────────────────────────────────────────────────────

    def test_customer_gets_403(self, client, customer_headers, restaurant):
        resp = client.post("/admin/foods", json=_food_payload(restaurant.id), headers=customer_headers)
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, client, restaurant):
        resp = client.post("/admin/foods", json=_food_payload(restaurant.id))
        assert resp.status_code == 401

    # ── validation errors ─────────────────────────────────────────────────────

    def test_missing_price_returns_422(self, client, admin_headers, restaurant):
        payload = {"restaurant_id": restaurant.id, "name": "Soup"}
        resp = client.post("/admin/foods", json=payload, headers=admin_headers)
        assert resp.status_code == 422

    def test_missing_name_returns_422(self, client, admin_headers, restaurant):
        payload = {"restaurant_id": restaurant.id, "price": 99.0}
        resp = client.post("/admin/foods", json=payload, headers=admin_headers)
        assert resp.status_code == 422

    def test_missing_restaurant_id_returns_422(self, client, admin_headers):
        payload = {"name": "Soup", "price": 99.0}
        resp = client.post("/admin/foods", json=payload, headers=admin_headers)
        assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# PUT /admin/foods/{id}
# ─────────────────────────────────────────────────────────────────────────────

class TestUpdateFood:

    def test_admin_can_update_name_and_price(self, client, admin_headers, food_item):
        resp = client.put(
            f"/admin/foods/{food_item.id}",
            json={"name": "Deluxe Pizza", "price": 399.0},
            headers=admin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "Deluxe Pizza"
        assert resp.json()["price"] == 399.0

    def test_admin_can_toggle_availability(self, client, admin_headers, food_item):
        resp = client.put(
            f"/admin/foods/{food_item.id}",
            json={"is_available": False},
            headers=admin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["is_available"] is False

    def test_partial_update_preserves_other_fields(self, client, admin_headers, food_item):
        original_price = food_item.price
        resp = client.put(
            f"/admin/foods/{food_item.id}",
            json={"name": "New Name"},
            headers=admin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["price"] == original_price

    # ── RBAC errors ───────────────────────────────────────────────────────────

    def test_customer_gets_403(self, client, customer_headers, food_item):
        resp = client.put(
            f"/admin/foods/{food_item.id}",
            json={"price": 1.0},
            headers=customer_headers,
        )
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, client, food_item):
        resp = client.put(f"/admin/foods/{food_item.id}", json={"price": 1.0})
        assert resp.status_code == 401

    # ── not found ─────────────────────────────────────────────────────────────

    def test_nonexistent_id_returns_404(self, client, admin_headers):
        resp = client.put("/admin/foods/99999", json={"price": 10.0}, headers=admin_headers)
        assert resp.status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# DELETE /admin/foods/{id}
# ─────────────────────────────────────────────────────────────────────────────

class TestDeleteFood:

    def test_admin_can_delete_returns_200(self, client, admin_headers, food_item):
        resp = client.delete(f"/admin/foods/{food_item.id}", headers=admin_headers)
        assert resp.status_code == 200
        assert "deleted" in resp.json()["message"].lower()

    def test_deleted_item_absent_from_list(self, client, admin_headers, food_item):
        client.delete(f"/admin/foods/{food_item.id}", headers=admin_headers)
        resp = client.get("/foods")
        assert all(f["id"] != food_item.id for f in resp.json())

    # ── RBAC errors ───────────────────────────────────────────────────────────

    def test_customer_gets_403(self, client, customer_headers, food_item):
        resp = client.delete(f"/admin/foods/{food_item.id}", headers=customer_headers)
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, client, food_item):
        resp = client.delete(f"/admin/foods/{food_item.id}")
        assert resp.status_code == 401

    # ── not found ─────────────────────────────────────────────────────────────

    def test_nonexistent_id_returns_404(self, client, admin_headers):
        resp = client.delete("/admin/foods/99999", headers=admin_headers)
        assert resp.status_code == 404
