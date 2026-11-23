from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.auth import router as auth_router
from app.config import settings
from app.database import get_db
from app.routers.orders import router as orders_router
from app.routers.payments import router as payments_router
from app.routers.users import router as users_router

app = FastAPI(title="Goldin Cooks Pizza")

# Stores the login in a signed cookie.
# https_only=False is for local development only; set it to True in production.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    same_site="lax",
    https_only=False,
    max_age=14 * 24 * 3600,
)

app.include_router(auth_router)
app.include_router(orders_router)
app.include_router(payments_router)
app.include_router(users_router)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    """Answers 'ok' only if the app can talk to the database."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}