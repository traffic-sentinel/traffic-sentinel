"""Create the operator key:  python -m scripts.create_platform_key "Keith laptop" """

import sys

from backend.app.database import session_factory
from backend.app.main import migrate
from backend.app.security import issue_key

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    migrate()
    with session_factory()() as db:
        _, plain = issue_key(db, authority_id=None, label=sys.argv[1][:80], role="platform")
        db.commit()
    print("Shown once. Store it in a password manager:\n" + plain)
