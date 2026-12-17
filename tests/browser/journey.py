"""Chromium journey using the real offline editor and disposable project data."""

import json
import os
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from playwright.sync_api import expect, sync_playwright
from test_editor3d import editor, two_object_placements  # noqa: F401

from basemark.model3d import write_stl


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRINTMARK_CHROMIUM"),
            args=["--enable-unsafe-swiftshader"],
        )
        yield browser
        browser.close()


def model_file(project, path):
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in project.entries.items():
            archive.writestr(name, data)


def front(page):
    page.evaluate(
        """async () => {
          const {camera, controls} = await import('./editor.js');
          camera.position.set(85, -240, 15);
          controls.target.set(85, 0, 15);
          controls.update();
        }"""
    )


def pick(page, xyz):
    page.locator("canvas").scroll_into_view_if_needed()
    position = page.evaluate(
        """async (point) => {
          const {camera} = await import('./editor.js');
          const {Vector3} = await import('./vendor/three.module.min.js');
          camera.updateMatrixWorld();
          const p = new Vector3(...point).project(camera);
          const rect = document.querySelector('canvas').getBoundingClientRect();
          return {x: rect.x + (p.x + 1) * rect.width / 2,
                  y: rect.y + (1 - p.y) * rect.height / 2};
        }""",
        xyz,
    )
    page.mouse.click(position["x"], position["y"])


def test_undo_switch_review_download_and_reopen(browser, editor, tmp_path):  # noqa: F811
    two_object_placements(editor)
    source = tmp_path / "two objects.3mf"
    model_file(editor.project, source)
    original = source.read_bytes()
    page = browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(editor.url)
    expect(page.locator("#filename")).to_have_text("two-objects.3mf")
    page.locator("#model-file").set_input_files(source)
    expect(page.locator("#filename")).to_have_text(source.name)
    front(page)
    box = page.locator("canvas").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 20, y + 10, steps=3)
    page.mouse.up()
    expect(page.locator("#clear")).to_be_disabled()
    front(page)

    page.locator("#text").fill("PLA")
    pick(page, [40, 10, 15])
    try:
        expect(page.locator("#review")).to_be_enabled()
    except AssertionError:
        print(
            page.locator("#status").inner_text(),
            page.locator("#warnings").inner_text(),
            page.locator("#selection").inner_text(),
            errors,
        )
        page.screenshot(path=tmp_path / "failed.png")
        raise
    page.locator("#height").fill("2")
    expect(page.locator("#warnings")).to_contain_text("below the recommended 4 mm")
    page.locator("#object").select_option("3")
    expect(page.locator("#warnings")).to_contain_text("below the recommended 4 mm")
    page.locator("#object").select_option("2")
    page.locator("#undo").click()
    page.locator("#undo").click()
    expect(page.locator("#warnings")).to_contain_text("No stamp")
    expect(page.locator("#warnings")).not_to_contain_text("below the recommended 4 mm")
    expect(page.locator("#review")).to_be_disabled()

    page.locator("#object").select_option("3")
    page.locator("#text").fill("PETG")
    page.locator("#material").fill("ABS")
    expect(page.locator("#text")).to_have_value("PETG")
    pick(page, [130, 0, 15])
    expect(page.locator("#warnings")).to_contain_text("PETG")
    page.locator("#review").click()
    with page.expect_download() as pending:
        page.locator("#save-master").click()
    download = pending.value
    assert download.suggested_filename == "two objects.printmark.3mf"
    master = tmp_path / download.suggested_filename
    download.save_as(master)
    with ZipFile(master) as archive:
        manifest = json.loads(archive.read("Metadata/printmark.json"))
        assert set(manifest["marks"]) == {"3"}
        mark = manifest["marks"]["3"]
        assert mark["stamp"]["text"] == "PETG"
        config = archive.read("Metadata/model_settings.config")
        assert f'id="{mark["volume_id"]}" subtype="negative_part"'.encode() in config
        assert b"1 0 0 0 1 0 0 0 1 100 0 0" in archive.read("3D/3dmodel.model")
    page.locator("#model-file").set_input_files(master)
    expect(page.locator("#filename")).to_have_text(master.name)
    page.locator("#object").select_option("3")
    expect(page.locator("#text")).to_have_value("PETG")
    expect(page.locator("#save-placement")).to_be_enabled()
    page.screenshot(path=tmp_path / "two-object-review.png")
    page.locator("#clear").click()
    expect(page.locator("#warnings")).to_contain_text("Remove saved stamp")
    page.locator("#review").click()
    with page.expect_download() as removal:
        page.locator("#export").click()
    with ZipFile(removal.value.path()) as archive:
        assert json.loads(archive.read("Metadata/printmark.json"))["marks"] == {}
    page.locator("#undo").click()
    expect(page.locator("#warnings")).to_contain_text("PETG")
    assert not errors
    assert source.read_bytes() == original


