"""Measure browser edit-to-next-frame latency against a selected source revision."""

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from journey import pick  # noqa: E402
from test_model3d import cylinder  # noqa: E402

from basemark.model3d import write_stl  # noqa: E402


def measure(engine, source, case, temp, *, telemetry):
    command = [
        sys.executable,
        "-m",
        "basemark.editor3d",
        "--no-browser",
        "--recovery-dir",
        str(temp / "recovery"),
    ]
    if case == "flat":
        command += ["--demo"]
        point = [40, 10, 15]
    else:
        mesh = temp / "cylinder.stl"
        mesh.write_bytes(write_stl(cylinder()))
        command.append(str(mesh))
        point = [25, 10, 20]
    # Select the package explicitly so the checkout's editable installation cannot win.
    bootstrap = (
        "import runpy,sys;sys.path.insert(0,sys.argv.pop(1));"
        "runpy.run_module(sys.argv.pop(1), run_name='__main__')"
    )
    command = [sys.executable, "-c", bootstrap, str(source / "src"), *command[2:]]
    with (
        subprocess.Popen(
            command, cwd=temp, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        ) as server,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        try:
            line = pool.submit(server.stdout.readline).result(timeout=20)
            url = line.removeprefix("PrintMark 3D: ").strip()
            assert url.startswith("http://127.0.0.1:")
            page = engine.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
            page.goto(url)
            object_select = page.locator("#object")
            expect(object_select).to_be_enabled()
            page.evaluate(
                """async ([x,y,z]) => {
                  const {camera,controls} = await import('./editor.js');
                  camera.position.set(x,y-190,z);
                  controls.target.set(x,y,z);
                  controls.update();
                }""",
                point,
            )
            if not page.locator("#text").input_value():
                page.locator("#text").fill("(PLA)")
            pick(page, point)
            expect(page.locator("#save-placement")).to_be_enabled()
            if telemetry:
                idle = read_idle(engine, page)
                page.evaluate(SETUP_TELEMETRY)
            values = []
            for i in range(31):
                start = time.perf_counter()
                with page.expect_response(
                    lambda response: response.url.endswith("/api/preview")
                ) as pending:
                    page.locator("#depth").fill("0.45" if i % 2 == 0 else "0.4")
                response = pending.value
                expect(page.locator("#save-placement")).to_be_enabled()
                page.evaluate(
                    "new Promise(resolve => requestAnimationFrame("
                    "  () => requestAnimationFrame(resolve)))"
                )
                stages = page.evaluate("window.timing") if telemetry else {}
                values.append(
                    stages
                    | {
                        "ms": (time.perf_counter() - start) * 1000,
                        "preview_bytes": int(response.headers["content-length"]),
                    }
                )
            burst = burst_preview(page) if telemetry else None
            page.close()
            warm = [value["ms"] for value in values[1:]]
            return {
                "case": case,
                "rows": values,
                "median_ms": statistics.median(warm),
                **({"idle": idle, "burst_preview_requests": burst} if telemetry else {}),
                "p95_ms": sorted(warm)[28],
            }
        finally:
            server.terminate()
            server.wait(timeout=10)


SETUP_TELEMETRY = """() => {
  window.previewRequests = 0;
  window.timing = {};
  const actualFetch = window.fetch.bind(window);
  window.fetch = async (path, ...args) => {
    const response = await actualFetch(path, ...args);
    if (!String(path).endsWith('/preview') || !response.ok) return response;
    window.previewRequests++;
    const decode = response.json.bind(response);
    response.json = async () => {
      const start = performance.now();
      const result = await decode();
      window.timing.decode_ms = performance.now() - start;
      return result;
    };
    return response;
  };
  document.querySelector('#depth').addEventListener('input', () => {
    const start = performance.now();
    window.timing = {};
    requestAnimationFrame(() => {
      window.timing.feedback_ms = performance.now() - start;
      window.timing.feedback = document.querySelector('#status').textContent;
    });
  });
}"""


def read_idle(engine, page):
    browser = engine.new_browser_cdp_session()
    renderer = page.context.new_cdp_session(page)
    renderer.send("Performance.enable")
    process_before = browser.send("SystemInfo.getProcessInfo")["processInfo"]
    before = {
        row["name"]: row["value"] for row in renderer.send("Performance.getMetrics")["metrics"]
    }
    frames = page.evaluate(
        """async () => {
          const { renderer } = await import('./editor.js');
          const start = renderer.info.render.frame;
          await new Promise(resolve => setTimeout(resolve, 1000));
          return renderer.info.render.frame - start;
        }"""
    )
    after = {
        row["name"]: row["value"] for row in renderer.send("Performance.getMetrics")["metrics"]
    }
    previous = {row["id"]: row["cpuTime"] for row in process_before}
    gpu = browser.send("SystemInfo.getProcessInfo")["processInfo"]
    gpu_times = [
        (row["cpuTime"] - previous[row["id"]]) * 1000
        for row in gpu
        if row["type"].lower() == "gpu" and row["id"] in previous
    ]
    renderer.detach()
    browser.detach()
    return {
        "window_ms": 1000,
        "preview_frames": frames,
        "renderer_task_ms": (after["TaskDuration"] - before["TaskDuration"]) * 1000,
        "gpu_process_cpu_ms": sum(gpu_times) if gpu_times else None,
    }


def burst_preview(page):
    start = page.evaluate(
        """() => {
          const count = window.previewRequests;
          const depth = document.querySelector('#depth');
          for (const value of [.31, .33, .35, .37, .39, .41, .43]) {
            depth.value = value;
            depth.dispatchEvent(new Event('input', { bubbles:true }));
          }
          return count;
        }"""
    )
    expect(page.locator("#save-placement")).to_be_enabled()
    return page.evaluate("window.previewRequests") - start


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT)
    parser.add_argument("--chromium", type=Path, required=True)
    parser.add_argument("--telemetry", action="store_true")
    args = parser.parse_args()
    with (
        sync_playwright() as playwright,
        tempfile.TemporaryDirectory(prefix="printmark-browser-measure-") as folder,
    ):
        engine = playwright.chromium.launch(
            executable_path=args.chromium, args=["--enable-unsafe-swiftshader"]
        )
        print(
            json.dumps(
                {
                    "chromium": engine.version,
                    "cases": [
                        measure(engine, args.source, case, Path(folder), telemetry=args.telemetry)
                        for case in ("flat", "curved")
                    ],
                },
                indent=2,
            )
        )
        engine.close()


if __name__ == "__main__":
    main()
