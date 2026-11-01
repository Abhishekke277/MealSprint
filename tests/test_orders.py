"""
tests/test_orders.py
====================
Tests for order lifecycle endpoints:

  POST   /orders              – place an order
  GET    /orders              – list the authenticated user's orders
  PUT    /orders/{id}/pay     – confirm / pay an order
  DELETE /orders/{id}         – cancel an order
"""

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _place_order(client, headers, restaurant_id, food_item_id, qty=1, address="1 Test St"):
    return client.post("/orders", json={
        "restaurant_id": restaurant_id,
        "delivery_address": address,
        "items": [{"food_item_id": food_item_id, "quantity": qty}],
    }, headers=headers)


def _make_user(db, email, role="customer"):
    """Create a user and return (user, jwt_headers)."""
    from backend.models import User
    from backend.security import hash_password, create_access_token
    u = User(
        full_name="Dynamic User",
        email=email,
        password_hash=hash_password("Pass@1234"),
        role=role,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    token = create_access_token({"sub": u.email, "role": u.role, "uid": u.id})
    return u, {"Authorization": f"Bearer {token}"}


# ─────────────────────────────────────────────────────────────────────────────
# POST /orders
# ─────────────────────────────────────────────────────────────────────────────

class TestCreateOrder:

    def test_returns_201_with_correct_structure(self, client, customer_headers, restaurant, food_item):
        resp = _place_order(client, customer_headers, restaurant.id, food_item.id)
        assert resp.status_code == 201
        data = resp.json()
        for field in ("id", "order_code", "status", "total_amount",
                      "delivery_address", "items", "created_at"):
            assert field in data, f"Missing field: {field}"

    def test_initial_status_is_pending(self, client, customer_headers, restaurant, food_item):
        resp = _place_order(client, customer_headers, restaurant.id, food_item.id)
        assert resp.status_code == 201
        assert resp.json()["status"] == "PENDING"

    def test_total_amount_computed_correctly(self, client, customer_headers, restaurant, food_item):
        resp = _place_order(client, customer_headers, restaurant.id, food_item.id, qty=3)
        assert resp.status_code == 201
        assert resp.json()["total_amount"] == round(food_item.price * 3, 2)

    def test_order_code_starts_with_hash(self, client, customer_headers, restaurant, food_item):
        resp = _place_order(client, customer_headers, restaurant.id, food_item.id)
        assert resp.status_code == 201
        assert resp.json()["order_code"].startswith("#")

    def test_each_order_gets_unique_order_code(self, client, customer_headers, restaurant, food_item):
        r1 = _place_order(client, customer_headers, restaurant.id, food_item.id)
        r2 = _place_order(client, customer_headers, restaurant.id, food_item.id)
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r1.json()["order_code"] != r2.json()["order_code"]

    def test_item_name_unit_price_quantity_in_response(self, client, customer_headers, restaurant, food_item):
        resp = _place_order(client, customer_headers, restaurant.id, food_item.id, qty=2)
        assert resp.status_code == 201
        item = resp.json()["items"][0]
        assert item["item_name"] == food_item.name
        assert item["unit_price"] == food_item.price
        assert item["quantity"] == 2
        assert item["total_price"] == round(food_item.price * 2, 2)

    def test_delivery_address_persisted(self, client, customer_headers, restaurant, food_item):
        address = "99 Delivery Road, Mumbai 400001"
        resp = _place_order(client, customer_headers, restaurant.id, food_item.id, address=address)
        assert resp.status_code == 201
        assert resp.json()["delivery_address"] == address

    def test_multi_item_order_sums_correctly(self, client, customer_headers, db, restaurant):
        from backend.models import FoodItem
        a = FoodItem(restaurant_id=restaurant.id, name="Soup",  price=120.0, is_available=True)
        b = FoodItem(restaurant_id=restaurant.id, name="Salad", price=80.0,  is_available=True)
        db.add_all([a, b])
        db.commit()
        db.refresh(a)
        db.refresh(b)

        resp = client.post("/orders", json={
            "restaurant_id": restaurant.id,
            "delivery_address": "5 Main St",
            "items": [
                {"food_item_id": a.id, "quantity": 2},
                {"food_item_id": b.id, "quantity": 3},
            ],
        }, headers=customer_headers)
        assert resp.status_code == 201
        assert resp.json()["total_amount"] == round(120.0 * 2 + 80.0 * 3, 2)
        assert len(resp.json()["items"]) == 2

    # ── auth errors ───────────────────────────────────────────────────────────

    def test_unauthenticated_returns_401(self, client, restaurant, food_item):
        resp = _place_order(client, {}, restaurant.id, food_item.id)
        assert resp.status_code == 401

    # ── business logic errors ─────────────────────────────────────────────────

    def test_empty_items_returns_400(self, client, customer_headers, restaurant):
        resp = client.post("/orders", json={
            "restaurant_id": restaurant.id,
            "delivery_address": "1 Test St",
            "items": [],
        }, headers=customer_headers)
        assert resp.status_code == 400
        assert "empty" in resp.json()["detail"].lower()

    def test_nonexistent_food_item_returns_404(self, client, customer_headers, restaurant):
        resp = client.post("/orders", json={
            "restaurant_id": restaurant.id,
            "delivery_address": "1 Test St",
            "items": [{"food_item_id": 99999, "quantity": 1}],
        }, headers=customer_headers)
        assert resp.status_code == 404

    # ── validation errors ─────────────────────────────────────────────────────

    def test_missing_delivery_address_returns_422(self, client, customer_headers, restaurant, food_item):
        resp = client.post("/orders", json={
            "restaurant_id": restaurant.id,
            "items": [{"food_item_id": food_item.id, "quantity": 1}],
        }, headers=customer_headers)
        assert resp.status_code == 422

    def test_missing_restaurant_id_returns_422(self, client, customer_headers, food_item):
        resp = client.post("/orders", json={
            "delivery_address": "1 Test St",
            "items": [{"food_item_id": food_item.id, "quantity": 1}],
        }, headers=customer_headers)
        assert resp.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# GET /orders
# ─────────────────────────────────────────────────────────────────────────────

class TestGetOrders:

    def test_returns_empty_list_when_no_orders(self, client, customer_headers):
        resp = client.get("/orders", headers=customer_headers)
        assert resp.status_code == 200
        assert resp.json() == []

    def test_returns_own_orders(self, client, customer_headers, restaurant, food_item):
        _place_order(client, customer_headers, restaurant.id, food_item.id)
        resp = client.get("/orders", headers=customer_headers)
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_multiple_orders_all_returned(self, client, customer_headers, restaurant, food_item):
        _place_order(client, customer_headers, restaurant.id, food_item.id)
        _place_order(client, customer_headers, restaurant.id, food_item.id)
        resp = client.get("/orders", headers=customer_headers)
        assert resp.status_code == 200
        assert len(resp.json()) == 2

    def test_user_cannot_see_another_users_orders(self, client, db, restaurant, food_item):
        """Data isolation: user B must see 0 orders even though user A placed one."""
        _, headers_a = _make_user(db, "user_a@iso.test")
        _, headers_b = _make_user(db, "user_b@iso.test")

        _place_order(client, headers_a, restaurant.id, food_item.id)

        resp_b = client.get("/orders", headers=headers_b)
        assert resp_b.status_code == 200
        assert resp_b.json() == []

        resp_a = client.get("/orders", headers=headers_a)
        assert len(resp_a.json()) == 1

    def test_order_response_has_required_fields(self, client, customer_headers, restaurant, food_item):
        _place_order(client, customer_headers, restaurant.id, food_item.id)
        order = client.get("/orders", headers=customer_headers).json()[0]
        for field in ("id", "order_code", "status", "total_amount",
                      "delivery_address", "items", "created_at"):
            assert field in order, f"Missing field: {field}"

    def test_unauthenticated_returns_401(self, client):
        resp = client.get("/orders")
        assert resp.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# PUT /orders/{id}/pay
# ─────────────────────────────────────────────────────────────────────────────

class TestPayOrder:

    def test_pay_own_order_sets_status_confirmed(self, client, customer_headers, restaurant, food_item):
        order_id = _place_order(client, customer_headers, restaurant.id, food_item.id).json()["id"]
        resp = client.put(f"/orders/{order_id}/pay", headers=customer_headers)
        assert resp.status_code == 200
        assert resp.json()["status"] == "CONFIRMED"

    def test_pay_reflects_in_order_list(self, client, customer_headers, restaurant, food_item):
        order_id = _place_order(client, customer_headers, restaurant.id, food_item.id).json()["id"]
        client.put(f"/orders/{order_id}/pay", headers=customer_headers)
        orders = client.get("/orders", headers=customer_headers).json()
        matched = next(o for o in orders if o["id"] == order_id)
        assert matched["status"] == "CONFIRMED"

    def test_cannot_pay_another_users_order(self, client, db, restaurant, food_item):
        _, headers_a = _make_user(db, "paya@test.com")
        _, headers_b = _make_user(db, "payb@test.com")
        order_id = _place_order(client, headers_a, restaurant.id, food_item.id).json()["id"]
        resp = client.put(f"/orders/{order_id}/pay", headers=headers_b)
        assert resp.status_code == 404   # looks like "not found" from user B's perspective

    def test_nonexistent_order_returns_404(self, client, customer_headers):
        resp = client.put("/orders/99999/pay", headers=customer_headers)
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self, client):
        resp = client.put("/orders/1/pay")
        assert resp.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# DELETE /orders/{id}  (cancel)
