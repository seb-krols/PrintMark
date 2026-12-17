"""Offline Chromium smoke test against the exact frozen Linux executable."""

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

from journey import browser  # noqa: F401
from playwright.sync_api import expect


def test_frozen_editor_launch_and_master_download(browser, tmp_path):  # noqa: F811
    command = [
        os.environ["PRINTMARK_FROZEN_EDITOR"],
        "--demo",
        "--no-browser",
        "--recovery-dir",
        str(tmp_path / "Recovery files – test"),
    ]
    with (
        subprocess.Popen(
            command, cwd=tmp_path, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as server,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        try:
            url = pool.submit(server.stdout.readline).result(timeout=25)
            assert url.startswith("PrintMark 3D: http://127.0.0.1:")
            page = browser.new_page()
            browser_errors, remote = [], []
            page.on("pageerror", lambda error: browser_errors.append(str(error)))
            page.on(
                "request",
                lambda req: (
                    remote.append(req.url) if not req.url.startswith("http://127.0.0.1:") else None
                ),
            )
            page.goto(url.removeprefix("PrintMark 3D: ").strip())
            page.locator("#face-list").select_option(label="Front")
            expect(page.locator("#review")).to_be_enabled()
            page.locator("#review").click()
            with page.expect_download() as result:
                page.locator("#save-master").click()
            with ZipFile(result.value.path()) as archive:
                data = json.loads(archive.read("Metadata/printmark.json"))
                assert data["marks"]["2"]["stamp"]["text"] == "(PLA)"
                assert b"negative_part" in archive.read("Metadata/model_settings.config")
            assert not remote and not browser_errors
        finally:
            server.terminate()
            server.wait(timeout=10)
