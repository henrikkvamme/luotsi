# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48"]
# ///
"""Capture stills of the dot map film from the luotsi app (one page load per still).

Run: uv run scripts/map_stills.py render/stills 2 7 11 14
"""

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
base = os.environ.get("LUOTSI_URL", "http://localhost:3210/")
chrome = os.environ.get("CHROME", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")
settle = int(os.environ.get("SETTLE", "7000"))

with sync_playwright() as play:
    browser = play.chromium.launch(
        executable_path=chrome,
        args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"],
    )
    page = browser.new_page(viewport={"width": 1920, "height": 1080})

    for t in sys.argv[2:]:
        page.goto(f"{base}?t={t}&clean=1", wait_until="load")
        page.wait_for_selector("canvas")
        page.wait_for_timeout(settle)
        file = out / f"map-{float(t):06.2f}.png"
        page.screenshot(path=str(file))
        print(file, flush=True)

    browser.close()
