"""Heart numbers and heart records for the API, from stored slice results and the library."""

from datetime import datetime, timedelta

from ttc_pipeline import heart_numbers

from .catalog import dead_range
from .library import TRASH_DAYS
from .schemas import Heart, HeartSummary
from .store import Store


class MixedVersions(Exception):
    """The slices were analysed with different pipeline versions or models, so they can't be combined."""


def _nan(x):
    return float("nan") if x is None else x


def _row(r: dict, weight_mg: float | None) -> dict:
    row = {"weight_mg": weight_mg, "tissue_px": r["tissue"]["tissue_px"]}
    for m in "abc":
        x = r.get(f"method_{m}") or {}
        row |= {f"{m}_{k}_pct": _nan(x.get(f"{k}_pct")) for k in ("dead", "border", "unsure")}
    return row


def summarise(results: list[dict], weights: list[float | None], heart_id: str | None = None) -> HeartSummary:
    """Heart numbers (PLAN.md §2g) from slice results and each slice's weight (None if unknown)."""
    if len({(r["pipeline_version"], r["models_manifest_sha256"]) for r in results}) > 1:
        raise MixedVersions("These slices were analysed with different pipeline versions or models.")
    hn = heart_numbers([_row(r, w) for r, w in zip(results, weights, strict=True)])
    has_b = all(r["method_b"] is not None for r in results)
    has_c = all(r.get("method_c") is not None for r in results)
    flags = list(hn.flags) + (["mixed_heart_ids"] if len({r["heart_id"] for r in results}) > 1 else [])
    pct = hn.pct

    def learned(m: str, dead_mg: float | None) -> dict:
        return {
            "dead_pct": pct[f"{m}_dead_pct"],
            "dead_mg": dead_mg,
            "border_pct": pct[f"{m}_border_pct"],
            "unsure_pct": pct[f"{m}_unsure_pct"],
            "range": dead_range(m, pct[f"{m}_dead_pct"], pct[f"{m}_border_pct"]),
        }

    return HeartSummary(
        heart_id=heart_id or results[0]["heart_id"],
        slice_ids=[r["slice_id"] for r in results],
        weighting=hn.weighting,
        total_weight_mg=hn.total_weight_mg,
        flags=flags,
        pipeline_version=results[0]["pipeline_version"],
        models_manifest_sha256=results[0]["models_manifest_sha256"],
        mock=results[0]["mock"],
        method_a=learned("a", hn.a_dead_mg),
        method_b=learned("b", hn.b_dead_mg) if has_b else None,
        method_c={"dead_pct": pct["c_dead_pct"], "dead_mg": hn.c_dead_mg, "range": dead_range("c", None, None)}
        if has_c
        else None,
    )


def heart_record(heart: dict, store: Store) -> Heart:
    """A library heart (Library.get_heart) with its slices' numbers and the heart numbers."""
    slices, results, weights = [], [], []
    for s in heart["slices"]:
        r = store.read_result(s["slice_id"])
        if r is None:  # the result folder was removed by hand: leave the slice out
            continue
        typed = s["typed_weight_mg"]
        weight = typed if typed is not None else r["weight_mg"]
        source = "typed" if typed is not None else ("file_name" if r["weight_mg"] is not None else None)
        slices.append(
            {
                "slice_id": r["slice_id"],
                "position": s["position"],
                "file_name": r["file_name"],
                "weight_mg": weight,
                "weight_source": source,
                "method_a_dead_pct": r["method_a"]["dead_pct"],
                "method_b_dead_pct": (r["method_b"] or {}).get("dead_pct"),
                "method_c_dead_pct": (r.get("method_c") or {}).get("dead_pct"),
                "qc_flags": r["qc_flags"],
            }
        )
        results.append(r)
        weights.append(weight)
    try:
        summary = summarise(results, weights, heart["label"]) if results else None
    except MixedVersions:
        summary = None
    deleted = heart["deleted_at"]
    purge = (datetime.fromisoformat(deleted) + timedelta(days=TRASH_DAYS)).isoformat() if deleted else None
    fields = {k: v for k, v in heart.items() if k != "slices"}
    return Heart.model_validate({**fields, "purge_after": purge, "slices": slices, "summary": summary})
