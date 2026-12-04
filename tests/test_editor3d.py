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
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode()
    req = urllib.request.Request(server.url + route, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), exc.headers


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
    status, data, _ = request(editor, "api/preview", payload)
    assert status == 200
    preview = json.loads(data)
    assert preview["thickness"] == pytest.approx(40)
    assert preview["mesh"]["triangles"]
    status, data, headers = request(editor, "api/export", payload)
    assert status == 200 and headers["Content-Type"] == "model/3mf"
    with ZipFile(io.BytesIO(data)) as archive:
        assert "Metadata/printmark.json" in archive.namelist()
    assert source["3D/3dmodel.model"] != editor.project.entries["3D/3dmodel.model"]
    assert source["3D/3dmodel.model"].count(b"<object ") == 2
    # Exporting again replaces the draft stamp rather than accumulating cutters.
    request(editor, "api/export", payload)
    assert (
        len(
            editor.project.root.find(
                "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}resources"
            )
        )
        == 3
    )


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
        status, data, _ = request(editor, "api/export", invalid)
        assert status == 400 and json.loads(data)["error"]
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
    assert request(editor, "api/preview", payload)[0] == 200
    snapshot = editor.drafts.path
    project, pending = DraftStore.load(snapshot)
    assert project.filename == "demo-block.stl"
    assert pending[payload["object_id"]] == payload["stamp"]
    # A fresh server sees the earlier draft and restores the pending text/anchor.
    old_store = editor.drafts
    editor.project = None
    editor.pending = {}
    editor.drafts = DraftStore(old_store.directory)
    status, data, _ = request(editor, "api/scene")
    assert status == 200 and json.loads(data)["recovery_available"]
    status, data, _ = request(editor, "api/recover", {})
    assert status == 200
    assert json.loads(data)["marks"][payload["object_id"]]["stamp"] == payload["stamp"]
    status, data, _ = request(editor, "api/export", payload)
    assert status == 200
    from basemark.project3mf import Project

    exported = Project.load(data, "marked.3mf")
    assert exported.manifest["marks"][payload["object_id"]]["stamp"] == payload["stamp"]
    assert "Metadata/printmark-recovery.json" not in exported.entries
    assert snapshot.exists()  # Recovery never destroys the previous session.


def test_invalid_preview_preserves_last_valid_recovery(editor):
    payload = placement(editor)
    assert request(editor, "api/preview", payload)[0] == 200
    saved = editor.drafts.path.read_bytes()
    invalid = payload | {"stamp": payload["stamp"] | {"depth": 50}}
    assert request(editor, "api/preview", invalid)[0] == 400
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
    assert request(editor, "api/preview", payload)[0] == 200
    saved = editor.drafts.path.read_bytes()

    def unavailable(*_args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(drafts.os, "replace", unavailable)
    changed = payload | {"stamp": payload["stamp"] | {"text": "PETG"}}
    status, data, _ = request(editor, "api/preview", changed)
    assert status == 200 and "disk unavailable" in json.loads(data)["recovery_error"]
    assert editor.drafts.path.read_bytes() == saved
    assert not list(editor.drafts.directory.glob(".draft-*"))


def test_export_includes_pending_placements_on_other_objects(editor):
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
    editor.project = Project(
        editor.project.entries
        | {
            ROOT_MODEL: xml_bytes(root),
            CONFIG: xml_bytes(config),
        },
        "two-objects.3mf",
    )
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
    assert request(editor, "api/preview", first)[0] == 200
    assert request(editor, "api/preview", second_payload)[0] == 200
    status, data, _ = request(editor, "api/export", second_payload)
    assert status == 200
    restored = Project.load(data, "exported.3mf")
    assert set(restored.manifest["marks"]) == {"2", "3"}
    assert restored.manifest["marks"]["3"]["stamp"]["text"] == "PETG"
    assert editor.project.filename == "two-objects.3mf"


def test_preview_reports_surface_and_fit_finds_largest_valid_text(editor):
    payload = placement(editor)
    preview = json.loads(request(editor, "api/preview", payload)[1])
    assert preview["surface"] == "planar" and preview["max_slope"] == 0
    status, data, _ = request(editor, "api/fit", payload)
    assert status == 200
    height = json.loads(data)["height"]
    # The demo block's 40 mm wide front leaves room for a large label.
    assert 6 < height <= 12
    fitted = dict(payload, stamp=dict(payload["stamp"], height=height))
    assert request(editor, "api/preview", fitted)[0] == 200
    long = dict(payload, stamp=dict(payload["stamp"], text="W" * 80))
    status, data, _ = request(editor, "api/fit", long)
    assert status == 400 and "No text size fits" in json.loads(data)["error"]
