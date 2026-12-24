"""The API's worker processes give the golden set's numbers and masks, by the same rules as test_golden.py."""

import csv
import io
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from make_golden import GOLDEN, MASKS
from PIL import Image

from cardia_api.app import create_app
from cardia_api.settings import Settings

TOKEN = "golden-" + "x" * 32
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_the_api_reproduces_the_golden_set(scans, models, tmp_path):
    with open(GOLDEN / "per_slice.csv", newline="") as f:
        golden = {r["file"]: r for r in csv.DictReader(f)}
    settings = Settings(data_dir=tmp_path, token=TOKEN, allowed_hosts=("testserver",))
    with TestClient(create_app(settings)) as client:
        names = [n for n in scans if n.startswith(("109", "206"))]  # one heart of each kind; test_golden.py does all
        files = [("files", (name, scans[name].read_bytes())) for name in names]
        job = client.post("/api/v1/jobs", headers=AUTH, files=files).json()
        while job["finished_at"] is None:
            time.sleep(0.2)
            job = client.get(f"/api/v1/jobs/{job['job_id']}", headers=AUTH).json()
        assert job["counts"]["done"] == len(names) == 7, job
        for entry in job["slices"]:
            name, sid = entry["file_name"], entry["slice_id"]
            want = golden[name]
            got = client.get(f"/api/v1/slices/{sid}", headers=AUTH).json()
            assert ";".join(got["qc_flags"]) == want["qc_flags"], name
            for m, key in (
                ("a", "dead"),
                ("a", "border"),
                ("a", "unsure"),
                ("b", "dead"),
                ("b", "border"),
                ("c", "dead"),
            ):
                assert abs(got[f"method_{m}"][f"{key}_pct"] - float(want[f"{m}_{key}_pct"])) <= 0.1, (name, m, key)
            a = got["method_a"]
            assert a["range"] == {
                "low_pct": a["dead_pct"],
                "high_pct": pytest.approx(a["dead_pct"] + a["border_pct"]),
                "shown": True,
            }
            for k in MASKS:
                png = client.get(f"/api/v1/slices/{sid}/layers/{k}", headers=AUTH).content
                mask = np.asarray(Image.open(io.BytesIO(png)))[..., 1] > 0
                ref = np.asarray(Image.open(GOLDEN / "masks" / f"{name[:-4]}_{k}.png")) > 0
                assert (mask ^ ref).sum() <= max(0.01 * (mask | ref).sum(), 20), (name, k)