# ─────────────────────────────────────────────────────────────────────────────

class TestCancelOrder:

    def test_cancel_own_order_sets_status_cancelled(self, client, customer_headers, restaurant, food_item):
        order_id = _place_order(client, customer_headers, restaurant.id, food_item.id).json()["id"]
        resp = client.delete(f"/orders/{order_id}", headers=customer_headers)
        assert resp.status_code == 200
        assert resp.json()["status"] == "CANCELLED"

    def test_cancelled_status_persists_in_order_list(self, client, customer_headers, restaurant, food_item):
        order_id = _place_order(client, customer_headers, restaurant.id, food_item.id).json()["id"]
        client.delete(f"/orders/{order_id}", headers=customer_headers)
        orders = client.get("/orders", headers=customer_headers).json()
        matched = next(o for o in orders if o["id"] == order_id)
        assert matched["status"] == "CANCELLED"

    def test_cannot_cancel_another_users_order(self, client, db, restaurant, food_item):
        _, headers_a = _make_user(db, "cana@test.com")
        _, headers_b = _make_user(db, "canb@test.com")
        order_id = _place_order(client, headers_a, restaurant.id, food_item.id).json()["id"]
        resp = client.delete(f"/orders/{order_id}", headers=headers_b)
        assert resp.status_code == 404

    def test_nonexistent_order_returns_404(self, client, customer_headers):
        resp = client.delete("/orders/99999", headers=customer_headers)
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self, client):
        resp = client.delete("/orders/1")
        assert resp.status_code == 401
