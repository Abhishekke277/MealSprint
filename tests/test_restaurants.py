"""
tests/test_restaurants.py
=========================
Tests for restaurant CRUD endpoints:

  Public
  ------
  GET  /restaurants          – list with optional filters
  GET  /restaurants/{id}     – single restaurant

  Admin-only
  ----------
  POST   /admin/restaurants
  PUT    /admin/restaurants/{id}
  DELETE /admin/restaurants/{id}
"""

import pytest


# ── shared payload ────────────────────────────────────────────────────────────
_VALID_PAYLOAD = {
    "name": "Spice Garden",
    "cuisine_type": "Indian",
    "address": "42 MG Road",
    "city": "Bangalore",
    "latitude": 12.971,
    "longitude": 77.594,
    "rating": 4.3,
    "is_open": True,
}


# ─────────────────────────────────────────────────────────────────────────────
# GET /restaurants
# ─────────────────────────────────────────────────────────────────────────────

class TestListRestaurants:

    def test_empty_db_returns_empty_list(self, client):
        resp = client.get("/restaurants")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_seeded_restaurant_appears_in_list(self, client, restaurant):
        resp = client.get("/restaurants")
        assert resp.status_code == 200
        names = [r["name"] for r in resp.json()]
        assert restaurant.name in names

    def test_response_includes_food_items_array(self, client, restaurant):
        resp = client.get("/restaurants")
        assert resp.status_code == 200
        item = resp.json()[0]
        assert "food_items" in item
        assert isinstance(item["food_items"], list)

    def test_required_schema_fields_present(self, client, restaurant):
        resp = client.get("/restaurants")
        r = resp.json()[0]
        for field in ("id", "name", "cuisine_type", "address", "city",
                      "latitude", "longitude", "rating", "is_open"):
            assert field in r, f"Missing field: {field}"

    # ── filter: search ────────────────────────────────────────────────────────

    def test_search_by_name_match(self, client, restaurant):
        resp = client.get("/restaurants", params={"search": "Bistro"})
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_search_by_cuisine_match(self, client, restaurant):
        resp = client.get("/restaurants", params={"search": "Italian"})
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_search_no_match_returns_empty(self, client, restaurant):
        resp = client.get("/restaurants", params={"search": "ZZZNoMatch"})
        assert resp.status_code == 200
        assert resp.json() == []

    # ── filter: city ──────────────────────────────────────────────────────────

    def test_filter_by_city_match(self, client, restaurant):
        resp = client.get("/restaurants", params={"city": "Mumbai"})
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_filter_by_city_no_match(self, client, restaurant):
        resp = client.get("/restaurants", params={"city": "Timbuktu"})
        assert resp.status_code == 200
        assert resp.json() == []

    # ── filter: cuisine ───────────────────────────────────────────────────────

    def test_filter_by_cuisine_match(self, client, restaurant):
        resp = client.get("/restaurants", params={"cuisine": "Italian"})
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_filter_by_cuisine_no_match(self, client, restaurant):
        resp = client.get("/restaurants", params={"cuisine": "Mexican"})
        assert resp.status_code == 200
        assert resp.json() == []

    # ── filter: open_only ─────────────────────────────────────────────────────

    def test_open_only_excludes_closed(self, client, db):
        from backend.models import Restaurant
        closed = Restaurant(
            name="Closed Diner", cuisine_type="Chinese",
            address="5 St", city="Delhi",
            latitude=28.6, longitude=77.2, rating=3.0, is_open=False,
        )
        db.add(closed)
        db.commit()
        resp = client.get("/restaurants", params={"open_only": True})
        assert resp.status_code == 200
        assert all(r["is_open"] for r in resp.json())

    def test_open_only_false_includes_all(self, client, db):
        from backend.models import Restaurant
        closed = Restaurant(
            name="Closed Diner", cuisine_type="Chinese",
            address="5 St", city="Delhi",
            latitude=28.6, longitude=77.2, rating=3.0, is_open=False,
        )
        db.add(closed)
        db.commit()
        resp = client.get("/restaurants", params={"open_only": False})
        assert resp.status_code == 200
        assert len(resp.json()) == 1   # only the one we seeded (no restaurant fixture here)


# ─────────────────────────────────────────────────────────────────────────────
# GET /restaurants/{id}
# ─────────────────────────────────────────────────────────────────────────────

class TestGetRestaurantById:

    def test_returns_correct_restaurant(self, client, restaurant):
        resp = client.get(f"/restaurants/{restaurant.id}")
        assert resp.status_code == 200
        assert resp.json()["id"] == restaurant.id
        assert resp.json()["name"] == restaurant.name

    def test_includes_food_items_list(self, client, restaurant, food_item):
        resp = client.get(f"/restaurants/{restaurant.id}")
        assert resp.status_code == 200
        items = resp.json()["food_items"]
        assert len(items) == 1
        assert items[0]["name"] == food_item.name

    def test_nonexistent_id_returns_404(self, client):
        resp = client.get("/restaurants/99999")
        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()


# ─────────────────────────────────────────────────────────────────────────────
# POST /admin/restaurants
# ─────────────────────────────────────────────────────────────────────────────

