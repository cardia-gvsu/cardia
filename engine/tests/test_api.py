"""The local engine API (PLAN.md §6, §10): contract, local-only access, jobs, results, layers, heart numbers.

These run the engine in mock mode (fake analysis, no model files or lab data), so they run in CI.
test_api_golden.py runs the real analysis through the API against the golden set.
"""

import io
import os
import stat

import numpy as np
import pytest
from apiutil import AUTH, TOKEN, UI, make_client, scan, upload, wait
from fastapi.testclient import TestClient
from PIL import Image

from cardia_api.__main__ import write_engine_file
from cardia_api.openapi import main as openapi_main
from cardia_api.schemas import Layer

V1_LAYERS = ("holes_uncertain", "filled", "c_borderline", "c_stain_missing")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with make_client(tmp_path_factory.mktemp("engine"), max_upload_bytes=2**20) as c:
        yield c


@pytest.fixture(scope="module")
def heart_206(client):
    """Two slices of heart 206 and an unnamed PNG, analysed once for the tests below."""
    job = upload(client, [("206IS89mg.tif", scan(1)), ("206IS95.5mg.tif", scan(2)), ("odd name.png", scan(3, "PNG"))])
    return wait(client, job["job_id"])


def test_the_published_contract_and_web_types_are_up_to_date():
    assert openapi_main(["--check"]) == 0, "run: uv run python -m cardia_api.openapi"


def test_health_needs_no_token(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "api_version": r.json()["api_version"],
        "pipeline_version": "mock",
        "mock": True,
    }


