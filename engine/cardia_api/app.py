"""The engine's HTTP API (PLAN.md §6). Every route is under /api/v1; the contract is `openapi.json`."""

import json
import logging
import os
import re
import tempfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Path, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import TypeAdapter, ValidationError
from starlette.background import BackgroundTask
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from ttc_pipeline import PIPELINE_VERSION, ColourRule, ModelFiles, parse_name

from . import API_VERSION, demo
from .backup import BadBackup, restore_backup, write_backup
from .catalog import LAYERS, METHOD_LETTERS, METHODS_MARK, methods
from .export import hearts_csv, methods_paragraphs, safe_name, slices_csv, write_bundle
from .hearts import MixedVersions, heart_record, summarise
from .jobs import Entry, JobManager
from .library import Library
from .mock import MOCK_PIPELINE_VERSION
from .schemas import (
    AppSettings,
    DemoHeart,
    EngineInfo,
    ErrorResponse,
    Health,
    Heart,
    HeartSummary,
    HeartSummaryRequest,
    HeartUpdate,
    Job,
    Layer,
    LearnProgressDoc,
    MethodsParagraph,
    RestoreReport,
    SliceResult,
    StudySet,
    SyncNewWorkspace,
    SyncSignIn,
    SyncStatus,
    SyncWorkspaceChoice,
    UploadMeta,
    WatchStatus,
)
from .security import OriginGuard, require_token
from .settings import ACCEPTED_SUFFIXES, Settings
from .store import FileTooLarge, Store
from .study_set import load as load_study_set
from .sync import CloudError, MemoryBackend, NotConfigured, SupabaseBackend, SyncService
from .watch import Watcher
from .worker import model_files

JobId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
SliceId = Annotated[str, Path(pattern=r"^[0-9a-f]{24}$")]
HeartKey = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
NOT_FOUND = {404: {"model": ErrorResponse}}
CSV = {200: {"content": {"text/csv": {}}, "description": 'CSV, UTF-8, decimal point "."'}}
log = logging.getLogger("cardia.app")
_META = TypeAdapter(list[UploadMeta])


