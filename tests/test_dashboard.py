"""The dashboard must run and explain a certificate of every kind (R11)."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from shelflife.strip import LOOK, story, strip

ROOT = Path(__file__).parents[1]
DEMO = ROOT / "results" / "demo.json"
pytestmark = pytest.mark.skipif(not DEMO.exists(), reason="run `shelflife demo` first")


def test_dashboard_runs_and_filters():
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=30).run()
    assert not app.exception and app.title[0].value.startswith("Is this circuit")
    assert "ShelfLife tried" in " ".join(m.value for m in app.markdown)
    box = app.selectbox[0]
    for option in range(min(4, len(box.options))):
        app = app.selectbox[0].select_index(option).run()
        assert not app.exception


def test_every_certificate_has_a_story_and_a_valid_picture():
    for c in json.loads(DEMO.read_text(encoding="utf-8")):
        ET.fromstring(strip(c))
        text = story(c)
        assert LOOK[c["status"]][1].lower() in text or "still active" in text or "no longer trusted" in text


def test_picture_escapes_untrusted_text():
    c = json.loads(DEMO.read_text(encoding="utf-8"))[0]
    c["events"][-1]["reason"] = "<script>alert(1)</script>"
    assert "<script>" not in strip(c)
