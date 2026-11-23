import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401  (registers all tables)
from app.auth import get_current_user
from app.config import settings
from app.database import Base, get_db
from app.enums.role_enum import RoleEnum
from app.main import app
from app.models.price import Price
from app.models.user import User
from app.routers.pages import get_optional_user
from app.seed_prices import VAT_LOW, wanted_rows


@pytest.fixture(scope="session")
def engine():
    """A separate TEST database: the name of your real one + '_test'."""
    dev_url = make_url(settings.database_url)
    test_url = dev_url.set(database=f"{dev_url.database}_test")
    assert test_url.database.endswith("_test")  # never touch the real database
    eng = create_engine(test_url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    """Empty tables plus the standard prices, fresh for every test."""
    session = sessionmaker(bind=engine)()
    for table in reversed(Base.metadata.sorted_tables):
        session.execute(table.delete())
    for kind, code, price in wanted_rows():
        session.add(Price(kind=kind, code=code, price=price, vat_rate=VAT_LOW))
    session.commit()
    yield session
    session.close()


def _make_user(db, role, name):
    user = User(
        customer_number=f"T-{uuid.uuid4().hex[:6].upper()}",
        email=f"{name}@test.example",
        first_name=name.title(),
        last_name="Tester",
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture()
def alice(db):
    return _make_user(db, RoleEnum.USER, "alice")


@pytest.fixture()
def bob(db):
    return _make_user(db, RoleEnum.USER, "bob")


@pytest.fixture()
def worker(db):
    return _make_user(db, RoleEnum.WORKER, "worker")


@pytest.fixture()
def admin(db):
    return _make_user(db, RoleEnum.ADMIN, "admin")


@pytest.fixture()
def api(engine, db):
    """api(user) gives a client that acts as that user. api(None) = not logged in."""

    def override_get_db():
        session = sessionmaker(bind=engine)()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    def act_as(user):
        if user is None:
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(get_optional_user, None)
        else:
            user_id = user.id

            def fake_current_user(session: Session = Depends(get_db)):
                return session.get(User, user_id)

            # The JSON API and the web pages look the user up in different ways
            app.dependency_overrides[get_current_user] = fake_current_user
            app.dependency_overrides[get_optional_user] = fake_current_user
        return client

    yield act_as
    app.dependency_overrides.clear()