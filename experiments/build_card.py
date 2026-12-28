"""Draw the preview image that chat and social apps show for a link to the site. Needs Chrome.

    uv run --with playwright python experiments/build_card.py
"""
from playwright.sync_api import sync_playwright

from build_site import CARD, ROOT, stamp
from page import CSS

BODY = f"""<style>{CSS} body {{ width: 1280px; height: 640px; padding: 64px 80px; }}
.stamp {{ width: 640px; margin-bottom: 48px; }} h1 {{ font-size: 56px; max-width: none; }} p {{ font-size: 29px; max-width: none; }}</style>
{stamp(["KEEP OR", "RECOMPILE"], "Keep or recompile")}
<h1>Should you recompile your<br>quantum circuit today?</h1>
<p><strong>ShelfLife</strong> answers from two weeks of chip data.<br>
Replayed from real IBM calibration data. Free and open source.</p>"""

if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport=dict(width=1280, height=640), color_scheme="light")
        page.set_content(BODY)
        page.screenshot(path=ROOT / "docs" / CARD)
        browser.close()
