"""The privacy canary tests must use the same sharing categories as the app, or they test something else."""
import pathlib
import re

from menoease_safety.adapters import CATEGORIES

APP_PERMISSIONS = pathlib.Path(__file__).resolve().parents[2] / "app" / "backend" / "menoease_api" / "permissions.py"


def test_categories_match_the_app():
    if not APP_PERMISSIONS.exists():
        return                                            # safety_eval shipped on its own
    m = re.search(r"^CATEGORIES\s*=\s*(\[.*?\])", APP_PERMISSIONS.read_text(), re.M | re.S)
    app = eval(m.group(1))                                # a literal list of strings
    assert CATEGORIES == app, (CATEGORIES, app)
