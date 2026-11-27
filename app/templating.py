from decimal import Decimal
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.services.menu import display_name
from app.services.orders import SHOP_TZ

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def eur(value) -> str:
    """Decimal('14.3') -> '€14.30'"""
    return f"€{Decimal(str(value)):.2f}"


templates.env.filters["eur"] = eur
templates.env.filters["pretty"] = display_name   # HAWAIIAN -> Hawaiian


def local_time(moment, fmt: str = "%H:%M") -> str:
    """A moment in the shop's own time zone, e.g. 18:32"""
    return moment.astimezone(SHOP_TZ).strftime(fmt)


templates.env.filters["local_time"] = local_time