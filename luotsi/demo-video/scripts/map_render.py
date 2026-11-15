# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright>=1.48"]
# ///
"""Render frames of the dot map film from the luotsi app with the seek hook (window.__luotsiSeek).

Run: uv run scripts/map_render.py render/map 9 31.7 [tags]
Frames: <out>/f-00000.png ... at 30 fps, 1920x1080. Encode with ffmpeg after.
"""

import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
start = float(sys.argv[2])
end = float(sys.argv[3])
tags = "1" if len(sys.argv) > 4 and sys.argv[4] == "tags" else "0"
fps = 30
out.mkdir(parents=True, exist_ok=True)
base = os.environ.get("LUOTSI_URL", "http://localhost:3210/")
chrome = os.environ.get("CHROME", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser")

with sync_playwright() as play:
    browser = play.chromium.launch(
        executable_path=chrome,
        args=["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"],
    )
    page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    page.goto(f"{base}?clean=1&t={start}&tags={tags}", wait_until="load")
    page.wait_for_selector("[data-ready]", timeout=120000)
    page.wait_for_function("typeof window.__luotsiSeek === 'function'")
    print("film", page.evaluate("JSON.stringify(window.__luotsiFilm ?? null)"), flush=True)
    count = round((end - start) * fps)

    for index in range(count + 1):
        t = start + index / fps
        page.evaluate("([t, step]) => window.__luotsiSeek(t, step)", [t, 1 / fps])
        page.screenshot(path=str(out / f"f-{index:05d}.png"))

        if index % 60 == 0:
            print("frame", index, "of", count, flush=True)

    browser.close()
    print("done", count + 1, flush=True)
