"""A heart holds each scan once: importing it again after a pipeline update replaces the old result (heart 210 on
the public site had every slice twice, two pipeline versions mixed, and so no heart numbers)."""

import json
import shutil

from apiutil import AUTH, make_client, scan, upload, wait

NAMES = ["210IS67mg.tif", "210IS109mg.tif"]


def heart(client):
    (h,) = client.get("/api/v1/hearts", headers=AUTH).json()
    return h


def import_two(client):
    wait(client, upload(client, [(name, scan(i)) for i, name in enumerate(NAMES)])["job_id"])


def make_old(data_dir, slice_id, new_id):
    """The slice as an earlier pipeline left it: another slice ID and version, the same image."""
    folder = data_dir / "slices"
    shutil.copytree(folder / slice_id, folder / new_id)
    path = folder / new_id / "result.json"
    r = json.loads(path.read_text())
    path.write_text(
        json.dumps(r | {"slice_id": new_id, "pipeline_version": "old", "analysed_at": "2026-11-26T10:00:00+00:00"})
    )


def test_importing_again_after_an_update_replaces_the_old_results(tmp_path):
    with make_client(tmp_path) as client:
        import_two(client)
        new = [s["slice_id"] for s in heart(client)["slices"]]
        old = ["a" * 24, "b" * 24]
        for n, o in zip(new, old, strict=True):
            make_old(tmp_path, n, o)
        with client.app.state.library._tx() as db:  # the heart as it was before the update, one weight typed
            for n, o in zip(new, old, strict=True):
                db.execute("UPDATE heart_slices SET slice_id = ? WHERE slice_id = ?", (o, n))
            db.execute("UPDATE heart_slices SET typed_weight_mg = 70 WHERE slice_id = ?", (old[0],))
        # Imported again in the other order: the heart keeps its own order.
        wait(client, upload(client, [(NAMES[1], scan(1)), (NAMES[0], scan(0))])["job_id"])
        h = heart(client)
        assert [s["slice_id"] for s in h["slices"]] == new
        assert [s["weight_mg"] for s in h["slices"]] == [70, 109]
        assert h["summary"] is not None


def test_a_heart_that_already_has_repeats_is_repaired_at_start(tmp_path):
    with make_client(tmp_path) as client:
        import_two(client)
        new = [s["slice_id"] for s in heart(client)["slices"]]
        old = ["a" * 24, "b" * 24]
        key = heart(client)["heart_key"]
        with client.app.state.library._tx() as db:
            for i, (n, o) in enumerate(zip(new, old, strict=True)):
                make_old(tmp_path, n, o)
                db.execute("UPDATE heart_slices SET position = ? WHERE slice_id = ?", (i + 2, n))
                db.execute(
                    "INSERT INTO heart_slices (slice_id, heart_key, position, typed_weight_mg, added_at) "
                    "VALUES (?, ?, ?, ?, '2026-11-26')",
                    (o, key, i, 70 if i == 0 else None),
                )
        broken = heart(client)
        assert len(broken["slices"]) == 4 and broken["summary"] is None
    with make_client(tmp_path) as client:
        h = heart(client)
        assert [(s["slice_id"], s["position"]) for s in h["slices"]] == [(new[0], 0), (new[1], 1)]
        assert [s["weight_mg"] for s in h["slices"]] == [70, 109]
        assert h["summary"] is not None
        assert all(client.app.state.library.membership(o) is None for o in old)
        assert (tmp_path / "slices" / old[0] / "result.json").exists()  # taken out of the heart, not deleted
