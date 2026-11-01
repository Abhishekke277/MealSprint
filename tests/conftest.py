"""
tests/conftest.py
=================
Shared pytest fixtures for the MealSprint test suite.

Key design decisions
---------------------
1.  FAST PASSWORD HASHING
    Argon2 (used by pwdlib in backend/security.py) is intentionally slow —
    ~1-2 s per hash.  We monkey-patch `backend.security.pwd_context` with a
    fast SHA-256 stub *before* any app code is imported so every test runs in
    milliseconds instead of minutes.  No application file is modified.

2.  ISOLATED SQLite DATABASE
    A single in-memory SQLite engine using SQLAlchemy's StaticPool keeps one
    persistent connection alive for the full test session, preventing the
    "cannot operate on a closed database" error that appears with the default
    pool.  The real TiDB/MySQL production database is never touched.

3.  DEPENDENCY OVERRIDE
    FastAPI's `app.dependency_overrides[get_db]` replaces the real `get_db`
    generator with one that yields from our SQLite session.  The production
    engine inside `backend.database` is also swapped so the lifespan
    `create_all` call hits SQLite too.

4.  FRESH SCHEMA PER TEST
    An autouse fixture drops and recreates all tables before every single test
    function, giving each test a completely clean slate.
"""

import hashlib
import sys

# ─────────────────────────────────────────────────────────────────────────────
# 1. Fast password stub  (patch BEFORE any backend import)
# ─────────────────────────────────────────────────────────────────────────────
_HASH_PREFIX = "sha256test$"


class _FastPasswordHash:
    """SHA-256 stand-in for pwdlib.PasswordHash(Argon2).  Test-only."""

    def hash(self, password: str) -> str:
        digest = hashlib.sha256(password.encode()).hexdigest()
        return f"{_HASH_PREFIX}{digest}"

    def verify(self, plain: str, hashed: str) -> bool:
        if not isinstance(hashed, str) or not hashed.startswith(_HASH_PREFIX):
            return False
        return hashed == self.hash(plain)


# Patch the module whether it has already been imported or not.
if "backend.security" in sys.modules:
    sys.modules["backend.security"].pwd_context = _FastPasswordHash()

import backend.security as _sec_mod          # noqa: E402  (intentional early import)
_sec_mod.pwd_context = _FastPasswordHash()

# ─────────────────────────────────────────────────────────────────────────────
# 2. Test engine (SQLite in-memory, StaticPool)
# ─────────────────────────────────────────────────────────────────────────────
import pytest                                 # noqa: E402
from sqlalchemy import create_engine, StaticPool
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from backend.database import Base, get_db    # imports after patch
import backend.database as _db_mod

_TEST_ENGINE = create_engine(
    "sqlite://",                              # pure in-memory
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,                     # single persistent connection
)
_TestSession = sessionmaker(autocommit=False, autoflush=False, bind=_TEST_ENGINE)

# Redirect the module-level engine so lifespan's create_all uses SQLite.
_db_mod.engine = _TEST_ENGINE
_db_mod.SessionLocal = _TestSession


# ─────────────────────────────────────────────────────────────────────────────
# 3. Override get_db + import app (after engine swap)
# ─────────────────────────────────────────────────────────────────────────────
def _override_get_db():
    db = _TestSession()
    try:
        yield db
    finally:
        db.close()


from backend.main import app                 # noqa: E402  (must be after engine swap)

app.dependency_overrides[get_db] = _override_get_db

# Convenience imports used by every test file.
from backend.models import User, Restaurant, FoodItem   # noqa: E402
from backend.security import hash_password, create_access_token  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# 4. Schema lifecycle  (fresh tables for every test)
# ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def _reset_schema():
    """Drop and recreate all tables before every test — zero shared state."""
    Base.metadata.drop_all(bind=_TEST_ENGINE)
    Base.metadata.create_all(bind=_TEST_ENGINE)
    yield
    Base.metadata.drop_all(bind=_TEST_ENGINE)


# ─────────────────────────────────────────────────────────────────────────────
# 5. Core fixtures
# ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture() # pytest.fixture() decorator makes this function a fixture (ficture mean a reusable component)
def client():
    """FastAPI TestClient — no real HTTP, no real DB."""
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


@pytest.fixture()
def db():
    """Raw SQLAlchemy session for direct DB setup / inspection."""
    session = _TestSession()
    try:
        yield session
    finally:
        session.close()


# ─────────────────────────────────────────────────────────────────────────────
# 6. User / auth fixtures
# ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture()
def customer(db):
    """Persisted customer user."""
    u = User(
        full_name="Test Customer",
        email="customer@mealsprint.test",
        password_hash=hash_password("Cust@1234"),
        role="customer",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def admin(db):
    """Persisted admin user."""
    u = User(
        full_name="Test Admin",
        email="admin@mealsprint.test",
        password_hash=hash_password("Admin@1234"),
        role="admin",
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def customer_headers(customer):
    """Authorization headers for a regular customer."""
    token = create_access_token(
        {"sub": customer.email, "role": customer.role, "uid": customer.id}
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def admin_headers(admin):
    """Authorization headers for an admin user."""
    token = create_access_token(
        {"sub": admin.email, "role": admin.role, "uid": admin.id}
    )
    return {"Authorization": f"Bearer {token}"}


# ─────────────────────────────────────────────────────────────────────────────
# 7. Domain data fixtures
# ─────────────────────────────────────────────────────────────────────────────
@pytest.fixture()
def restaurant(db):
    """A persisted restaurant."""
    r = Restaurant(
        name="Test Bistro",
        cuisine_type="Italian",
        address="1 Test Street",
        city="Mumbai",
        latitude=19.076,
        longitude=72.877,
        rating=4.5,
        is_open=True,
    )
    db.add(r)
    db.commit()
    db.refresh(r)
    return r


@pytest.fixture()
def food_item(db, restaurant):
    """A persisted food item linked to `restaurant`."""
    f = FoodItem(
        restaurant_id=restaurant.id,
        name="Margherita Pizza",
        description="Classic tomato & mozzarella",
        price=299.0,
        is_available=True,
    )
    db.add(f)
    db.commit()
    db.refresh(f)
    return f
