"""Smoke-test the web UI in headless Chromium against a running Subber.

Usage: python tools/ui_check.py [--url http://localhost:8199] [--shots DIR]
Fails (exit 1) on console errors, failed requests or missing UI elements.
"""

from __future__ import annotations

import argparse
import time
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8199")
    ap.add_argument("--shots", type=Path, default=None, help="folder for screenshots")
    ap.add_argument("--sample", type=Path, default=None,
                    help="media file to upload and transcribe (e.g. testdata/samples/film-ja.mkv)")
    ap.add_argument("--subtitles", type=Path, default=None,
                    help="subtitle file to import (e.g. tests/fixtures/dialogue-ja.srt)")
    ap.add_argument("--translate", default=None, metavar="MODEL_ID",
                    help="after importing --subtitles, translate them into Indonesian with this model")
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
        if not dialog.get_by_role("button", name="Add to queue").is_disabled():
            problems.append("dialog: 'Add to queue' should be disabled before a file is chosen")
        page.wait_for_timeout(500)  # options load
        for label in ("Model", "Source language"):
            sel = dialog.locator("select").nth(("Model", "Source language").index(label))
            if sel.evaluate("el => el.selectedIndex") < 0 or not sel.evaluate("el => el.options[el.selectedIndex]?.text"):
                problems.append(f"dialog: '{label}' select shows nothing")
            else:
                print(f"{label}:", sel.evaluate("el => el.options[el.selectedIndex].text"))
        if args.shots:
            page.screenshot(path=str(args.shots / "2-new-job.png"))

        if args.sample:
            run_job(page, dialog, args, problems)
            page.get_by_role("button", name="New job").click()
            dialog.wait_for()

        if args.subtitles:
            run_import(page, dialog, args, problems)
            page.get_by_role("button", name="New job").click()
            dialog.wait_for()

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


def run_job(page, dialog, args, problems: list[str]) -> None:
    """Upload a sample through the dialog, start it, wait for the subtitles."""
    dialog.locator('input[type="file"]').set_input_files(str(args.sample))
    dialog.get_by_text("Audio track", exact=True).wait_for(timeout=60_000)
    if not dialog.get_by_text("Auto-detect uses the track").is_visible():
        problems.append("job: no track warning with Auto-detect on a multi-track file")
    if args.shots:
        page.screenshot(path=str(args.shots / "3-dialog-auto.png"))
    # The sample's default track is an English tone; pick Japanese explicitly like a user would.
    dialog.locator("select").nth(1).select_option("ja")
    expect(dialog.locator(".track.on")).to_contain_text("jpn", timeout=3000)
    checked = dialog.locator(".track.on").inner_text()
    print("suggested track:", checked.replace("\n", " "))
    if "jpn" not in checked:
        problems.append(f"job: Japanese track not suggested ({checked!r})")
    center = dialog.get_by_role("radio", name="Center")
    try:
        expect(center).to_have_attribute("aria-checked", "true", timeout=3000)
    except AssertionError:
        problems.append("job: center channel not chosen for a 5.1 track")
    if args.shots:
        page.screenshot(path=str(args.shots / "4-dialog-uploaded.png"))
    dialog.get_by_role("button", name="Add to queue").click()
    dialog.wait_for(state="hidden")
    t0 = time.monotonic()
    page.get_by_role("link", name="Download SRT").wait_for(timeout=600_000)
    print(f"job done in {time.monotonic() - t0:.1f} s")
    rows = page.locator("table.lines tbody tr").count()
    print("lines:", rows)
    if rows < 5:
        problems.append(f"job: only {rows} subtitle lines")
    if args.shots:
        page.screenshot(path=str(args.shots / "5-project.png"))
    with page.expect_download() as dl:
        page.get_by_role("link", name="Download SRT").click()
    d = dl.value
    print("download:", d.suggested_filename)
    text = Path(d.path()).read_text(encoding="utf-8")
    print("SRT head:", text[:160].replace("\n", " | "))
    if not text.startswith("1\n") or "-->" not in text:
        problems.append("job: downloaded SRT looks wrong")


def run_import(page, dialog, args, problems: list[str]) -> None:
    """Import a subtitle file, then open Translate (and translate if --translate is given)."""
    dialog.locator('input[type="file"]').set_input_files(str(args.subtitles))
    dialog.get_by_text("Subtitle import").wait_for(timeout=30_000)
    info = dialog.locator(".chip .hint").first.inner_text()
    print("import:", info)
    lang = dialog.locator("select").first.evaluate("el => el.value")
    if lang != "ja":
        problems.append(f"import: language guessed as {lang!r}, expected 'ja'")
    if args.shots:
        page.screenshot(path=str(args.shots / "6-import.png"))
    dialog.get_by_role("button", name="Import").click()
    dialog.wait_for(state="hidden")
    page.locator("table.lines tbody tr").first.wait_for()
    rows = page.locator("table.lines tbody tr").count()
    print("imported lines:", rows)
    if page.locator("td.italic").count() == 0:
        problems.append("import: italic line lost")

    page.locator(".project-head").get_by_role("button", name="Translate…").click()
    tdlg = page.get_by_role("dialog", name="Translate")
    tdlg.wait_for()
    page.wait_for_timeout(500)
    if tdlg.locator(".pick.on").count() != 1:
        problems.append("translate: current project not preselected")
    if args.shots:
        page.screenshot(path=str(args.shots / "7-translate-dialog.png"))
    if not args.translate:
        tdlg.get_by_role("button", name="Cancel").click()
        return
    tdlg.locator("select").first.select_option(args.translate)
    tdlg.locator("select").nth(1).select_option("id")
    tdlg.get_by_role("button", name="Add to queue").click()
    tdlg.wait_for(state="hidden")
    t0 = time.monotonic()
    page.get_by_role("link", name="Download ID SRT").wait_for(timeout=900_000)
    print(f"translated in {time.monotonic() - t0:.1f} s")
    if args.shots:
        page.screenshot(path=str(args.shots / "8-translated.png"), full_page=True)
    with page.expect_download() as dl:
        page.get_by_role("link", name="Download ID SRT").click()
    text = Path(dl.value.path()).read_text(encoding="utf-8")
    print("download:", dl.value.suggested_filename)
    if text.count("-->") != rows:
        problems.append(f"translate: SRT has {text.count('-->')} cues, expected {rows}")


if __name__ == "__main__":
    sys.exit(main())