def test_section_idle_render_and_keyboard_placement(browser, editor, tmp_path):  # noqa: F811
    page = browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
    page.goto(editor.url)
    select = page.locator("#face-list")
    expect(select).to_be_enabled()
    page.locator("#open").focus()
    with page.expect_file_chooser():
        page.keyboard.press("Enter")
    select.focus()
    page.keyboard.press("Home")
    page.keyboard.press("ArrowDown")
    expect(page.locator("#save-placement")).to_be_enabled()
    page.locator("#view-mode").select_option("section")
    expect(page.locator("#view-legend")).to_contain_text("0.4 mm depth")
    expect(page.locator("#thickness")).to_contain_text("29.60 mm")
    stable = page.evaluate(
        """async () => {
          const { renderer } = await import('./editor.js');
          await new Promise(resolve => setTimeout(resolve, 500));
          const before = renderer.info.render.frame;
          await new Promise(resolve => setTimeout(resolve, 250));
          return [before, renderer.info.render.frame];
        }"""
    )
    assert stable[0] == stable[1] and stable[0] > 0
    page.locator("#view-mode").select_option("original")
    page.wait_for_function(
        """async (frame) => (await import('./editor.js')).renderer.info.render.frame > frame""",
        arg=stable[1],
    )
    page.locator("#view-mode").select_option("section")
    page.screenshot(path=tmp_path / "section-review.png")
    page.locator("#text-mode").select_option("custom")
    page.locator("#text").fill("O")
    expect(page.locator("#save-placement")).to_be_enabled()
    across_counter = page.evaluate(
        """async () => {
          const {Vector3,Plane} = await import('./vendor/three.module.min.js');
          const { sectionSegments } = await import('./editor-viewport.js');
          const {generation,revision,working} = await (await fetch('./api/scene')).json();
          const response = await fetch('./api/preview', {
            method:'POST', body:JSON.stringify({
              generation,revision,object_id:'2',stamp:working['2'].stamp,inspect:true
            })
          });
          const {frame,result} = await response.json();
          const vectors = frame.map(coordinates => new Vector3(...coordinates));
          const [center, across, up, normal] = vectors;
          const plane = new Plane().setFromNormalAndCoplanarPoint(across, center);
          return sectionSegments(result, plane).map(point => point.sub(center))
              .filter(point => Math.abs(point.dot(normal) + .4) < .0001)
              .map(point => point.dot(up));
        }"""
    )
    assert min(across_counter) < -1 and max(across_counter) > 1
    assert all(abs(value) > 1 for value in across_counter)
    for width, height in [(1024, 768), (390, 844), (683, 384)]:
        page.set_viewport_size({"width": width, "height": height})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator("#review")).to_be_enabled()