def test_every_other_route_needs_the_token(client):
    assert client.get("/api/v1/engine").status_code == 401
    assert client.get("/api/v1/engine", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/v1/slices").status_code == 401
    assert client.post("/api/v1/jobs", files=[("files", ("a.tif", scan()))]).status_code == 401
    info = client.get("/api/v1/engine", headers=AUTH).json()
    assert [m["key"] for m in info["methods"]] == ["a", "b", "c"]
    assert {m["key"]: m["range_shown"] for m in info["methods"]} == {"a": True, "b": True, "c": False}
    assert {m["key"]: m["kind"] for m in info["methods"]} == {
        "a": "machine_learning",
        "b": "machine_learning",
        "c": "colour_rule",
    }
    assert [layer["key"] for layer in info["layers"]] == [layer.value for layer in Layer]


def test_other_web_pages_and_host_names_are_refused(client):
    evil = {**AUTH, "Origin": "https://evil.example"}
    assert client.get("/api/v1/engine", headers=evil).status_code == 403
    assert client.post("/api/v1/jobs", headers=evil, files=[("files", ("a.tif", scan()))]).status_code == 403
    assert client.get("/api/v1/health", headers={"Host": "evil.example"}).status_code == 400  # DNS rebinding
    r = client.get("/api/v1/engine", headers={**AUTH, "Origin": UI})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == UI
    pre = client.options(
        "/api/v1/jobs",
        headers={
            "Origin": UI,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert pre.status_code == 200 and "authorization" in pre.headers["access-control-allow-headers"].lower()


def test_a_job_analyses_every_slice(client, heart_206):
    job = heart_206
    assert job["state"] == "done" and job["progress"] == 1.0
    assert job["counts"] == {"total": 3, "queued": 0, "running": 0, "done": 3, "failed": 0, "cancelled": 0}
    a, b, c = job["slices"]
    assert (a["heart_id"], a["weight_mg"], b["weight_mg"]) == ("206", 89.0, 95.5)
    assert (c["heart_id"], c["weight_mg"]) == ("odd name", None)
    s = client.get(f"/api/v1/slices/{a['slice_id']}", headers=AUTH).json()
    assert s["mock"] and s["pipeline_version"] == "mock" and s["dpi"] == [1200.0, 1200.0]
    assert s["mm2_per_px"] == pytest.approx((25.4 / 1200) ** 2)
    assert s["tissue"]["tissue_mm2"] == pytest.approx(s["tissue"]["tissue_px"] * s["mm2_per_px"])
    assert all(10 < s[f"method_{m}"]["dead_pct"] < 60 for m in "abc")
    assert s["method_a"]["dead_mg"] == pytest.approx(s["method_a"]["dead_pct"] / 100 * 89.0)
    assert s["method_b"]["dead_mg"] == pytest.approx(s["method_b"]["dead_pct"] / 100 * 89.0)
    assert [s[f"method_{m}"]["range"]["shown"] for m in "abc"] == [True, True, False]
    assert s["method_a"]["range"]["high_pct"] == pytest.approx(s["method_a"]["dead_pct"] + s["method_a"]["border_pct"])
    assert s["qc_flags"] == ["holes_removed"] and s["layers"] == [k.value for k in Layer if k not in V1_LAYERS]
    assert client.get(f"/api/v1/slices/{c['slice_id']}", headers=AUTH).json()["qc_flags"] == [
        "unvalidated_input",
        "holes_removed",
    ]
    listed = {r["slice_id"] for r in client.get("/api/v1/slices", headers=AUTH).json()}
    assert {a["slice_id"], b["slice_id"], c["slice_id"]} <= listed


def test_layers_are_pngs_the_ui_can_overlay(client, heart_206):
    sid = heart_206["slices"][0]["slice_id"]
    expected_mode = {"photo": "RGB", "mask": "LA", "heatmap": "RGBA"}
    for layer in client.get("/api/v1/engine", headers=AUTH).json()["layers"]:
        if layer["key"] in V1_LAYERS:
            assert client.get(f"/api/v1/slices/{sid}/layers/{layer['key']}", headers=AUTH).status_code == 404
            continue
        r = client.get(f"/api/v1/slices/{sid}/layers/{layer['key']}", headers=AUTH)
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        assert "immutable" in r.headers["cache-control"]
        im = Image.open(io.BytesIO(r.content))
        assert im.size == (200, 220) and im.mode == expected_mode[layer["kind"]], layer["key"]
    dead = np.asarray(Image.open(io.BytesIO(client.get(f"/api/v1/slices/{sid}/layers/a_dead", headers=AUTH).content)))
    s = client.get(f"/api/v1/slices/{sid}", headers=AUTH).json()
    assert (dead[..., 1] > 0).sum() == s["method_a"]["dead_px"]


def test_problem_files_fail_alone(client):
    job = upload(
        client,
        [
            ("notes.txt", b"hello"),
            ("207IS80mg.tif", scan(10)),
            ("copy.tif", scan(10)),
            ("broken.tif", b"not an image"),
            ("huge.tif", b"0" * (2**20 + 1)),
        ],
    )
    job = wait(client, job["job_id"])
    codes = [s["error"] and s["error"]["code"] for s in job["slices"]]
    assert codes == ["unsupported_file", None, "duplicate", "unreadable_image", "file_too_large"]
    assert job["state"] == "done" and job["counts"]["done"] == 1 and job["counts"]["failed"] == 4


def test_the_same_scan_is_not_analysed_twice(client, heart_206):
    again = wait(client, upload(client, [("206IS89mg.tif", scan(1))])["job_id"])
    assert again["slices"][0]["cached"] is True
    assert again["slices"][0]["slice_id"] == heart_206["slices"][0]["slice_id"]
    renamed = wait(client, upload(client, [("206IS90mg.tif", scan(1))])["job_id"])  # new weight: a new result
    assert renamed["slices"][0]["cached"] is False
    assert renamed["slices"][0]["slice_id"] != heart_206["slices"][0]["slice_id"]


def test_cancel_stops_the_slices_not_yet_started(tmp_path):
    with make_client(tmp_path, workers=1, mock_delay_s=0.3) as c:
        job = upload(c, [(f"208IS{i}0mg.tif", scan(20 + i)) for i in range(1, 5)])
        r = c.post(f"/api/v1/jobs/{job['job_id']}/cancel", headers=AUTH)
        assert r.status_code == 200 and r.json()["state"] == "cancelled"
        job = wait(c, job["job_id"])
        assert job["state"] == "cancelled"
        assert job["counts"]["cancelled"] >= 3 and job["counts"]["failed"] == 0
        assert job["counts"]["done"] + job["counts"]["cancelled"] == 4


def test_heart_numbers_come_from_the_slices(client, heart_206):
    a, b, c = (s["slice_id"] for s in heart_206["slices"])
    sa, sb = (client.get(f"/api/v1/slices/{x}", headers=AUTH).json() for x in (a, b))
    r = client.post("/api/v1/hearts/summary", headers=AUTH, json={"slices": [{"slice_id": a}, {"slice_id": b}]})
    h = r.json()
    assert r.status_code == 200 and h["heart_id"] == "206" and h["weighting"] == "slice_weight" and h["flags"] == []
    for m in "bc":
        want = (sa[f"method_{m}"]["dead_pct"] * 89 + sb[f"method_{m}"]["dead_pct"] * 95.5) / (89 + 95.5)
        assert h[f"method_{m}"]["dead_pct"] == pytest.approx(want)
    assert h["total_weight_mg"] == 184.5 and h["method_c"]["range"]["shown"] is False

    typed = {"slices": [{"slice_id": a, "weight_mg": 100}, {"slice_id": b}]}
    assert client.post("/api/v1/hearts/summary", headers=AUTH, json=typed).json()["total_weight_mg"] == 195.5

    mixed = client.post("/api/v1/hearts/summary", headers=AUTH, json={"slices": [{"slice_id": a}, {"slice_id": c}]})
    assert mixed.json()["weighting"] == "tissue_area"
    assert mixed.json()["flags"] == ["weights_missing", "mixed_heart_ids"]
    assert mixed.json()["method_a"]["dead_mg"] is None

    def post(body):
        return client.post("/api/v1/hearts/summary", headers=AUTH, json=body).status_code

    assert post({"slices": [{"slice_id": a}, {"slice_id": a}]}) == 422
    assert post({"slices": [{"slice_id": "0" * 24}]}) == 404
    assert post({"slices": []}) == 422
    assert post({"slices": [{"slice_id": a, "weight_mg": -1}]}) == 422


def test_unknown_or_malformed_ids(client):
    assert client.get(f"/api/v1/jobs/{'0' * 32}", headers=AUTH).status_code == 404
    assert client.post(f"/api/v1/jobs/{'0' * 32}/cancel", headers=AUTH).status_code == 404
    assert client.get(f"/api/v1/slices/{'0' * 24}", headers=AUTH).status_code == 404
    assert client.get(f"/api/v1/slices/{'0' * 24}/layers/tissue", headers=AUTH).status_code == 404
    assert client.get("/api/v1/slices/..%2F..%2Fetc", headers=AUTH).status_code in (404, 422)
    assert client.get(f"/api/v1/slices/{'0' * 24}/layers/secret", headers=AUTH).status_code == 422


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_the_engine_file_is_readable_only_by_its_owner(tmp_path):
    path = tmp_path / "engine.json"
    write_engine_file(path, "http://127.0.0.1:8765", "secret")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_results_stored_before_pipeline_0_5_still_open(tmp_path):
    """Pipelines 0.3.0 and 0.4.0 stored the retired a* cut as "method_b" (with its own tissue_px) and 0.4.0 also
    Method C. Their results still open, with method_b null and neither shown; their hearts are summarised with
    Method A only (2026-11-24)."""
    import json

    with make_client(tmp_path) as c:
        job = wait(c, upload(c, [("401IS90mg.tif", scan(seed=41)), ("401IS100mg.tif", scan(seed=42))])["job_id"])
        ids = [s["slice_id"] for s in job["slices"]]
        for sid in ids:  # make them look like results of pipeline 0.4.0
            p = tmp_path / "slices" / sid / "result.json"
            r = json.loads(p.read_text())
            r["method_b"] |= {"tissue_px": 1000, "tissue_mm2": None}
            r["method_c"] = dict(r["method_b"])
            r["layers"] += ["b_tissue", "c_dead", "c_borderline", "c_hue"]
            p.write_text(json.dumps(r))
        for sid in ids:
            got = c.get(f"/api/v1/slices/{sid}", headers=AUTH)
            assert got.status_code == 200, got.text
            body = got.json()
            assert body["method_b"] is None and body["method_c"] is None
            assert not any(k.startswith(("b_", "c_")) for k in body["layers"])
            assert c.get(f"/api/v1/slices/{sid}/layers/b_dead", headers=AUTH).status_code == 404
        key = job["slices"][0]["heart_key"]
        heart = c.get(f"/api/v1/hearts/{key}", headers=AUTH).json()
        assert heart["summary"]["method_b"] is None and heart["summary"]["method_c"] is None
        assert heart["summary"]["method_a"]["dead_pct"] is not None
        assert all(s["method_b_dead_pct"] is None and s["method_c_dead_pct"] is None for s in heart["slices"])
        methods = c.get(f"/api/v1/hearts/{key}/methods", headers=AUTH).json()
        assert [m["method"] for m in methods] == ["a"]
        assert c.get(f"/api/v1/hearts/{key}/slices.csv", headers=AUTH).status_code == 200
        assert c.get(f"/api/v1/hearts/{key}/export.zip", headers=AUTH).status_code == 200


def test_results_stored_by_pipeline_0_5_show_the_stain_ratio_as_method_c(tmp_path):
    """Pipeline 0.5.x stored the stain ratio as "method_b", with layers b_dead, b_borderline, b_stain_missing.
    Since 0.6.0 they show as Method C (the layer files keep their names on disk) and Method B is null until the
    scan is re-imported (2026-11-25)."""
    import json

    with make_client(tmp_path) as c:
        job = wait(c, upload(c, [("402IS90mg.tif", scan(seed=43)), ("402IS100mg.tif", scan(seed=44))])["job_id"])
        ids = [s["slice_id"] for s in job["slices"]]
        stain = {}
        for sid in ids:  # make them look like results of pipeline 0.5.0
            folder = tmp_path / "slices" / sid
            r = json.loads((folder / "result.json").read_text())
            r["method_c"] |= {"borderline_pct": 5.0, "borderline_px": 100}
            for name in ("c_borderline", "c_stain_missing"):
                (folder / f"{name}.png").write_bytes((folder / "c_dead.png").read_bytes())
            stain[sid] = r["method_c"]
            r["method_b"] = r.pop("method_c")
            for new, old in (
                ("c_dead", "b_dead"),
                ("c_borderline", "b_borderline"),
                ("c_stain_missing", "b_stain_missing"),
            ):
                (folder / f"{old}.png").write_bytes((folder / f"{new}.png").read_bytes())
                (folder / f"{new}.png").unlink()
            (folder / "b_unsure.png").unlink()
            (folder / "b_probability.png").unlink()
            r["layers"] = [k for k in r["layers"] if not k.startswith(("b_", "c_"))]
            r["layers"] += ["b_dead", "b_borderline", "b_stain_missing"]
            (folder / "result.json").write_text(json.dumps(r))
        for sid in ids:
            body = c.get(f"/api/v1/slices/{sid}", headers=AUTH).json()
            assert body["method_b"] is None and body["method_c"] == stain[sid]
            assert [k for k in body["layers"] if k.startswith(("b_", "c_"))] == [
                "c_dead",
                "c_borderline",
                "c_stain_missing",
            ]
            got = c.get(f"/api/v1/slices/{sid}/layers/c_dead", headers=AUTH)
            assert got.status_code == 200 and got.content == (tmp_path / "slices" / sid / "b_dead.png").read_bytes()
            assert c.get(f"/api/v1/slices/{sid}/layers/b_dead", headers=AUTH).status_code == 404
        key = job["slices"][0]["heart_key"]
        heart = c.get(f"/api/v1/hearts/{key}", headers=AUTH).json()
        assert heart["summary"]["method_b"] is None and heart["summary"]["method_c"]["dead_pct"] is not None
        methods = c.get(f"/api/v1/hearts/{key}/methods", headers=AUTH).json()
        assert [m["method"] for m in methods] == ["a", "c"]


def test_scans_measured_by_cardia_v1_are_measured_again(tmp_path, monkeypatch):
    """After the upgrade to pipeline 2, a library scan is analysed again from its stored image; the new result takes the
    old one's place in the heart and keeps the typed weight."""
    import json

    from cardia_api import app as app_module

    with make_client(tmp_path) as c:
        job = wait(c, upload(c, [("403IS90mg.tif", scan(seed=45)), ("403IS100mg.tif", scan(seed=46))])["job_id"])
        key, ids = job["slices"][0]["heart_key"], [s["slice_id"] for s in job["slices"]]
        body = {"slices": [{"slice_id": ids[1]}, {"slice_id": ids[0], "weight_mg": 77}]}
        assert c.patch(f"/api/v1/hearts/{key}", headers=AUTH, json=body).status_code == 200
    for sid in ids:
        p = tmp_path / "slices" / sid / "result.json"
        p.write_text(json.dumps(json.loads(p.read_text()) | {"pipeline_version": "0.7.0", "mock": False}))
    submitted = []
    monkeypatch.setattr(
        app_module.JobManager, "submit", lambda self, entries, source="upload": submitted.extend(entries)
    )
    monkeypatch.setattr(app_module.JobManager, "start", lambda self: None)
    monkeypatch.setattr(app_module.JobManager, "stop", lambda self: None)
    from cardia_api.settings import Settings

    with TestClient(app_module.create_app(Settings(data_dir=tmp_path, token=TOKEN, allowed_hosts=("testserver",)))):
        pass
    assert [(e.file_name, e.heart_id, e.typed_weight_mg) for e in submitted] == [
        ("403IS100mg.tif", "403", None),
        ("403IS90mg.tif", "403", 77),
    ]
    assert not {e.slice_id for e in submitted} & set(ids)
