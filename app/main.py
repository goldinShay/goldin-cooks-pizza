from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.auth import router as auth_router
from app.config import settings
from app.database import get_db
from app.routers.account_pages import router as account_pages_router
from app.routers.admin_pages import router as admin_pages_router
from app.routers.kitchen import router as kitchen_router
from app.routers.menu import router as menu_router
from app.routers.order_pages import router as order_pages_router
from app.routers.orders import router as orders_router
from app.routers.prices import router as prices_router
from app.routers.shop import router as shop_router
from app.routers.pages import router as pages_router
from app.routers.payments import router as payments_router
from app.routers.users import router as users_router
from app.templating import STATIC_DIR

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

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

app.include_router(pages_router)    # the web pages
app.include_router(order_pages_router)
app.include_router(kitchen_router)
app.include_router(account_pages_router)
app.include_router(admin_pages_router)
app.include_router(auth_router)     # JSON API from here on
app.include_router(menu_router)
app.include_router(prices_router)
app.include_router(shop_router)
app.include_router(orders_router)
app.include_router(payments_router)
app.include_router(users_router)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    """Answers 'ok' only if the app can talk to the database."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}