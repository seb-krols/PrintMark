import io
import json
import threading
import urllib.error
import urllib.request
from zipfile import ZipFile

import pytest

from basemark.editor3d import EditorServer, demo_project, main
from basemark.model3d import Stamp, write_stl


@pytest.fixture
def editor(tmp_path):
    server = EditorServer(project=demo_project(), recovery_dir=tmp_path / "drafts")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(timeout=3)


def request(server, route, body=None, headers=None):
    if route == "api/model":
        headers = {
            "X-Generation": server.generation,
            "X-Revision": str(server.revision),
            **(headers or {}),
        }
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(server.version() | body).encode()
    req = urllib.request.Request(server.url + route, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers


def preview(server, payload):
    status, data, headers = request(server, "api/preview", payload)
    if status != 200:
        return status, data, headers
    rendered = json.loads(data)
    status, data, headers = request(server, "api/edit", {"ticket": rendered["ticket"]})
    return status, json.dumps(rendered | json.loads(data)).encode(), headers


def review(server):
    working = json.loads(request(server, "api/scene")[1])["working"]
    intent = {
        oid: {"action": mark["action"], "stamp": mark["stamp"]} for oid, mark in working.items()
    }
    return request(server, "api/review", {"intent": intent})


def export(server):
    assert review(server)[0] == 200
    return request(server, "api/export", {})


def placement(server):
    obj = server.project.objects[0]
    return {"object_id": obj.id, "stamp": Stamp(obj.mesh.fingerprint, 4, (40, 10, 15)).to_json()}


def test_offline_assets_preview_and_export_work_without_writing_source(editor):
    source = dict(editor.project.entries)
    status, data, headers = request(editor, "")
    assert status == 200 and b"PrintMark 3D" in data
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    for asset in [
        "editor.js",
        "style.css",
        "vendor/three.module.min.js",
        "vendor/three.core.min.js",
        "vendor/OrbitControls.js",
    ]:
        assert request(editor, asset)[0] == 200
    payload = placement(editor)
    status, data, _ = preview(editor, payload)
    assert status == 200
    rendered = json.loads(data)
    assert rendered["thickness"] == pytest.approx(40)
    assert rendered["result_version"] == 2 and "mesh" not in rendered
    assert rendered["result"]["triangles"]
    status, data, headers = export(editor)
    assert status == 200 and headers["Content-Type"] == "model/3mf"
    with ZipFile(io.BytesIO(data)) as archive:
        assert "Metadata/printmark.json" in archive.namelist()
    assert source == editor.project.entries
    assert source["3D/3dmodel.model"].count(b"<object ") == 2
    with ZipFile(io.BytesIO(data)) as archive:  # no clock time that would change the file
        assert {i.date_time for i in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}
    # Repeating a reviewed export is idempotent.
    assert request(editor, "api/export", {})[1] == data
    with ZipFile(io.BytesIO(data)) as archive:
        assert archive.read("3D/3dmodel.model").count(b"<object ") == 3


def test_bad_geometry_and_text_are_actionable_errors_and_keep_draft(editor):
    original = editor.project
    payload = placement(editor)
    for changes in [
        {"text": "bad\ntext"},
        {"depth": float("nan")},
        {"anchor": [400, 10, 15]},
        {"mesh_hash": "stale"},
    ]:
        invalid = payload | {"stamp": payload["stamp"] | changes}
        status, data, _ = preview(editor, invalid)
        assert status == 200 and json.loads(data)["working"]["2"]["error"]
        assert review(editor)[0] == 400
        assert editor.project is original


def test_upload_replaces_model_only_after_validation(editor):
    original = editor.project
    assert request(editor, "api/model", b"invalid STL", {"X-Filename": "bad.stl"})[0] == 400
    assert editor.project is original
    mesh = original.objects[0].mesh
    status, data, _ = request(
        editor, "api/model", write_stl(mesh), {"X-Filename": "my%20model.stl"}
    )
    assert status == 200 and json.loads(data)["filename"] == "my model.stl"


def test_loopback_host_origin_and_session_boundary(editor):
    assert request(editor, "api/scene", headers={"Host": "attacker.example"})[0] == 403
    assert request(editor, "api/scene", headers={"Origin": "https://attacker.example"})[0] == 403
    assert request(editor, "../editor.js")[0] == 404
    assert request(editor, "api/does-not-exist", {})[0] == 404
    request_without_token = urllib.request.Request(editor.url.rsplit("/", 2)[0] + "/api/scene")
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(request_without_token)
    assert exc.value.code == 404


def test_cli_export_never_overwrites_output_or_source(tmp_path):
    payload = placement(type("Session", (), {"project": demo_project()})())
    saved = tmp_path / "placement.json"
    saved.write_text(json.dumps(payload))
    output = tmp_path / "marked.3mf"
    args = ["--demo", "--placement", str(saved), "--output", str(output)]
    assert main(args) == 0
    first = output.read_bytes()
    assert main(args) == 1
    assert output.read_bytes() == first


def test_valid_unexported_placement_survives_restart(editor):
    from basemark.drafts import DraftStore

    payload = json.loads(json.dumps(placement(editor)))
    assert preview(editor, payload)[0] == 200
    snapshot = editor.drafts.path
    project, pending = DraftStore.load(snapshot)
    assert project.filename == "demo-block.stl"
    assert pending[payload["object_id"]] == payload["stamp"]
    # A fresh server sees the earlier draft and restores the pending text/anchor.
    editor.open(None, {})
    status, data, _ = request(editor, "api/scene")
    assert status == 200 and json.loads(data)["recovery_available"]
    status, data, _ = request(editor, "api/recover", {})
    assert status == 200
    assert json.loads(data)["working"][payload["object_id"]]["stamp"] == payload["stamp"]
    status, data, _ = export(editor)
    assert status == 200
    from basemark.project3mf import Project

    exported = Project.load(data, "marked.3mf")
    assert exported.manifest["marks"][payload["object_id"]]["stamp"] == payload["stamp"]
    assert "Metadata/printmark-recovery.json" not in exported.entries
    assert snapshot.exists()  # Recovery never destroys the previous session.


def test_invalid_preview_preserves_last_valid_recovery(editor):
    payload = placement(editor)
    assert preview(editor, payload)[0] == 200
    saved = editor.drafts.path.read_bytes()
    invalid = payload | {"stamp": payload["stamp"] | {"depth": 50}}
    assert json.loads(preview(editor, invalid)[1])["working"]["2"]["error"]
    assert editor.drafts.path.read_bytes() == saved


def test_failed_recovery_does_not_replace_current_model(editor):
    from basemark.drafts import DraftStore

    original = editor.project
    editor.drafts.directory.mkdir()
    broken = editor.drafts.directory / "broken.pmdraft"
    broken.write_bytes(b"interrupted or damaged archive")
    editor.drafts = DraftStore(editor.drafts.directory)
    assert request(editor, "api/recover", {})[0] == 400
    assert editor.project is original


def test_failed_atomic_save_preserves_previous_snapshot(editor, monkeypatch):
    import basemark.drafts as drafts

    payload = placement(editor)
    assert preview(editor, payload)[0] == 200
    saved = editor.drafts.path.read_bytes()

    def unavailable(*_args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(drafts.os, "replace", unavailable)
    changed = payload | {"stamp": payload["stamp"] | {"text": "PETG"}}
    status, data, _ = preview(editor, changed)
    assert status == 200 and "disk unavailable" in json.loads(data)["recovery_error"]
    assert editor.drafts.path.read_bytes() == saved
    assert not list(editor.drafts.directory.glob(".draft-*"))


def two_object_placements(editor):
    import copy
    import xml.etree.ElementTree as ET

    from basemark.project3mf import CONFIG, ROOT_MODEL, Project, tag, xml_bytes

    root = copy.deepcopy(editor.project.root)
    config = copy.deepcopy(editor.project.config)
    second = copy.deepcopy(root.find(f"{tag('resources')}/{tag('object')}[@id='2']"))
    second.set("id", "3")
    root.find(tag("resources")).append(second)
    second_settings = copy.deepcopy(config.find("object[@id='2']"))
    second_settings.set("id", "3")
    config.append(second_settings)
    ET.SubElement(
        root.find(tag("build")),
        tag("item"),
        {
            "objectid": "3",
            "transform": "1 0 0 0 1 0 0 0 1 100 0 0",
        },
    )
    project = Project(
        editor.project.entries
        | {
            ROOT_MODEL: xml_bytes(root),
            CONFIG: xml_bytes(config),
        },
        "two-objects.3mf",
    )
    editor.open(project, {})
    first = placement(editor)
    second_obj = editor.project.object("3")
    second_payload = {
        "object_id": "3",
        "stamp": Stamp(
            second_obj.mesh.fingerprint,
            next(i for i, n in enumerate(second_obj.mesh.normals) if n[1] < -0.99),
            (130, 0, 15),
            text="PETG",
        ).to_json(),
    }
    return first, second_payload


def test_export_drops_undone_mark_on_other_object(editor):
    from basemark.project3mf import Project

    first, second = two_object_placements(editor)
    first["stamp"]["height"] = 2
    status, data, _ = preview(editor, first)
    assert status == 200 and json.loads(data)["warnings"]
    assert preview(editor, second)[0] == 200
    # Undo the first placement to the empty state.
    status, _, _ = preview(editor, {"object_id": "2", "stamp": None})
    assert status == 200
    status, data, _ = export(editor)
    assert status == 200
    assert set(Project.load(data, "exported.3mf").manifest["marks"]) == {"3"}


def test_invalid_edit_is_job_wide_and_discard_restores_valid_mark(editor):
    from basemark.project3mf import Project

    first, second = two_object_placements(editor)
    first["stamp"]["height"] = 2
    assert preview(editor, first)[0] == 200
    assert preview(editor, first | {"stamp": first["stamp"] | {"depth": 50}})[0] == 200
    status, data, _ = preview(editor, second)
    assert status == 200
    working = json.loads(data)["working"]
    assert working["2"]["error"] and working["2"]["warnings"]
    assert review(editor)[0] == 400
    assert request(editor, "api/export", {})[0] == 400
    assert preview(editor, first)[0] == 200
    status, data, _ = export(editor)
    assert status == 200
    assert set(Project.load(data, "exported.3mf").manifest["marks"]) == {"2", "3"}


def test_removal_of_saved_mark_survives_recovery_and_exports_alone(editor):
    from basemark.project3mf import Project

    first, _ = two_object_placements(editor)
    assert preview(editor, first)[0] == 200
    status, data, _ = export(editor)
    assert status == 200
    master = Project.load(data, "master.3mf")
    editor.open(master, {})
    status, data, _ = preview(editor, {"object_id": "2", "stamp": None})
    assert status == 200 and json.loads(data)["working"]["2"]["action"] == "remove"
    original_draft = editor.drafts.path
    editor.open(None, {})
    status, data, _ = request(editor, "api/recover", {})
    assert status == 200 and json.loads(data)["working"]["2"]["action"] == "remove"
    status, data, _ = export(editor)
    assert status == 200
    assert Project.load(data, "removed.3mf").manifest["marks"] == {}
    assert master.manifest["marks"].keys() == {"2"}
    assert original_draft.exists()


def test_stale_revision_cannot_replace_another_tabs_edit(editor):
    first, second = two_object_placements(editor)
    stale = editor.version()
    assert preview(editor, first)[0] == 200
    assert preview(editor, second | stale)[0] == 409
    assert review(editor)[0] == 200
    assert preview(editor, first | {"stamp": None})[0] == 200
    assert request(editor, "api/export", {})[0] == 400


def test_unaccepted_or_superseded_preview_never_changes_the_draft(editor):
    first, second = two_object_placements(editor)
    original = editor.version()
    stale = json.loads(request(editor, "api/preview", first)[1])
    latest = json.loads(request(editor, "api/preview", second)[1])
    assert editor.version() == original
    assert not editor.drafts.path.exists()
    assert request(editor, "api/edit", {"ticket": stale["ticket"]})[0] == 409
    status, data, _ = request(editor, "api/edit", {"ticket": latest["ticket"]})
    assert status == 200
    assert json.loads(data)["working"]["2"]["action"] == "absent"
    assert editor.drafts.path.exists()


def test_reopening_same_model_invalidates_old_generation(editor):
    old = editor.version()
    first = placement(editor)
    assert request(editor, "api/model", write_stl(editor.project.objects[0].mesh))[0] == 200
    assert editor.generation != old["generation"]
    assert preview(editor, first | old)[0] == 409


def test_preview_reports_surface_and_fit_finds_largest_valid_text(editor):
    payload = placement(editor)
    rendered = json.loads(preview(editor, payload)[1])
    assert rendered["surface"] == "planar" and rendered["max_slope"] == 0
    status, data, _ = request(editor, "api/fit", payload)
    assert status == 200
    height = json.loads(data)["height"]
    # The demo block's 40 mm wide front leaves room for a large label.
    assert 6 < height <= 12
    fitted = dict(payload, stamp=dict(payload["stamp"], height=height))
    assert preview(editor, fitted)[0] == 200
    long = dict(payload, stamp=dict(payload["stamp"], text="W" * 80))
    status, data, _ = request(editor, "api/fit", long)
    assert status == 400 and "No text size fits" in json.loads(data)["error"]


def test_production_stl_has_no_material_fallback(editor):
    source = write_stl(editor.project.objects[0].mesh)
    status, data, _ = request(editor, "api/model", source, {"X-Filename": "unknown.stl"})
    assert status == 200
    obj = json.loads(data)["objects"][0]
    assert obj["material_suggestion"] == {"value": "", "source": "unknown"}


def test_scripted_placement_requires_explicit_text(editor, tmp_path):
    payload = placement(editor)
    del payload["stamp"]["text"]
    saved = tmp_path / "placement.json"
    saved.write_text(json.dumps(payload))
    output = tmp_path / "marked.3mf"
    assert main(["--demo", "--placement", str(saved), "--output", str(output)]) == 1
    assert not output.exists()


def test_recovery_lists_corrupt_draft_and_accepts_older_selection(editor):
    first = placement(editor)
    assert preview(editor, first)[0] == 200
    good = editor.drafts.path
    editor.open(None, {})
    corrupt = good.parent / "newer.pmdraft"
    corrupt.write_bytes(b"damaged")
    scene = json.loads(request(editor, "api/scene")[1])
    assert scene["drafts"][0]["error"]
    assert scene["drafts"][1]["filename"] == "demo-block.stl"
    assert request(editor, "api/recover", {"draft": scene["drafts"][1]["id"]})[0] == 200
    assert good.exists() and corrupt.exists()


def test_cli_no_replace_race_preserves_the_other_writers_file(tmp_path, monkeypatch):
    import basemark.editor3d as module

    payload = placement(type("Session", (), {"project": demo_project()})())
    saved = tmp_path / "placement.json"
    saved.write_text(json.dumps(payload))
    output = tmp_path / "marked.3mf"
    link = module.os.link

    def other_writer(stage, destination):
        destination.write_bytes(b"other writer")
        link(stage, destination)

    monkeypatch.setattr(module.os, "link", other_writer)
    assert main(["--demo", "--placement", str(saved), "--output", str(output)]) == 1
    assert output.read_bytes() == b"other writer"
    assert not list(tmp_path.glob(".printmark-*"))


def test_export_holds_one_snapshot_while_an_upload_attempt_is_rejected(editor, monkeypatch):
    first = placement(editor)
    assert preview(editor, first)[0] == 200
    assert review(editor)[0] == 200
    ready, release = threading.Event(), threading.Event()
    original = editor.project.export_marks
    results = []

    def blocked(replacements):
        ready.set()
        assert release.wait(4)
        return original(replacements)

    monkeypatch.setattr(editor.project, "export_marks", blocked)
    worker = threading.Thread(target=lambda: results.append(request(editor, "api/export", {})))
    worker.start()
    try:
        assert ready.wait(3)
        assert request(editor, "api/scene")[0] == 200
        assert request(editor, "api/model", b"", {"X-Filename": "later.stl"})[0] == 503
    finally:
        release.set()
        worker.join(5)
    assert results[0][0] == 200
    with ZipFile(io.BytesIO(results[0][1])) as archive:
        assert set(json.loads(archive.read("Metadata/printmark.json"))["marks"]) == {"2"}


def test_vanished_draft_selection_does_not_replace_current_model(editor):
    assert preview(editor, placement(editor))[0] == 200
    previous = editor.drafts.path
    editor.open(editor.project, {})
    scene = json.loads(request(editor, "api/scene")[1])
    assert scene["drafts"][0]["id"] == previous.name
    previous.unlink()
    old = editor.project, editor.version()
    assert request(editor, "api/recover", {"draft": previous.name})[0] == 400
    assert (editor.project, editor.version()) == old


def test_saved_legacy_literal_requires_confirmation_before_export(editor):
    from basemark.project3mf import Project

    original = placement(editor)
    original["stamp"]["text"] = "OLD LABEL"
    assert preview(editor, original)[0] == 200
    status, master, _ = export(editor)
    assert status == 200
    editor.open(Project.load(master, "legacy-master.3mf"), {})
    saved = json.loads(request(editor, "api/scene")[1])["working"]["2"]
    assert saved["confirmation_required"] and saved["stamp"]["text"] == "OLD LABEL"
    assert review(editor)[0] == 400
    confirmed = original | {
        "stamp": original["stamp"]
        | {
            "text_mode": "custom",
            "material_confirmed": True,
        }
    }
    assert preview(editor, confirmed)[0] == 200
    status, updated, _ = export(editor)
    assert status == 200
    stamp = Project.load(updated, "confirmed.3mf").manifest["marks"]["2"]["stamp"]
    assert stamp["text"] == "OLD LABEL" and stamp["material_confirmed"]


def test_checkpoint_disk_io_does_not_hold_scene_or_replace_a_new_generation(editor, monkeypatch):
    import threading

    from basemark.drafts import DraftStore

    source = placement(editor)
    _, payload, _ = request(editor, "api/preview", source)
    ticket = json.loads(payload)["ticket"]
    previous = editor.drafts
    real_save = previous.save
    writing, release = threading.Event(), threading.Event()

    def blocked_save(project, pending):
        writing.set()
        assert release.wait(10)
        real_save(project, pending)

    monkeypatch.setattr(previous, "save", blocked_save)
    version = editor.version()
    responses = []
    worker = threading.Thread(
        target=lambda: responses.append(request(editor, "api/edit", {"ticket": ticket} | version))
    )
    worker.start()
    try:
        assert writing.wait(4)
        status, scene, _ = request(editor, "api/scene")
        assert status == 200 and json.loads(scene)["recovery_status"] == "unsaved changes"
        mesh = write_stl(editor.project.objects[0].mesh)
        version = editor.version()
        headers = {
            "X-Filename": "fresh.stl",
            "X-Generation": version["generation"],
            "X-Revision": str(version["revision"]),
        }
        assert request(editor, "api/model", mesh, headers=headers)[0] == 200
    finally:
        release.set()
        worker.join(10)
    assert responses[0][0] == 409
    assert editor.project.filename == "fresh.stl"
    assert DraftStore.load(previous.path)[1]["2"] == source["stamp"]


def test_browser_launch_failure_keeps_manual_loopback_url(tmp_path, monkeypatch, capsys):
    import basemark.editor3d as editor_module

    monkeypatch.setattr(editor_module.webbrowser, "open", lambda _url: False)
    monkeypatch.setattr(editor_module.EditorServer, "serve_forever", lambda _self: None)
    assert main(["--demo", "--recovery-dir", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "http://127.0.0.1:" in output
    assert "Open the local URL" in output