def test_delayed_fit_cannot_change_another_objects_height(browser, editor):  # noqa: F811
    two_object_placements(editor)
    page = browser.new_page()
    page.goto(editor.url)
    page.locator("#text").fill("PLA")
    page.locator("#face-list").select_option(label="Front")
    expect(page.locator("#fit-size")).to_be_enabled()
    held = []
    page.route("**/api/fit", lambda route: held.append(route))
    page.locator("#fit-size").click()
    expect(page.locator("#status")).to_contain_text("candidate text sizes")
    page.locator("#object").select_option("3")
    held[0].fulfill(json={"height": 12})
    expect(page.locator("#height")).to_have_value("6")
    assert page.locator("#object").input_value() == "3"


def test_dropped_edit_response_and_corrupt_draft_have_recovery(browser, editor):  # noqa: F811
    page = browser.new_page()
    page.goto(editor.url)
    page.locator("#face-list").select_option(label="Front")
    expect(page.locator("#save-placement")).to_be_enabled()

    def drop_after_accepting(route):
        assert route.fetch().ok
        route.abort()

    page.route("**/api/edit", drop_after_accepting)
    page.locator("#height").fill("5")
    expect(page.locator("#reload")).to_be_visible()
    page.unroute("**/api/edit", drop_after_accepting)
    page.locator("#reload").click()
    expect(page.locator("#height")).to_have_value("5")
    expect(page.locator("#save-placement")).to_be_enabled()

    good = editor.drafts.path
    corrupt = good.parent / "newer.pmdraft"
    corrupt.write_bytes(b"interrupted archive")
    page.locator("#model-file").set_input_files(
        {
            "name": "next.stl",
            "mimeType": "application/octet-stream",
            "buffer": write_stl(editor.project.objects[0].mesh),
        }
    )
    expect(page.locator("#filename")).to_have_text("next.stl")
    expect(page.locator("#draft option").first).to_contain_text("Unreadable draft")
    expect(page.locator("#recover")).to_be_disabled()
    page.locator("#draft").select_option(value=good.name)
    page.locator("#recover").click()
    expect(page.locator("#height")).to_have_value("5")
    expect(page.locator("#save-placement")).to_be_enabled()
    assert corrupt.is_file() and good.is_file()


def test_webgl_failure_explains_the_requirement(browser, editor):  # noqa: F811
    page = browser.new_page()
    page.add_init_script("HTMLCanvasElement.prototype.getContext = () => null")
    page.goto(editor.url)
    expect(page.locator("#status")).to_contain_text("WebGL 2")
    expect(page.locator("#open")).to_be_disabled()


def test_keyboard_workflow_at_real_chromium_zoom(editor, tmp_path):  # noqa: F811
    extension = tmp_path / "zoom"
    extension.mkdir()
    (extension / "manifest.json").write_text(
        json.dumps(
            {
                "manifest_version": 3,
                "name": "PrintMark test zoom",
                "version": "1",
                "permissions": ["tabs"],
                "background": {"service_worker": "zoom.js"},
            }
        )
    )
    (extension / "zoom.js").write_text("// Playwright invokes the browser zoom API.\n")
    source = tmp_path / "keyboard.stl"
    source.write_bytes(write_stl(editor.project.objects[0].mesh))
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            tmp_path / "profile",
            executable_path=os.environ.get("PRINTMARK_CHROMIUM"),
            channel="chromium",
            viewport=None,
            args=[
                "--window-size=1366,768",
                "--enable-unsafe-swiftshader",
                f"--disable-extensions-except={extension}",
                f"--load-extension={extension}",
            ],
        )
        try:
            page = context.pages[0]
            page.goto(editor.url)
            expect(page.locator("#face-list")).to_be_enabled()
            worker = (
                context.service_workers[0]
                if context.service_workers
                else (context.wait_for_event("serviceworker"))
            )
            await_zoom = """async url => {
              const tab = (await chrome.tabs.query({})).find(tab => tab.url === url);
              await chrome.tabs.setZoom(tab.id, 2);
              return chrome.tabs.getZoom(tab.id);
            }"""
            assert worker.evaluate(await_zoom, editor.url) == 2
            page.wait_for_function("devicePixelRatio >= 2")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator("#open").focus()
            with page.expect_file_chooser() as choice:
                page.keyboard.press("Enter")
            choice.value.set_files(source)
            expect(page.locator("#filename")).to_have_text(source.name)

            page.locator("#text").focus()
            page.keyboard.type("B80")
            page.locator("#face-list").focus()
            page.keyboard.press("Home")
            page.keyboard.press("ArrowDown")
            expect(page.locator("#save-placement")).to_be_enabled()
            page.locator("#viewport").focus()
            page.keyboard.press("ArrowRight")
            expect(page.locator("#offset_u")).to_have_value("0.5")
            expect(page.locator("#review")).to_be_enabled()
            page.locator("#review").focus()
            page.keyboard.press("Enter")
            expect(page.locator("#save-master")).to_be_enabled()
            page.locator("#save-master").focus()
            with page.expect_download() as captured:
                page.keyboard.press("Enter")
            with ZipFile(captured.value.path()) as downloaded:
                stamp = json.loads(downloaded.read("Metadata/printmark.json"))["marks"]["2"][
                    "stamp"
                ]
                assert (stamp["text"], stamp["offset_u"]) == ("B80", 0.5)
        finally:
            context.close()


