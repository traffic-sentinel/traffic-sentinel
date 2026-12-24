"""Build the static public portal with the newest data:  python -m scripts.build_site out/

Used by the scheduled GitHub Action, so the portal stays fresh with no server.
"""

import shutil
import sys
from pathlib import Path

from fastapi.encoders import jsonable_encoder

from backend.app.config import ROOT
from backend.app.database import session_factory
from backend.app.services.public_data import snapshot


def build(target: Path) -> dict:
    import json

    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} is not empty")
    # The staff pages need the API, so they are left out of the static copy.
    shutil.copytree(ROOT / "frontend", target, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("console.*", "record.*", "sw.js"))
    page = target / "index.html"
    page.write_text(page.read_text(encoding="utf-8").replace('<a href="console.html" data-t="console"></a>', ""),
                    encoding="utf-8")
    with session_factory()() as db:
        data = jsonable_encoder(snapshot(db))
    (target / "live.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    result = build(Path(sys.argv[1]))
    for source in result["freshness"]:
        print(f"{source['source']:12} {source['status']:8} {source['covered']}")
