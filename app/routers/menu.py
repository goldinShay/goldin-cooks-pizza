from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.menu import MenuRead
from app.services.menu import load_menu

router = APIRouter(prefix="/menu", tags=["menu"])


@router.get("", response_model=MenuRead)
def get_menu(db: Session = Depends(get_db)):
    """The current menu with prices. Public: no login needed."""
    return load_menu(db)