def test_dense_plate_review_keeps_unique_rows_and_axis_orientation(browser, editor):  # noqa: F811
    from copy import deepcopy
    from xml.etree.ElementTree import SubElement

    from basemark.project3mf import CONFIG, ROOT_MODEL, Project, tag, xml_bytes

    source = editor.project
    root, config = source.root, source.config
    resources = root.find(tag("resources"))
    initial = resources.find(f"{tag('object')}[@id='2']")
    for i in range(1, 24):
        oid = str(i + 2)
        duplicate = deepcopy(initial)
        duplicate.set("id", oid)
        resources.append(duplicate)
        settings = deepcopy(config.find("object[@id='2']"))
        settings.set("id", oid)
        config.append(settings)
        SubElement(
            root.find(tag("build")),
            tag("item"),
            {
                "objectid": oid,
                "transform": f"0 1 0 -1 0 0 0 0 1 {80 + (i % 6) * 70} {70 + (i // 6) * 65} 0",
            },
        )
    project = Project(
        source.entries
        | {
            ROOT_MODEL: xml_bytes(root),
            CONFIG: xml_bytes(config),
        },
        "dense.3mf",
    )
    editor.open(project, {})
    page = browser.new_page()
    page.goto(editor.url)
    expect(page.locator("#job-count")).to_have_text("24 objects · 0 stamps")
    expect(page.locator("#warnings li")).to_have_count(24)
    last = page.locator("#warnings li").last
    last.get_by_role("button", name="demo-block.stl (#25)").click()
    page.locator("#text").fill("B80")
    page.locator("#face-list").select_option(label="Left")
    expect(page.locator("#job-count")).to_have_text("24 objects · 1 stamp")
    page.locator("#height").fill("2")
    expect(last).to_contain_text("below the recommended 4 mm")
    last.get_by_role("button", name="Inspect warning on object 25").click()
    expect(page.locator("#viewport")).to_be_focused()
    page.locator("#face-view").click()
    expect(page.locator("#axis-label")).to_contain_text("Left view")
    projection = page.locator("#axes span").first.get_attribute("style")
    page.locator("#fit").click()
    page.wait_for_function(
        "previous => document.querySelector('#axes span').getAttribute('style') !== previous",
        arg=projection,
    )
    page.locator("#review").click()
    with page.expect_download() as captured:
        page.locator("#export").click()
    with ZipFile(captured.value.path()) as archive:
        assert set(json.loads(archive.read("Metadata/printmark.json"))["marks"]) == {"25"}
