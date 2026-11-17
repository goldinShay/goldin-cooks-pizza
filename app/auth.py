import secrets
import uuid

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import User
from app.schemas.user import UserRead

router = APIRouter(prefix="/auth", tags=["auth"])

oauth = OAuth()
oauth.register(
    name="google",
    client_id=settings.google_client_id,
    client_secret=settings.google_client_secret,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email profile"},
)


def _new_customer_number(db: Session) -> str:
    """Make a unique, readable customer number such as GC-4F9A2B."""
    while True:
        number = "GC-" + secrets.token_hex(3).upper()
        if not db.query(User).filter(User.customer_number == number).first():
            return number


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency: returns the logged-in user, or answers 401."""
    raw_id = request.session.get("user_id")
    if not raw_id:
        raise HTTPException(status_code=401, detail="Not logged in")
    try:
        user_id = uuid.UUID(raw_id)
    except ValueError:
        raise HTTPException(status_code=401, detail="Not logged in")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not logged in")
    return user


@router.get("/login")
async def login(request: Request):
    redirect_uri = str(request.url_for("auth_callback"))
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/callback", name="auth_callback")
async def callback(request: Request, db: Session = Depends(get_db)):
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError:
        raise HTTPException(status_code=400, detail="Google login failed")

    info = token.get("userinfo")
    if not info or not info.get("email") or not info.get("email_verified"):
        raise HTTPException(status_code=400, detail="Google account has no verified email")

    # 1. Known Google account?
    user = db.query(User).filter(User.google_id == info["sub"]).first()

    # 2. Same email already in our database? Link it to this Google account.
    if user is None:
        user = db.query(User).filter(User.email == info["email"]).first()
        if user is not None:
            user.google_id = info["sub"]

    # 3. Brand new customer: create the account.
    if user is None:
        user = User(
            customer_number=_new_customer_number(db),
            google_id=info["sub"],
            email=info["email"],
            first_name=info.get("given_name") or info["email"].split("@")[0],
            last_name=info.get("family_name") or "-",
        )
        db.add(user)

    db.commit()
    db.refresh(user)

    request.session["user_id"] = str(user.id)
    return RedirectResponse(url="/auth/me")


@router.get("/me", response_model=UserRead)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"status": "logged out"}