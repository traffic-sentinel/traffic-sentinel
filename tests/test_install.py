"""The pages can be installed on a phone: every manifest icon exists, at the size it claims."""

import json
import re
import struct

import pytest

from backend.app.config import ROOT

FRONTEND = ROOT / "frontend"


def png_size(path):
    head = path.read_bytes()[:24]
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    return "{}x{}".format(*struct.unpack(">II", head[16:24]))


@pytest.mark.parametrize("page", ["index.html", "record.html"])
def test_page_is_installable(client, page):
    html = (FRONTEND / page).read_text(encoding="utf-8")
    name = re.search(r'rel="manifest" href="([^"]+)"', html)[1]
    served = client.get(f"/{name}")
    assert served.status_code == 200
    manifest = json.loads(served.text)
    assert client.get("/" + manifest["start_url"].removeprefix("./")).status_code == 200
    assert {"192x192", "512x512"} <= {icon["sizes"] for icon in manifest["icons"]}
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
    for icon in manifest["icons"]:
        if icon["type"] == "image/png":
            assert png_size(FRONTEND / icon["src"]) == icon["sizes"]
        else:
            assert (FRONTEND / icon["src"]).is_file()
    assert png_size(FRONTEND / "apple-touch-icon.png") == "180x180"
