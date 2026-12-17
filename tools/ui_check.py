"""Smoke-test the web UI in headless Chromium against a running Subber.

Usage: python tools/ui_check.py [--url http://localhost:8199] [--shots DIR]
Fails (exit 1) on console errors, failed requests or missing UI elements.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8199")
    ap.add_argument("--shots", type=Path, default=None, help="folder for screenshots")
    args = ap.parse_args()

    problems: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
        page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
        page.on("requestfailed", lambda r: problems.append(f"request failed: {r.url}"))
        page.on("response", lambda r: r.status >= 400 and problems.append(f"HTTP {r.status}: {r.url}"))

        page.goto(args.url, wait_until="networkidle")
        page.get_by_text("Drop a video or audio file").wait_for()
        page.locator(".topbar .mono").wait_for()  # VRAM meter filled from /api/system
        print("top bar:", page.locator(".topbar").inner_text().replace("\n", " | "))
        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.shots / "1-home.png"))

        page.get_by_role("button", name="New job").click()
        dialog = page.get_by_role("dialog", name="New job")
        dialog.wait_for()
        for name in ("Target language", "Style note"):
            if not dialog.get_by_text(name).first.is_visible():
                problems.append(f"dialog: '{name}' not visible")
        if args.shots:
            page.screenshot(path=str(args.shots / "2-new-job.png"), full_page=True)

        dialog.get_by_role("radio", name="Japanese only").click()
        if dialog.get_by_text("Target language").count():
            problems.append("dialog: translation fields still shown with 'Japanese only'")
        dialog.get_by_role("radio", name="Translate").click()
        dialog.get_by_role("radio", name="Keep (fansub)").click()
        if not dialog.get_by_text("Tanaka-san stays Tanaka-san").is_visible():
            problems.append("dialog: honorifics hint did not update")
        if not dialog.get_by_role("button", name="Add to queue").is_disabled():
            problems.append("dialog: 'Add to queue' should be disabled in this build")

        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        if dialog.is_visible():
            problems.append("dialog: Escape did not close it")
        page.get_by_role("button", name="New job").click()
        dialog.wait_for()
        dialog.get_by_role("button", name="Cancel").click()
        page.wait_for_timeout(200)
        if dialog.is_visible():
            problems.append("dialog: Cancel did not close it")

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(200)
        width = page.evaluate("document.documentElement.scrollWidth")
        if width > 390:
            problems.append(f"phone width: page is {width}px wide (horizontal scroll)")
        if args.shots:
            page.screenshot(path=str(args.shots / "3-phone.png"), full_page=True)
        browser.close()

    for line in problems:
        print("PROBLEM:", line)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