def create_app(settings: Settings) -> FastAPI:
    """Build the app. Outside mock mode this checks every model file first, so a bad one stops the launch."""
    models = None if settings.mock else ModelFiles.check(settings.models_dir)
    rule = models.rule if models else ColourRule.load(settings.models_dir)
    pipeline_version = MOCK_PIPELINE_VERSION if settings.mock else PIPELINE_VERSION
    manifest_sha256 = models.manifest_sha256 if models else None
    store = Store(settings.data_dir)
    library = Library(settings.data_dir / "library.sqlite3")

    def file_slice(e: Entry) -> str:
        """File a finished slice into its heart, in place of an earlier result of the same scan."""

        def same_scan(slice_id: str) -> bool:
            r = store.read_result(slice_id)
            return r is not None and r["image_sha256"] == e.image_sha256

        return library.add_slice(e.slice_id, e.heart_id, e.typed_weight_mg, same_scan)

    def scan_of(slice_id: str) -> tuple[str, tuple] | None:
        """A stored slice's image and its rank among results of that image: this pipeline's first, then the newest."""
        r = store.read_result(slice_id)
        if r is None:
            return None
        current = (r["pipeline_version"], r["models_manifest_sha256"]) == (pipeline_version, manifest_sha256)
        return r["image_sha256"], (current, r["analysed_at"])

    manager = JobManager(settings, store, pipeline_version, manifest_sha256, on_done=file_slice)
    info = EngineInfo(
        api_version=API_VERSION,
        pipeline_version=pipeline_version,
        mock=settings.mock,
        models_manifest_sha256=manifest_sha256,
        models=model_files(models.files) if models else [],
        methods=methods(rule),
        layers=LAYERS,
        accepted_extensions=list(ACCEPTED_SUFFIXES),
        max_upload_mb=settings.max_upload_bytes // 2**20,
        workers=settings.workers,
    )

    def ingest(index: int, name: str, src, meta: UploadMeta | None, seen: dict) -> Entry:
        """One file of an import: checked, copied into the store by content, and given its slice ID."""
        name = re.split(r"[\\/]", name or "")[-1] or f"file-{index + 1}"
        heart_id, weight = parse_name(name)
        entry = Entry(index=index, file_name=name, heart_id=heart_id, weight_mg=weight)
        if meta is not None:
            entry.heart_id = meta.heart_id or heart_id
            if meta.weight_mg is not None:
                entry.weight_mg = entry.typed_weight_mg = meta.weight_mg
        suffix = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if suffix not in ACCEPTED_SUFFIXES:
            entry.error = _error("unsupported_file", f"{suffix or 'Files without an extension'} is not supported")
            return entry
        try:
            entry.image_sha256, path = store.save_upload(src, suffix, settings.max_upload_bytes)
        except FileTooLarge:
            entry.error = _error("file_too_large", f"Larger than {settings.max_upload_bytes // 2**20} MB")
            return entry
        entry.image_path = str(path)
        if entry.image_sha256 in seen:
            entry.error = _error("duplicate", f"Same image as {seen[entry.image_sha256]}")
        else:
            seen[entry.image_sha256] = name
            entry.slice_id = manager.slice_id(entry.image_sha256, name)
        return entry

    def import_paths(paths: list[FilePath]) -> str:
        """Start a job for files on this computer (the watch folder)."""
        entries, seen = [], {}
        for i, path in enumerate(paths):
            try:
                with open(path, "rb") as f:
                    entries.append(ingest(i, path.name, f, None, seen))
            except OSError as e:
                entry = Entry(index=i, file_name=path.name, heart_id=parse_name(path.name)[0], weight_mg=None)
                entry.error = _error("unreadable_image", f"Could not read the file: {e}")
                entries.append(entry)
        return manager.submit(entries, source="watch_folder")

    watcher = Watcher(library, import_paths, settings.watch_interval_s)
    backend = settings.cloud_backend or (
        MemoryBackend()
        if settings.fake_cloud
        else SupabaseBackend(settings.cloud_url, settings.cloud_anon_key)
        if settings.cloud_url and settings.cloud_anon_key
        else None
    )
    sync = SyncService(library, store, backend, settings.data_dir, API_VERSION, settings.sync_interval_s)

    def measure_again() -> int:
        """Queue every library scan measured by Cardia v1 (pipeline 0.x), from the stored copy of its image.
        Its new result takes the old one's place in the heart. Returns how many were queued."""
        entries, labels = [], set()
        for heart in reversed(library.list_hearts()):
            if heart["label"] in labels:  # a second heart with this label can't be told apart when filing
                continue
            labels.add(heart["label"])
            for s in heart["slices"]:
                r = store.read_result(s["slice_id"])
                path = store.image_path(r["image_sha256"]) if r else None
                if path is None or r["mock"] or not r["pipeline_version"].startswith("0."):
                    continue
                entries.append(
                    Entry(
                        index=len(entries),
                        file_name=r["file_name"],
                        heart_id=heart["label"],
                        weight_mg=r["weight_mg"],
                        image_sha256=r["image_sha256"],
                        image_path=str(path),
                        slice_id=manager.slice_id(r["image_sha256"], r["file_name"]),
                        typed_weight_mg=s["typed_weight_mg"],
                    )
                )
        if entries:
            manager.submit(entries)
        return len(entries)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.open()
        library.open()
        if dropped := library.drop_repeated_scans(scan_of):
            log.warning("took %d repeated scans out of their hearts (their results stay on disk)", dropped)
        manager.start()
        if not settings.mock and (n := measure_again()):
            log.warning("measuring %d scans again with pipeline %s", n, pipeline_version)
        if not settings.public:  # a server must not read folders a visitor names
            watcher.start()
        sync.start()
        try:
            yield
        finally:
            sync.stop()
            watcher.stop()
            manager.stop()
            library.close()

    app = FastAPI(
        title="Cardia engine",
        version=API_VERSION,
        summary="Local analysis engine for the Cardia app. Listens on 127.0.0.1 only.",
        lifespan=lifespan,
        docs_url=None,  # the docs pages load scripts from a CDN; read openapi.json instead
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
    )
    app.state.settings = settings
    app.state.watcher = watcher
    app.state.library = library
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Content-Disposition"],  # so downloads keep the file name the engine gives them
        max_age=600,
    )
    app.add_middleware(OriginGuard, allowed_origins=settings.allowed_origins, same_host=settings.public)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))

    public = APIRouter(prefix="/api/v1", tags=["engine"])
    api = APIRouter(
        prefix="/api/v1",
        dependencies=[Depends(require_token)],
        responses={401: {"model": ErrorResponse, "description": "Missing or wrong token"}},
    )

    @public.get("/health", operation_id="getHealth")
    def health() -> Health:
        """Whether the engine is up. The only route that needs no token."""
        return Health(status="ok", api_version=API_VERSION, pipeline_version=pipeline_version, mock=settings.mock)

    @api.get("/engine", operation_id="getEngine", tags=["engine"])
    def engine() -> EngineInfo:
        """Versions, model files, methods and image layers. Use it to check the token works."""
        return info

    # jobs --------------------------------------------------------------------------------------

    @api.post("/jobs", status_code=202, operation_id="createJob", tags=["jobs"])
    def create_job(
        files: Annotated[list[UploadFile], File(description="One or more slice scans (TIFF; PNG or JPG are flagged)")],
        meta: Annotated[
            str | None,
            Form(description="Optional JSON list of UploadMeta, one per file in order: what the user typed"),
        ] = None,
    ) -> Job:
        """Upload scans and start analysing them. Poll GET /jobs/{job_id} for progress.

        Problems with a single file (unsupported type, too large, duplicate) fail that slice, not the job.
        Each slice that is done is filed into the library heart with its heart ID.
        """
        typed: list[UploadMeta | None] = [None] * len(files)
        if meta:
            try:
                typed = _META.validate_python(json.loads(meta))
            except (ValueError, ValidationError) as e:
                raise HTTPException(422, f"meta is not a valid list of UploadMeta: {e}") from e
            if len(typed) != len(files):
                raise HTTPException(422, "meta must have one entry per file.")
        seen: dict = {}
        entries = [ingest(i, f.filename, f.file, m, seen) for i, (f, m) in enumerate(zip(files, typed, strict=True))]
        return Job.model_validate(manager.get(manager.submit(entries)))

    @api.get("/jobs", operation_id="listJobs", tags=["jobs"])
    def list_jobs() -> list[Job]:
        """Jobs since the engine started, newest first."""
        return [Job.model_validate(j) for j in manager.list()]

    @api.get("/jobs/{job_id}", operation_id="getJob", tags=["jobs"], responses=NOT_FOUND)
    def get_job(job_id: JobId) -> Job:
        """A job's state and every slice's progress."""
        return Job.model_validate(_found(manager.get(job_id), "job"))

    @api.post("/jobs/{job_id}/cancel", operation_id="cancelJob", tags=["jobs"], responses=NOT_FOUND)
    def cancel_job(job_id: JobId) -> Job:
        """Stop a job: slices not yet started are cancelled; slices already running finish and are kept."""
        if not manager.cancel(job_id):
            raise HTTPException(404, "No such job.")
        return Job.model_validate(manager.get(job_id))

    # slices ------------------------------------------------------------------------------------

    @api.get("/slices", operation_id="listSlices", tags=["slices"])
    def list_slices() -> list[SliceResult]:
        """Every stored slice result, newest first."""
        return [SliceResult.model_validate(r) for r in store.list_results()]

    @api.get("/slices/{slice_id}", operation_id="getSlice", tags=["slices"], responses=NOT_FOUND)
    def get_slice(slice_id: SliceId) -> SliceResult:
        """One slice's numbers, QC flags, versions and layer names."""
        return SliceResult.model_validate(_found(store.read_result(slice_id), "slice"))

    @api.get(
        "/slices/{slice_id}/layers/{layer}",
        operation_id="getSliceLayer",
        tags=["slices"],
        response_class=FileResponse,
        responses={200: {"content": {"image/png": {}}, "description": "PNG, full resolution"}, **NOT_FOUND},
    )
    def get_layer(slice_id: SliceId, layer: Layer):
        """A layer image. Fetch it with the token header and show it through URL.createObjectURL.

        Results never change, so the response may be cached for good.
        """
        r = store.read_result(slice_id)
        path = store.layer_path(slice_id, layer.value)
        if r is None or layer.value not in r["layers"] or not path.exists():  # retired layers are not shown
            raise HTTPException(404, "No such slice or layer.")
        return FileResponse(
            path, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable"}
        )

    # hearts (the library) ----------------------------------------------------------------------

    @api.get("/hearts", operation_id="listHearts", tags=["hearts"])
    def list_hearts(
        q: Annotated[
            str | None, Query(max_length=200, description="Text in label, group, operator, notes, tags")
        ] = None,
        group: Annotated[str | None, Query(max_length=100)] = None,
        tag: Annotated[str | None, Query(max_length=100)] = None,
        favourite: bool | None = None,
        trash: Annotated[bool, Query(description="List the hearts in the trash instead")] = False,
    ) -> list[Heart]:
        """Library hearts, most recently changed first."""
        hearts = library.list_hearts(q=q, group=group, tag=tag, favourite=favourite, trash=trash)
        return [heart_record(h, store) for h in hearts]

    @api.get("/hearts/{heart_key}", operation_id="getHeart", tags=["hearts"], responses=NOT_FOUND)
    def get_heart(heart_key: HeartKey) -> Heart:
        """One heart: details, slices in order, and its numbers."""
        return heart_record(_found(library.get_heart(heart_key), "heart"), store)

    @api.patch("/hearts/{heart_key}", operation_id="updateHeart", tags=["hearts"], responses=NOT_FOUND)
    def update_heart(heart_key: HeartKey, change: HeartUpdate) -> Heart:
        """Change experiment details, tags, favourite, slice order or typed weights. Only fields sent change."""
        sent = change.model_dump(exclude_unset=True)
        slices = sent.pop("slices", None)
        try:
            heart = library.update_heart(heart_key, sent, slices)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return heart_record(_found(heart, "heart"), store)

    @api.delete("/hearts/{heart_key}", operation_id="trashHeart", tags=["hearts"], responses=NOT_FOUND)
    def trash_heart(heart_key: HeartKey) -> Heart:
        """Move a heart to the trash. It can be restored for 30 days."""
        return heart_record(_found(library.trash_heart(heart_key), "heart"), store)

    @api.post("/hearts/{heart_key}/restore", operation_id="restoreHeart", tags=["hearts"], responses=NOT_FOUND)
    def restore_heart(heart_key: HeartKey) -> Heart:
        """Take a heart out of the trash."""
        return heart_record(_found(library.trash_heart(heart_key, restore=True), "heart"), store)

    @api.post(
        "/hearts/summary",
        operation_id="summariseHeart",
        tags=["hearts"],
        responses={**NOT_FOUND, 409: {"model": ErrorResponse}},
    )
    def summarise_heart(req: HeartSummaryRequest) -> HeartSummary:
        """Heart numbers from any slices (PLAN.md §2g). Weights typed by the user override the file names'."""
        ids = [ref.slice_id for ref in req.slices]
        if len(set(ids)) != len(ids):
            raise HTTPException(422, "List each slice once.")
        results = []
        for ref in req.slices:
            if not re.fullmatch(r"[0-9a-f]{24}", ref.slice_id) or (r := store.read_result(ref.slice_id)) is None:
                raise HTTPException(404, f"No such slice: {ref.slice_id}")
            results.append(r)
        weights = [
            ref.weight_mg if ref.weight_mg is not None else r["weight_mg"] for r, ref in zip(results, req.slices)
        ]
        try:
            return summarise(results, weights, req.heart_id)
        except MixedVersions as e:
            raise HTTPException(409, str(e)) from e

    # export (PLAN.md §1e) -----------------------------------------------------------------------

    def _stored_settings() -> AppSettings:
        """The saved settings. A headline method saved before pipeline 2 (API 0.9.0) meant another method under
        the same letter, so it falls back to the default (Method A). On the public site nothing is saved for everyone: each browser keeps its own
        (web/src/lib/site.ts), and the engine always uses the defaults."""
        if settings.public:
            return AppSettings()
        saved = library.get_settings()
        stored = {k: v for k, v in saved.items() if k in AppSettings.model_fields}
        if saved.get(METHODS_MARK) != METHOD_LETTERS or stored.get("headline_method") not in ("a", "b"):
            stored.pop("headline_method", None)
        return AppSettings.model_validate(stored)

    def _settings() -> dict:
        return _stored_settings().model_dump()

    def _heart_and_results(heart_key: str) -> tuple[dict, dict[str, dict]]:
        heart = heart_record(_found(library.get_heart(heart_key), "heart"), store).model_dump(mode="json")
        return heart, {s["slice_id"]: store.read_result(s["slice_id"]) for s in heart["slices"]}

    def _csv(text: str, name: str) -> Response:
        return Response(
            text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @api.get("/hearts.csv", operation_id="exportHeartsCsv", tags=["export"], response_class=Response, responses=CSV)
    def export_hearts_csv(
        q: Annotated[str | None, Query(max_length=200)] = None,
        group: Annotated[str | None, Query(max_length=100)] = None,
        tag: Annotated[str | None, Query(max_length=100)] = None,
        favourite: bool | None = None,
    ):
        """One row per library heart (the same filters as GET /hearts; never the trash)."""
        hearts = library.list_hearts(q=q, group=group, tag=tag, favourite=favourite)
        return _csv(hearts_csv([heart_record(h, store).model_dump(mode="json") for h in hearts]), "cardia-hearts.csv")

    @api.get(
        "/hearts/{heart_key}/slices.csv",
        operation_id="exportHeartSlicesCsv",
        tags=["export"],
        response_class=Response,
        responses={**CSV, **NOT_FOUND},
    )
    def export_slices_csv(heart_key: HeartKey):
        """One row per slice of a heart, apex to base. Only the ranges reports show are included."""
        heart, results = _heart_and_results(heart_key)
        return _csv(slices_csv(heart, results), f"cardia-heart-{safe_name(heart['label'])}-slices.csv")

    @api.get(
        "/hearts/{heart_key}/methods",
        operation_id="getHeartMethods",
        tags=["export"],
        responses={**NOT_FOUND, 409: {"model": ErrorResponse}},
    )
    def heart_methods(heart_key: HeartKey) -> list[MethodsParagraph]:
        """The Methods paragraph for each method, the headline method (Settings) first. English."""
        heart, results = _heart_and_results(heart_key)
        if not heart["slices"]:
            return []
        if heart["summary"] is None:
            raise HTTPException(409, "These slices were analysed with different pipeline versions or models.")
        ordered = [results[s["slice_id"]] for s in heart["slices"]]
        paragraphs = methods_paragraphs(ordered, heart["summary"], heart["label"], rule, _settings()["headline_method"])
        return [MethodsParagraph.model_validate(p) for p in paragraphs]

    @api.get(
        "/hearts/{heart_key}/export.zip",
        operation_id="exportHeartZip",
        tags=["export"],
        response_class=FileResponse,
        responses={200: {"content": {"application/zip": {}}, "description": "The heart's bundle"}, **NOT_FOUND},
    )
    def export_zip(heart_key: HeartKey):
        """Everything about a heart in one ZIP: original scans, results, image layers, CSVs, the Methods
        paragraph, settings, and a manifest with the SHA-256 of every file."""
        heart, results = _heart_and_results(heart_key)
        ordered = [results[s["slice_id"]] for s in heart["slices"]]
        try:
            paragraphs = (
                methods_paragraphs(ordered, heart["summary"], heart["label"], rule, _settings()["headline_method"])
                if heart["summary"]
                else []
            )
        except KeyError, TypeError:
            paragraphs = []
        images = {r["image_sha256"]: store.image_path(r["image_sha256"]) for r in ordered}
        layers = {
            r["slice_id"]: [(name, p) for name in r["layers"] if (p := store.layer_path(r["slice_id"], name)).exists()]
            for r in ordered
        }
        fd, tmp = tempfile.mkstemp(prefix="cardia-export-", suffix=".zip")
        os.close(fd)
        try:
            root = write_bundle(
                FilePath(tmp), heart, results, images, layers, paragraphs, _settings(), info.model_dump(mode="json")
            )
        except BaseException:
            os.unlink(tmp)
            raise
        return FileResponse(
            tmp, media_type="application/zip", filename=f"{root}.zip", background=BackgroundTask(os.unlink, tmp)
        )

    # the study set, and backing up the library -------------------------------------------------

    @api.get("/study-set", operation_id="getStudySet", tags=["hearts"], responses=NOT_FOUND)
    def study_set() -> StudySet:
        """The hearts the pipeline was checked on, with each method's infarct %, as context for a report.
        Compare a heart with them only when its pipeline version and model files are the same."""
        return _found(load_study_set(), "study set in this build")

    @api.get("/demo", operation_id="getDemoHeart", tags=["hearts"], responses=NOT_FOUND)
    def demo_heart() -> DemoHeart:
        """The demo heart: one study heart's real scans, bundled so the walkthrough works with no data of
        your own. 404 in a build without the data folder."""
        return _found(demo.heart(), "demo heart in this build")

    @api.get(
        "/demo/{name}",
        operation_id="getDemoScan",
        tags=["hearts"],
        response_class=FileResponse,
        responses={200: {"content": {"image/tiff": {}}, "description": "The scan, unchanged"}, **NOT_FOUND},
    )
    def demo_scan(name: Annotated[str, Path(pattern=r"^[A-Za-z0-9_.-]+\.tif$")]):
        """One scan of the demo heart, byte for byte as it is in the study set."""
        path = _found(demo.scans().get(name), "scan in the demo heart")
        return FileResponse(path, media_type="image/tiff", filename=name)

    @api.get(
        "/library/backup.zip",
        operation_id="backupLibrary",
        tags=["library"],
        response_class=FileResponse,
        responses={200: {"content": {"application/zip": {}}, "description": "The whole library in one file"}},
    )
    def backup_library():
        """The whole library as one ZIP: every heart and its details, every slice result and image layer,
        every original scan, and a manifest with the SHA-256 of each file. Restore it with POST
        /library/restore, here or on another computer."""
        _not_public(settings)
        fd, tmp = tempfile.mkstemp(prefix="cardia-backup-", suffix=".zip")
        os.close(fd)
        try:
            write_backup(
                FilePath(tmp),
                library,
                store,
                {"api_version": API_VERSION, "pipeline_version": pipeline_version, "mock": settings.mock},
            )
        except BaseException:
            os.unlink(tmp)
            raise
        name = f"cardia-backup-{datetime.now(UTC).strftime('%Y-%m-%d')}.zip"
        return FileResponse(tmp, media_type="application/zip", filename=name, background=BackgroundTask(os.unlink, tmp))

    @api.post(
        "/library/restore",
        operation_id="restoreLibrary",
        tags=["library"],
        responses={400: {"model": ErrorResponse, "description": "Not a Cardia backup, or a damaged one"}},
    )
    def restore_library(
        backup: Annotated[UploadFile, File(description="A backup made by GET /library/backup.zip")],
    ) -> RestoreReport:
        """Add a backup's hearts to this library. Nothing here is overwritten: hearts already here are
        skipped, and a damaged backup is refused before anything changes."""
        _not_public(settings)
        fd, tmp = tempfile.mkstemp(prefix="cardia-restore-", suffix=".zip")
        try:
            with os.fdopen(fd, "wb") as out:
                while chunk := backup.file.read(1 << 20):
                    out.write(chunk)
            return RestoreReport.model_validate(restore_backup(FilePath(tmp), library, store))
        except BadBackup as e:
            raise HTTPException(400, str(e)) from None
        finally:
            os.unlink(tmp)

    # cloud sync (PLAN.md §5) ------------------------------------------------------------------

    def _cloud(call):
        try:
            return SyncStatus.model_validate(call())
        except NotConfigured as e:
            raise HTTPException(409, str(e)) from None
        except CloudError as e:
            raise HTTPException(400, str(e)) from None

    CLOUD_ERRORS = {
        400: {"model": ErrorResponse, "description": "The cloud refused (wrong password, not a member, offline…)"},
        409: {"model": ErrorResponse, "description": "Cloud sync is not set up on this computer"},
    }

    @api.get("/sync", operation_id="getSyncStatus", tags=["sync"])
    def sync_status() -> SyncStatus:
        """Whether this computer syncs, as whom, with which workspace, and how it went."""
        return SyncStatus.model_validate(sync.status())

    @api.post("/sync/sign-in", operation_id="syncSignIn", tags=["sync"], responses=CLOUD_ERRORS)
    def sync_sign_in(body: SyncSignIn) -> SyncStatus:
        """Sign in (or make an account) and start syncing; the first workspace is the personal one."""
        _not_public(settings)
        return _cloud(lambda: sync.sign_in(body.email, body.password, body.create_account))

    @api.post("/sync/sign-out", operation_id="syncSignOut", tags=["sync"])
    def sync_sign_out() -> SyncStatus:
        """Stop syncing. The library here stays as it is."""
        _not_public(settings)
        return SyncStatus.model_validate(sync.sign_out())

    @api.put("/sync/workspace", operation_id="syncChooseWorkspace", tags=["sync"], responses=CLOUD_ERRORS)
    def sync_choose_workspace(body: SyncWorkspaceChoice) -> SyncStatus:
        """Sync with another workspace you are a member of; this computer's library goes up to it."""
        _not_public(settings)
        return _cloud(lambda: sync.choose_workspace(body.workspace_id))

    @api.post("/sync/workspaces", operation_id="syncCreateWorkspace", tags=["sync"], responses=CLOUD_ERRORS)
    def sync_create_workspace(body: SyncNewWorkspace) -> SyncStatus:
        """Make a lab workspace (you are its owner) and sync with it."""
        _not_public(settings)
        return _cloud(lambda: sync.create_workspace(body.name))

    @api.post("/sync/now", operation_id="syncNow", tags=["sync"], responses=CLOUD_ERRORS)
    def sync_now() -> SyncStatus:
        """Sync now and wait for it. The outcome is in `state` and `error`."""
        _not_public(settings)
        return _cloud(sync.sync_now)

    @api.get("/learn-progress", operation_id="getLearnProgress", tags=["sync"])
    def get_learn_progress() -> LearnProgressDoc:
        """The Learn section's progress as the engine last had it (from this app or the cloud)."""
        if settings.public:  # one engine for every visitor: progress stays in each browser
            return LearnProgressDoc(progress=None)
        return LearnProgressDoc.model_validate(sync.get_learn_progress() or {"progress": None})

    @api.put("/learn-progress", operation_id="putLearnProgress", tags=["sync"])
    def put_learn_progress(body: LearnProgressDoc) -> LearnProgressDoc:
        """Keep the Learn section's progress (already merged by the app); it syncs when signed in."""
        _not_public(settings)
        return LearnProgressDoc.model_validate(sync.put_learn_progress(body.progress or {}))

    # settings and the watch folder -------------------------------------------------------------

    @api.get("/settings", operation_id="getSettings", tags=["settings"])
    def get_settings() -> AppSettings:
        """The app's settings (defaults until changed)."""
        return _stored_settings()

    @api.put("/settings", operation_id="putSettings", tags=["settings"])
    def put_settings(new: AppSettings) -> AppSettings:
        """Replace the settings. Choosing a watch folder takes effect within seconds."""
        _not_public(settings)
        library.set_settings({**new.model_dump(), METHODS_MARK: METHOD_LETTERS})
        return new

    @api.get("/watch", operation_id="getWatchStatus", tags=["settings"])
    def watch_status() -> WatchStatus:
        """Whether the watch folder is being watched, and what it imported since the engine started."""
        return WatchStatus.model_validate(watcher.status())

    app.include_router(public)
    app.include_router(api)
    if settings.web_dir is not None:  # last, so it never hides an API route
        app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
    return app


def _not_public(settings: Settings) -> None:
    if settings.public:
        raise HTTPException(403, "Not available on the public site.")


def _error(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def _found(value, what: str):
    if value is None:
        raise HTTPException(404, f"No such {what}.")
    return value