class TestCreateRestaurant:

    def test_admin_can_create_returns_201(self, client, admin_headers):
        resp = client.post("/admin/restaurants", json=_VALID_PAYLOAD, headers=admin_headers)
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == _VALID_PAYLOAD["name"]
        assert isinstance(data["id"], int)

    def test_created_restaurant_appears_in_list(self, client, admin_headers):
        client.post("/admin/restaurants", json=_VALID_PAYLOAD, headers=admin_headers)
        resp = client.get("/restaurants")
        names = [r["name"] for r in resp.json()]
        assert _VALID_PAYLOAD["name"] in names

    # ── RBAC errors ───────────────────────────────────────────────────────────

    def test_customer_gets_403(self, client, customer_headers):
        resp = client.post("/admin/restaurants", json=_VALID_PAYLOAD, headers=customer_headers)
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, client):
        resp = client.post("/admin/restaurants", json=_VALID_PAYLOAD)
        assert resp.status_code == 401

    # ── validation errors ─────────────────────────────────────────────────────

    def test_missing_name_returns_422(self, client, admin_headers):
        payload = {k: v for k, v in _VALID_PAYLOAD.items() if k != "name"}
        resp = client.post("/admin/restaurants", json=payload, headers=admin_headers)
        assert resp.status_code == 422

    def test_missing_cuisine_type_returns_422(self, client, admin_headers):
        payload = {k: v for k, v in _VALID_PAYLOAD.items() if k != "cuisine_type"}
        resp = client.post("/admin/restaurants", json=payload, headers=admin_headers)
        assert resp.status_code == 422

    def test_missing_city_returns_422(self, client, admin_headers):
        payload = {k: v for k, v in _VALID_PAYLOAD.items() if k != "city"}
        resp = client.post("/admin/restaurants", json=payload, headers=admin_headers)
        assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# PUT /admin/restaurants/{id}
# ─────────────────────────────────────────────────────────────────────────────

class TestUpdateRestaurant:

    def test_admin_can_update_name(self, client, admin_headers, restaurant):
        resp = client.put(
            f"/admin/restaurants/{restaurant.id}",
            json={"name": "Updated Bistro"},
            headers=admin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "Updated Bistro"

    def test_admin_can_toggle_is_open(self, client, admin_headers, restaurant):
        resp = client.put(
            f"/admin/restaurants/{restaurant.id}",
            json={"is_open": False},
            headers=admin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["is_open"] is False

    def test_partial_update_preserves_other_fields(self, client, admin_headers, restaurant):
        original_city = restaurant.city
        resp = client.put(
            f"/admin/restaurants/{restaurant.id}",
            json={"name": "New Name"},
            headers=admin_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["city"] == original_city

    # ── RBAC errors ───────────────────────────────────────────────────────────

    def test_customer_gets_403(self, client, customer_headers, restaurant):
        resp = client.put(
            f"/admin/restaurants/{restaurant.id}",
            json={"name": "Hacked"},
            headers=customer_headers,
        )
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, client, restaurant):
        resp = client.put(f"/admin/restaurants/{restaurant.id}", json={"name": "X"})
        assert resp.status_code == 401

    # ── not found ─────────────────────────────────────────────────────────────

    def test_nonexistent_id_returns_404(self, client, admin_headers):
        resp = client.put("/admin/restaurants/99999", json={"name": "Ghost"}, headers=admin_headers)
        assert resp.status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# DELETE /admin/restaurants/{id}
# ─────────────────────────────────────────────────────────────────────────────

class TestDeleteRestaurant:

    def test_admin_can_delete_returns_200(self, client, admin_headers, restaurant):
        resp = client.delete(f"/admin/restaurants/{restaurant.id}", headers=admin_headers)
        assert resp.status_code == 200
        assert "deleted" in resp.json()["message"].lower()

    def test_deleted_restaurant_no_longer_accessible(self, client, admin_headers, restaurant):
        client.delete(f"/admin/restaurants/{restaurant.id}", headers=admin_headers)
        resp = client.get(f"/restaurants/{restaurant.id}")
        assert resp.status_code == 404

    def test_deleted_restaurant_absent_from_list(self, client, admin_headers, restaurant):
        client.delete(f"/admin/restaurants/{restaurant.id}", headers=admin_headers)
        resp = client.get("/restaurants")
        assert all(r["id"] != restaurant.id for r in resp.json())

    # ── RBAC errors ───────────────────────────────────────────────────────────

    def test_customer_gets_403(self, client, customer_headers, restaurant):
        resp = client.delete(f"/admin/restaurants/{restaurant.id}", headers=customer_headers)
        assert resp.status_code == 403

    def test_unauthenticated_gets_401(self, client, restaurant):
        resp = client.delete(f"/admin/restaurants/{restaurant.id}")
        assert resp.status_code == 401

    # ── not found ─────────────────────────────────────────────────────────────

    def test_nonexistent_id_returns_404(self, client, admin_headers):
        resp = client.delete("/admin/restaurants/99999", headers=admin_headers)
        assert resp.status_code == 404
