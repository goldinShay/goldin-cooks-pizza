from typing import List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.enums.role_enum import RoleEnum
from app.models.order import Order
from app.models.role_change_log import RoleChangeLog
from app.models.user import User

# These two columns may never be empty in the database
REQUIRED_NAMES = ("first_name", "last_name")


def update_profile(db: Session, user: User, changes: dict) -> User:
    """Applies profile changes (JSON API and the profile page both use this)."""
    for field in REQUIRED_NAMES:
        if field in changes and not (changes[field] or "").strip():
            label = field.replace("_", " ")
            raise HTTPException(status_code=400, detail=f"Your {label} cannot be empty")

    for field, value in changes.items():
        if isinstance(value, str):
            value = value.strip() or None  # empty text means "no value"
        setattr(user, field, value)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="That username is already taken")

    db.refresh(user)
    return user


def find_people(db: Session, q: Optional[str] = None, limit: int = 100) -> List[Tuple[User, int]]:
    """Users with their number of orders. Staff first, then alphabetical."""
    query = (
        db.query(User, func.count(Order.id))
        .outerjoin(Order, Order.user_id == User.id)
        .group_by(User.id)
    )

    q = (q or "").strip()
    if q:
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = "%" + escaped + "%"
        query = query.filter(
            or_(
                User.first_name.ilike(pattern, escape="\\"),
                User.last_name.ilike(pattern, escape="\\"),
                User.email.ilike(pattern, escape="\\"),
            )
        )

    # The role enum is declared USER, WORKER, ADMIN, so descending puts admins first
    return query.order_by(User.role.desc(), User.first_name, User.last_name).limit(limit).all()


def change_role(db: Session, target: User, new_role: RoleEnum, actor: User) -> User:
    """Gives someone a new role and writes it to the role log.

    Only admins may do this, and nobody can change their own role.
    That second rule also guarantees there is always at least one admin:
    to demote an admin, another admin has to exist (the one doing it).
    """
    if actor.role != RoleEnum.ADMIN:
        raise HTTPException(status_code=403, detail="Not allowed")
    if target.id == actor.id:
        raise HTTPException(
            status_code=400,
            detail="You cannot change your own role. Ask another admin.",
        )
    if target.role == new_role:
        return target   # nothing to do, nothing to log

    db.add(
        RoleChangeLog(
            user_id=target.id,
            from_role=target.role.value,
            to_role=new_role.value,
            changed_by_id=actor.id,
        )
    )
    target.role = new_role
    db.commit()
    db.refresh(target)
    return target