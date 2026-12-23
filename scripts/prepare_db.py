"""Create or upgrade the database and add the configured cities."""

from backend.app.database import session_factory
from backend.app.main import migrate
from backend.app.seed import seed_areas

if __name__ == "__main__":
    migrate()
    print("cities added:", seed_areas(session_factory()))
