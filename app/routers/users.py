from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.user import UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])

# These two columns may never be empty in the database
REQUIRED_NAMES = ("first_name", "last_name")


@router.get("/me", response_model=UserRead)
def read_my_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserRead)
def update_my_profile(
        payload: UserUpdate,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
):
    # Only the fields the client actually sent
    changes = payload.model_dump(exclude_unset=True)

    for field in REQUIRED_NAMES:
        if field in changes and not (changes[field] or "").strip():
            raise HTTPException(status_code=400, detail=f"{field} cannot be empty")

    for field, value in changes.items():
        if isinstance(value, str):
            value = value.strip() or None  # empty text means "no value"
        setattr(current_user, field, value)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That username is already taken")

    db.refresh(current_user)
    return current_user