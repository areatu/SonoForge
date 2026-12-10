"""Serial background persistence with explicit dirty, restore and flush boundaries.

Only detached dataclasses cross the worker boundary. UI callbacks execute on the
owning Qt thread. A failed save keeps the RAM snapshot available for retry/export.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import timezone
from pathlib import Path
from time import monotonic
from typing import Any, Protocol

from PySide6.QtCore import QEventLoop, QObject, QTimer, Signal

from echo_personal_tool.application.study_measurement_session import StudyMeasurementData, contour_key
from echo_personal_tool.domain.calculations.body_surface import resolve_bsa_basis
from echo_personal_tool.domain.models import Contour, LinearMeasurement, VesselMeasurement
from echo_personal_tool.domain.models.calibration import (
    CalibrationConfidence,
    CalibrationContext,
    CalibrationSelection,
    select_common_calibration,
)
from echo_personal_tool.domain.models.metadata import StudyMetadata
from echo_personal_tool.infrastructure.measurement_codec import (
    FORMAT,
    MAX_DOCUMENT_BYTES,
    SEMANTICS_VERSION,
    VERSION,
    MeasurementStorageError,
    dumps,
    loads,
)
from echo_personal_tool.infrastructure.measurement_remap import prepare_import
from echo_personal_tool.infrastructure.measurement_repository import MeasurementRepository
from echo_personal_tool.infrastructure.measurement_sources import describe_study
from echo_personal_tool.infrastructure.measurements_encryption import MeasurementsCipher
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure, safe_failure_code

_UTC = timezone.utc  # noqa: UP017 - datetime.UTC migration deferred (ruff target py310)

logger = logging.getLogger(__name__)

#: One decoded repository record: ``{"data", "sources", "revision", ...}``.
_RECORD = dict[str, Any]
#: Active source descriptors keyed by instance path.
_SOURCES = dict[str, Any]


class _MeasurementStore(Protocol):
    """The RAM store this worker keeps in sync (#325).

    Only these three members cross the boundary; the concrete
    :class:`~echo_personal_tool.application.study_measurement_session.StudyMeasurementSessionStore`
    and the test doubles both satisfy it structurally.
    """

    on_change: Callable[[str, StudyMeasurementData], None] | None

    def snapshot(self, study_uid: str) -> StudyMeasurementData: ...

    def restore(self, study_uid: str, data: StudyMeasurementData) -> None: ...


@dataclass(frozen=True)
class ImportPreview:
    """Read-only result shown before an import can replace RAM or disk state.

    It intentionally exposes only allowlisted category/count information: no
    patient name, filesystem path, source UID, JSON payload, or measurement
    labels. ``digest`` binds the explicit Replace action to the exact checked
    bytes; a changed export is rejected rather than imported silently.
    """

    compatible: bool
    error: str = ""
    categories: tuple[str, ...] = ()
    category_counts: tuple[tuple[str, int], ...] = ()
    source_count: int = 0
    unavailable_sources: int = 0
    additional_live_sources: int = 0
    digest: str = ""
    target_digest: str = ""
    remapped_sources: int = 0


_IMPORT_CATEGORIES = (
    ("contours", "contours"),
    ("linear", "linear_measurements"),
    ("doppler", "doppler"),
    ("vessel", "vessel_measurements"),
    ("imt", "imt_measurements"),
    ("strain", "strain"),
    ("metrics", "metrics"),
    ("calculator_inputs", "manual_calculator_inputs"),
)


def _import_category_counts(data: StudyMeasurementData) -> tuple[tuple[str, int], ...]:
    """Return only small, non-clinical category counts for a replace preview."""
    counts = {
        "contours": len(data.contours),
        "linear": len(data.linear_measurements),
        "doppler": sum(
            1
            for name in ("doppler_by_instance", "doppler_by_instance_frame")
            for entry in getattr(data, name)
            if entry[-1].peaks or entry[-1].intervals or entry[-1].traces
        ),
        "vessel": len(data.vessel_measurements),
        "imt": len(data.imt_measurements),
        "strain": int(data.strain is not None),
        "metrics": sum(value is not None for value in (data.height_cm, data.weight_kg)),
        "calculator_inputs": len(data.manual_calculator_inputs),
    }
    return tuple((category, counts[category]) for category, _field in _IMPORT_CATEGORIES if counts[category])


def scoped(data: StudyMeasurementData, uids: set[str]) -> StudyMeasurementData:
    """Project a full record without destroying measurements of missing sources."""
    values = {}
    for field in ("contours", "linear_measurements", "vessel_measurements"):
        values[field] = tuple(x for x in getattr(data, field) if x.sop_instance_uid in uids)
    values["imt_measurements"] = tuple(x for x in data.imt_measurements if x.source.instance_uid in uids)
    for field in data.__dataclass_fields__:
        if "by_instance" in field or field == "simpson_area_by_frame":
            values[field] = tuple(x for x in getattr(data, field) if x[0] in uids)
    # Field names come from the dataclass itself, so `replace` cannot type the kwargs.
    # Field names come from the dataclass itself, so `replace` cannot type the kwargs.
    return replace(data, **values)  # type: ignore[arg-type]  # dynamic dataclass field names


def _acquisition_slot(item: Contour | LinearMeasurement | VesselMeasurement) -> tuple[object, ...]:
    if item.measurement_id:
        return (item.sop_instance_uid, item.measurement_id)
    if isinstance(item, Contour):
        return contour_key(item)
    return (item.sop_instance_uid, item.frame_index, item.label)


def combine(full: StudyMeasurementData, incoming: StudyMeasurementData, active: set[str]) -> StudyMeasurementData:
    missing = scoped(full, {uid for uid in _source_uids(full) if uid not in active})
    values = {}
    for field in ("contours", "linear_measurements", "vessel_measurements"):
        unavailable = getattr(missing, field)
        merged = getattr(incoming, field)
        if unavailable:
            # Prepending missing clips makes an older visible measurement look
            # newest on the next full reload. Interleave survivors in their
            # recorded slots, with new acquisitions after them in input order.
            rank = {_acquisition_slot(item): i for i, item in enumerate(getattr(full, field))}
            merged = tuple(
                sorted(
                    (*unavailable, *merged),
                    key=lambda item: rank.get(_acquisition_slot(item), len(getattr(full, field))),
                )
            )
        values[field] = merged
    values["imt_measurements"] = missing.imt_measurements + incoming.imt_measurements
    for field in incoming.__dataclass_fields__:
        if "by_instance" in field or field == "simpson_area_by_frame":
            values[field] = getattr(missing, field) + getattr(incoming, field)
    return replace(incoming, **values)


def _source_uids(data: StudyMeasurementData) -> set[str]:
    uids = {
        x.sop_instance_uid
        for name in ("contours", "linear_measurements", "vessel_measurements")
        for x in getattr(data, name)
    }
    for name in data.__dataclass_fields__:
        if "by_instance" in name or name == "simpson_area_by_frame":
            uids.update(x[0] for x in getattr(data, name))
    uids.update(x.source.instance_uid for x in data.imt_measurements)
    return uids


def record_bsa_basis(data: StudyMeasurementData) -> StudyMeasurementData:
    """Freeze the BSA behind the derived results into the record being written.

    The stored numbers are recomputed from the record's own inputs, so the basis
    that describes them is the basis those inputs produce *now* (QH-1b.2, slice
    2). Writing it at this single point means a record on disk always agrees
    with its own inputs, and any later difference the panel/report/PDF report is
    a real difference between the record and the open study.

    A study without a BSA keeps ``None``: "no body metrics" is not the same
    claim as "normalised by some BSA", and only the second one is worth a
    warning.
    """
    basis = resolve_bsa_basis(
        height_cm=data.height_cm,
        weight_kg=data.weight_kg,
        manual_bsa_m2=data.manual_bsa_m2,
    )
    return replace(data, bsa_basis=basis if basis.value is not None else None)


def _resolve_calibration_for_persistence(
    data: StudyMeasurementData,
    sources: dict,
) -> CalibrationContext | None:
    """Calibration provenance belonging to the stored result (#547).

    ``calibration_by_instance`` is written by the app when the study is opened
    or recalibrated.  Legacy documents without it keep a spacing-only context
    marked UNKNOWN instead of inventing a confident source.
    """
    if data.manual_calibration is not None:
        source_uids = {contour.sop_instance_uid for contour in data.contours if contour.sop_instance_uid}
        # The active manual context can stand for the record only when every
        # contour comes from that one clip.
        if len(source_uids) <= 1:
            return data.manual_calibration
    by_instance = dict(data.calibration_by_instance)
    contexts: list[CalibrationContext] = []
    for contour in data.contours:
        context = by_instance.get(contour.sop_instance_uid or "")
        if context is not None:
            contexts.append(context)
    if contexts:
        # One record carries one calibration.  Contours drawn under different
        # revisions/scopes have no common provenance; recording the first one
        # would make every later freshness check a lie (#547).
        return select_common_calibration(tuple(CalibrationSelection(context=context) for context in contexts)).context
    spacing = _resolve_pixel_spacing_for_persistence(data, sources)
    if spacing is None:
        return None
    return CalibrationContext(
        spacing=spacing,
        source="saved_spacing",
        confidence=CalibrationConfidence.UNKNOWN,
    )


def _resolve_pixel_spacing_for_persistence(data: StudyMeasurementData, sources: dict) -> tuple[float, float] | None:
    """Best-effort pixel spacing for Simpson provenance at save time.

    ViewerState's effective spacing is not available in the worker, but
    persistence has ``sources`` (DICOM spacing) and manual overrides. This
    mirrors AppController._resolve_pixel_spacing's priority: manual global,
    manual per-instance, then DICOM source.
    """
    if data.manual_pixel_spacing is not None:
        source_uids = {contour.sop_instance_uid for contour in data.contours if contour.sop_instance_uid}
        if len(source_uids) <= 1:
            return data.manual_pixel_spacing
    by_instance = dict(data.manual_spacing_by_instance)
    # One record stores one spacing for all its contours.  If the contours do
    # not all resolve to the same scale there is no honest single value: return
    # ``None`` and let the caller skip the physical result instead of measuring
    # one clip's contour with another clip's scale.
    spacings: list[tuple[float, float]] = []
    for contour in data.contours:
        uid = contour.sop_instance_uid or ""
        manual = by_instance.get(uid)
        if manual is not None:
            spacings.append((float(manual[0]), float(manual[1])))
            continue
        spacing = sources.get(uid, {}).get("spacing")
        if spacing is None:
            return None
        spacings.append((float(spacing[0]), float(spacing[1])))
    if not spacings:
        return None
    first = spacings[0]
    if any(abs(row - first[0]) > 1e-12 or abs(col - first[1]) > 1e-12 for row, col in spacings[1:]):
        return None
    return first


def record_simpson_basis(data: StudyMeasurementData, sources: dict) -> StudyMeasurementData:
    """Freeze Simpson basis (contours + spacing + method) at save time."""
    from echo_personal_tool.domain.calculations.lvef_simpson import calculate as calc_lvef
    from echo_personal_tool.domain.services.simpson_freshness import simpson_basis_from_contours

    spacing = _resolve_pixel_spacing_for_persistence(data, sources)
    calibration = _resolve_calibration_for_persistence(data, sources)
    # method: derive from current contours similar to AppController
    method = ""
    if data.contours:
        try:
            # Use spacing (1,1) fallback if None to infer method shape only
            lvef = calc_lvef(data.contours, spacing or (1.0, 1.0))
            method = lvef.method if lvef and lvef.method else ""
        except (ArithmeticError, TypeError, ValueError) as exc:
            log_boundary_failure(logger, "measurement.save", exc, code="invalid", level=logging.DEBUG)
            method = ""
    basis = simpson_basis_from_contours(data.contours, spacing, method=method, calibration=calibration)
    # No LV contours -> no Simpson result to persist; an unknown/mixed spacing
    # means there is no single physical result either.  Keep None so legacy
    # documents stay unverified instead of freezing a borrowed calibration.
    if not basis.contours or spacing is None:
        return replace(data, simpson_basis=None)
    return replace(data, simpson_basis=basis)


def record_doppler_basis(data: StudyMeasurementData) -> StudyMeasurementData:
    """Freeze Doppler basis (markers/traces + calibration) at save time."""
    from echo_personal_tool.domain.services.doppler_freshness import doppler_basis_from_dto

    # Aggregate across all instances (study-wide Doppler like calculations)
    dto = data.all_doppler_dto
    if dto is None:
        return replace(data, doppler_basis=None)
    # Pick calibration of first instance with Doppler data
    calibration = None
    instance_uid = ""
    if data.doppler_by_instance:
        instance_uid = data.doppler_by_instance[0][0]
        # Prefer calibration dict
        cal_dict = dict(data.doppler_calibration_by_instance)
        calibration = cal_dict.get(instance_uid)
        if calibration is None and data.doppler_calibration_by_instance:
            calibration = data.doppler_calibration_by_instance[0][1]
    elif data.doppler_by_instance_frame:
        instance_uid = data.doppler_by_instance_frame[0][0]
        frame_idx = data.doppler_by_instance_frame[0][1]
        for uid, frm, cal in data.doppler_calibration_by_instance_frame:
            if uid == instance_uid and frm == frame_idx:
                calibration = cal
                break
    basis = doppler_basis_from_dto(dto, calibration, instance_uid)
    if not basis.markers and not basis.traces:
        return replace(data, doppler_basis=None)
    return replace(data, doppler_basis=basis)


def record_derived_snapshot(data: StudyMeasurementData) -> StudyMeasurementData:
    """Freeze derived calculator snapshot at save time."""
    from echo_personal_tool.application.calculator_inputs import resolve_study_inputs
    from echo_personal_tool.domain.calculations.doppler_metrics import compute as compute_doppler
    from echo_personal_tool.domain.calculators.engine import evaluate as eval_calcs

    # Build DopplerResults from DTO for calculator input resolution (mirrors AppController)
    doppler_results = None
    dto = data.all_doppler_dto
    if dto is not None:
        try:
            doppler_results = compute_doppler(dto)
        except (ArithmeticError, TypeError, ValueError) as exc:
            log_boundary_failure(logger, "measurement.save", exc, code="invalid", level=logging.DEBUG)
            doppler_results = None
    # Manual inputs dict from persisted manual_calculator_inputs
    manual = {entry.input_id: entry.value for entry in data.manual_calculator_inputs}
    # Height/weight sources needed for resolver
    try:
        inputs = resolve_study_inputs(
            doppler=doppler_results,
            indexed=None,
            linear_measurements=data.linear_measurements,
            height_cm=data.height_cm,
            weight_kg=data.weight_kg,
            height_source=data.height_source,
            weight_source=data.weight_source,
            heart_rate=None,
            manual=manual,
        )
        snapshot = eval_calcs(inputs)
        # Only store if snapshot has values (else legacy unverified would be None)
        if snapshot is None or not snapshot.has_values:
            return replace(data, derived_snapshot=None)
        return replace(data, derived_snapshot=snapshot)
    except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
        log_boundary_failure(logger, "measurement.save", exc, code="invalid", level=logging.DEBUG)
        return replace(data, derived_snapshot=None)


def committed_data(data: StudyMeasurementData, previous: StudyMeasurementData | None = None) -> StudyMeasurementData:
    """AI proposals are transient; keep the last accepted contour until acceptance."""
    previous_by_key = {contour_key(c): c for c in previous.contours} if previous else {}
    contours = []
    for contour in data.contours:
        if not contour.review_pending:
            contours.append(contour)
        elif contour_key(contour) in previous_by_key:
            contours.append(previous_by_key[contour_key(contour)])
    return replace(data, contours=tuple(contours))


class MeasurementPersistence(QObject):
    status = Signal(str)
    #: Emitted on the owner thread after a full record replaces the RAM session.
    #: Consumers such as calculator input resolution must hydrate before the
    #: next calculation, not after a widget already rendered stale provenance.
    restored = Signal(str)
    completed = Signal(object, object, object)
    #: One successfully written record: (study_uid, (BsaBasis, SimpsonBasis, DopplerBasis, DerivedSnapshot))
    #: The RAM copy adopts the bases the write froze, so the record and the open
    #: study agree on them without a reload (QH-1b.2, slices 2–3).
    saved = Signal(str, object)

    def __init__(
        self,
        root: Path,
        store: _MeasurementStore,
        *,
        enabled: bool = False,
        author_provider: Callable[[], str] | None = None,
        can_write: Callable[[], bool] | None = None,
        can_delete: Callable[[], bool] | None = None,
        audit_callback: Callable[[str, str, int], None] | None = None,
        cipher: MeasurementsCipher | None = None,
        cipher_recovery: Callable[[], tuple[MeasurementsCipher | None, MeasurementsCipher | None]] | None = None,
        encryption_required: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.enabled = enabled
        self._author_provider = author_provider
        self._can_write = can_write
        self._can_delete = can_delete
        self._audit_callback = audit_callback
        self.repository = MeasurementRepository(root, cipher=cipher, require_encryption=encryption_required)
        self._cipher_recovery = cipher_recovery
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="measurement-io")
        self._pending = 0
        self._dirty: dict[str, StudyMeasurementData] = {}
        self._versions: dict[str, int] = {}
        # Per-study operation generations fence late save callbacks after an
        # explicit reset/delete/import replacement.  A callback belongs to the
        # snapshot/revision it captured, never whichever tab is active later.
        self._epochs: dict[str, int] = {}
        self._saving = False
        self._inflight_uids: set[str] = set()  # uids of the batch handed to the worker right now
        self._contexts: dict[
            str, tuple[_RECORD | None, _SOURCES]
        ] = {}  # worker-owned {uid: (full record, active source descriptors)}
        self._load_errors: dict[str, str] = {}  # worker-owned {uid: error code observed while restoring}
        self.loaded: set[str] = set()
        self._studies: dict[str, StudyMetadata] = {}
        self._suppressed: set[str] = set()
        self.sources: dict[str, _SOURCES] = {}  # GUI-owned checked descriptors, for per-instance calculations
        self.restore_conflicts: set[str] = set()  # studies with records left out by load(restore=…)
        self._errors: set[str] = set()
        self._first_dirty: float | None = None
        self._closed = False
        self._close_future: Future[None] | None = None
        self.completed.connect(self._complete)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.save_pending)
        # The disabled path must remain cheap: the store detaches observers
        # rather than making a full detached snapshot just to throw it away.
        store.on_change = self.changed if enabled else None

    def enable(self) -> None:
        """Runtime enable (Settings OK, no restart): track committed changes now.

        Records of studies opened while disabled are read separately by the
        controller via load(restore=set()) — enable() itself never touches RAM.
        """
        if self._closed:
            return
        self.enabled = True
        self.store.on_change = self.changed
        self.status.emit("ready")

    def disable(self) -> None:
        """Runtime disable (Settings OK, no restart): stop tracking changes.

        The caller owns unsaved edits first — flush() them or discard_pending();
        disable() itself never drops or resurrects dirty data.
        """
        self.enabled = False
        self.store.on_change = None
        self._timer.stop()
        self._first_dirty = None
        self.status.emit("disabled")

    @property
    def has_pending_edits(self) -> bool:
        """True while unsaved edits or an in-flight write exist (disable asks the user)."""
        return self._saving or bool(self._dirty)

    def submit(self, operation: Callable[[], object], callback: Callable[..., None] | None) -> None:
        """Public entry point; presentation code must not depend on `_submit`."""
        return self._submit(operation, callback)

    @staticmethod
    def _deliver_callback(callback: Callable[..., None] | None, *args: object) -> None:
        if callback is None:
            return
        try:
            callback(*args)
        except RuntimeError as exc:
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)

    def _submit(
        self,
        operation: Callable[[], object],
        callback: Callable[..., None] | None,
        *,
        context: str = "measurement.task",
    ) -> None:
        self._pending += 1
        future = self._executor.submit(operation)

        def done(task: Future[object]) -> None:
            try:
                value, error = task.result(), None
            except MeasurementStorageError as exc:
                code = safe_failure_code(exc.code, fallback="io")
                log_boundary_failure(logger, context, exc, code=code)
                value, error = None, code
            except Exception as exc:  # noqa: BLE001 - reviewed boundary
                # This is the asynchronous operation boundary: unknown worker
                # failures must complete the callback as a safe refusal rather
                # than strand the UI. Diagnostics project only allowlisted data.
                log_boundary_failure(logger, context, exc, code="io")
                value, error = None, "io"
            self.completed.emit(callback, value, error)

        future.add_done_callback(done)

    def _complete(self, callback: Callable[..., None] | None, value: object, error: str | None) -> None:
        self._pending -= 1
        self._deliver_callback(callback, value, error)

    def barrier(self, *uids: str, discard_pending: bool = False) -> None:
        """Fence callbacks created before a destructive/replacement operation.

        The caller performs the synchronous RAM mutation immediately after this
        method.  Any earlier asynchronous save may still finish on the serial
        worker, but its acknowledgement cannot requeue stale bytes or alter the
        context/status of the newer operation.
        """
        for uid in uids:
            self._epochs[uid] = self._epochs.get(uid, 0) + 1
            if discard_pending:
                self._dirty.pop(uid, None)
        self._timer.stop()

    def changed(self, uid: str, data: StudyMeasurementData) -> None:
        if not self.enabled or self._closed or uid in self._suppressed:
            return
        self._versions[uid] = self._versions.get(uid, 0) + 1
        self._dirty[uid] = deepcopy(data)
        self._first_dirty = self._first_dirty or monotonic()
        self.status.emit("dirty")
        if monotonic() - self._first_dirty >= 5:
            self.save_pending()
        else:
            self._timer.start(1000)

    def retry_storage(self, callback: Callable[[str | None], None] | None) -> None:
        """Re-resolve the encryption key, then retry restoring blocked studies.

        A keychain can become available after startup (for example after its
        desktop session unlocks). The original startup attempt deliberately
        fails closed; this action retries against that same secure store and
        never creates a replacement key for encrypted records.
        """
        if self._closed:
            self._deliver_callback(callback, "io")
            return

        def recover() -> tuple[dict[str, _SOURCES], set[str]]:
            if self._cipher_recovery is not None:
                target_cipher, read_cipher = self._cipher_recovery()
                self.repository.migrate_encryption(target_cipher, read_cipher=read_cipher)
                self.repository.set_cipher(target_cipher)
            recovered: dict[str, _SOURCES] = {}
            conflicts: set[str] = set()
            for uid in tuple(self._load_errors):
                study = self._studies.get(uid)
                if study is None:
                    continue
                try:
                    sources = describe_study(study)
                    record = self.repository.load(uid)
                    if record and any(
                        key in record["sources"] and record["sources"][key] != value
                        for key, value in sources.items()
                    ):
                        raise MeasurementStorageError("source")
                    self._contexts[uid] = (record, sources)
                    self._load_errors.pop(uid, None)
                    recovered[uid] = sources
                    if record is not None:
                        conflicts.add(uid)
                except (MeasurementStorageError, OSError, ValueError) as exc:
                    raw_code = (
                        exc.code
                        if isinstance(exc, MeasurementStorageError)
                        else ("io" if isinstance(exc, OSError) else "source")
                    )
                    self._load_errors[uid] = safe_failure_code(raw_code, fallback="io")
                    log_boundary_failure(logger, "measurement.retry", exc, code=self._load_errors[uid])
            return recovered, conflicts

        def applied(value: object, error: str | None) -> None:
            if error:
                self._deliver_callback(callback, error)
                return
            recovered, conflicts = value if isinstance(value, tuple) else ({}, set())
            self.sources.update(recovered)
            self._errors.difference_update(recovered)
            # A recovered disk record and already-open live measurements need
            # the same explicit RAM-vs-disk choice as any other restore conflict.
            self.restore_conflicts.update(conflicts)
            for uid in conflicts:
                self._epochs[uid] = self._epochs.get(uid, 0) + 1
                self._dirty.pop(uid, None)
            self.status.emit("blocked" if self._errors else "ready")
            self._deliver_callback(callback, None)

        self._submit(recover, applied, context="measurement.retry")

    def list_saved_records(self, callback: Callable[..., None] | None, *, limit: int | None = None) -> None:
        """Summaries of the stored records, read on the serial worker (QH-1a).

        Public read-only entry point: presentation code must ask for the disk
        contents here instead of probing ``repository``/``store`` itself.  The
        worker keeps the single-writer ordering, the repository stays the only
        file-system authority, and ``callback(listing)`` runs on the owning
        thread with a :class:`~echo_personal_tool.application.saved_records.SavedRecordsListing`.  An empty listing means "no
        records"; a failed listing means "could not read" — the caller must not
        show both as «нет сохранённых исследований» (S-07).
        """
        from echo_personal_tool.application.saved_records import SavedRecordsListing, read_saved_records

        if self._closed:
            self._deliver_callback(callback, SavedRecordsListing(failed=True, error="io"))
            return

        def read() -> object:
            return read_saved_records(self.repository, limit=limit)

        def done(listing: object, error: str | None) -> None:
            self._deliver_callback(
                callback,
                SavedRecordsListing(failed=True, error=safe_failure_code(error, fallback="io")) if error else listing,
            )

        self.submit(read, done)

    def load(
        self,
        studies: Sequence[StudyMetadata],
        callback: Callable[[], None] | None,
        restore: set[str] | None = None,
    ) -> None:
        """Called before exposing the new study set to editable UI.

        ``restore=None`` (open path) applies every study that has a record to the
        RAM store. An explicit set restores only those uids — used when autosave
        is enabled at runtime while studies are already open: their saved records
        are read into the persistence contexts (required for saves) without
        touching the live session; uids with records left out land in
        ``restore_conflicts`` for the caller's RAM-vs-disk resolution.
        """
        # One detached copy serves both the RAM view and the worker read: both only read it.
        snapshot = deepcopy(studies)
        self._studies = {study.study_uid: study for study in snapshot}
        self._suppressed.clear()
        if not self.enabled:
            self._deliver_callback(callback)
            return
        self.status.emit("loading")

        def read() -> dict[str, tuple[StudyMeasurementData | None, _SOURCES, str]]:
            self._contexts.clear()
            self._load_errors.clear()
            # A study that could not be restored stores ``None`` data with the
            # failure code as the status; mypy only saw the first branch here
            # until #325 switched check_untyped_defs on inside this worker.
            results: dict[str, tuple[StudyMeasurementData | None, dict, str]] = {}
            for study in snapshot:
                uid = study.study_uid
                try:
                    sources = describe_study(study)
                    record = self.repository.load(uid)
                    if record and any(
                        key in record["sources"] and record["sources"][key] != value for key, value in sources.items()
                    ):
                        raise MeasurementStorageError("source")
                    self._contexts[uid] = (record, sources)
                    if record:
                        active = set(sources) & set(record["sources"])
                        data = scoped(record["data"], active)
                        partial = bool(set(record["sources"]) - set(sources))
                        if partial:
                            data = replace(data, strain=None)
                        results[uid] = (data, sources, "partial" if partial else "restored")
                    else:
                        results[uid] = (None, sources, "ready")
                except (MeasurementStorageError, OSError, ValueError) as exc:
                    # I/O/unavailable source access is distinct from a checked
                    # descriptor mismatch; neither is silently restored.
                    raw_code = (
                        exc.code
                        if isinstance(exc, MeasurementStorageError)
                        else ("io" if isinstance(exc, OSError) else "source")
                    )
                    code = safe_failure_code(raw_code, fallback="io")
                    log_boundary_failure(logger, "measurement.load", exc, code=code)
                    # Remember why the study has no context so a later save reports the real reason.
                    self._load_errors[uid] = code
                    results[uid] = (None, {}, code)
            return results

        def apply(results: dict[str, tuple[StudyMeasurementData | None, _SOURCES, str]], error: str | None) -> None:
            self.loaded.clear()
            self.sources.clear()
            self._errors.clear()
            self.restore_conflicts = set()
            if error:
                self._errors.add("load")
                self.status.emit(error)
            else:
                for uid, (data, sources, state) in results.items():
                    self.sources[uid] = sources
                    if data is not None:
                        if restore is None or uid in restore:
                            self.store.restore(uid, data)
                            self.restored.emit(uid)
                            self.loaded.add(uid)
                        else:
                            # A saved record exists but the live session owns the
                            # study for now; the caller decides disk vs RAM.
                            self.restore_conflicts.add(uid)
                            continue
                    if state not in ("ready", "restored", "partial"):
                        self._errors.add(uid)
                    self.status.emit(state)
                if self._errors:
                    self.status.emit("blocked")
                elif not results:
                    self.status.emit("ready")
                if restore is not None:
                    # Adoption (runtime enable): a study with no saved record
                    # holds its work only in the RAM store and nothing else
                    # will ever mark it dirty — adopt it now (#323). Conflict
                    # and error entries carry data/state that exclude them.
                    for uid, (data, _sources, state) in results.items():
                        if data is None and state == "ready":
                            self._adopt_live_session(uid)
            self._deliver_callback(callback)

        self._submit(read, apply, context="measurement.load")

    def _adopt_live_session(self, uid: str) -> None:
        """Route unsaved live-session data through the regular dirty path (#323).

        Studies opened while autosave was off hold their work only in the RAM
        store; nothing flags it dirty when autosave is enabled at runtime, so
        without this adoption flush() would report success over an empty
        repository. Empty sessions stay untouched — adopting them would
        fabricate records for studies the user never measured.
        """
        data = self.store.snapshot(uid)
        if data != StudyMeasurementData():
            self.changed(uid, data)

    def adopt_conflicts(self) -> None:
        """Resolution «keep the live session»: RAM is authoritative.

        Marks the studies as loaded so embedded DICOM annotations are not
        re-imported next to the record, and routes the kept RAM session
        through the dirty path so it rewrites the saved record even when the
        user makes no further edits (#323)."""
        adopted = sorted(self.restore_conflicts)
        self.loaded.update(adopted)
        self.restore_conflicts.clear()
        for uid in adopted:
            self._adopt_live_session(uid)
        self.status.emit("dirty" if self._dirty else ("saving" if self._saving else "ready"))

    def save_pending(self) -> None:
        self._timer.stop()
        self._first_dirty = None
        if not self.enabled or not self._dirty or self._saving:
            return
        if self._can_write is not None and not self._can_write():
            self._dirty.clear()
            self.status.emit("permission")
            return
        batch_author = self._author_provider() if self._author_provider is not None else ""
        self._saving = True
        batch, self._dirty = self._dirty, {}
        self._inflight_uids = set(batch)
        batch_versions = {uid: self._versions[uid] for uid in batch}
        batch_epochs = {uid: self._epochs.get(uid, 0) for uid in batch}
        self.status.emit("saving")

        def save() -> tuple[dict[str, str], dict[str, tuple[object, ...]]]:
            failures: dict[str, str] = {}
            written: dict[str, tuple[object, ...]] = {}
            for uid, data in batch.items():
                try:
                    if uid not in self._contexts:
                        raise MeasurementStorageError(self._load_errors.get(uid, "identity"))
                    record, sources = self._contexts[uid]
                    data = committed_data(data, record["data"] if record else None)
                    full = combine(record["data"], data, set(sources)) if record else data
                    full = record_bsa_basis(full)
                    # Provenance is auxiliary: a malformed optional input must not
                    # discard the user's editable measurements. The helper logs only
                    # static operation/code/category data and preserves the save.
                    try:
                        full = record_simpson_basis(full, sources)
                    except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
                        log_boundary_failure(logger, "measurement.save", exc, code="invalid", level=logging.DEBUG)
                    try:
                        full = record_doppler_basis(full)
                    except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
                        log_boundary_failure(logger, "measurement.save", exc, code="invalid", level=logging.DEBUG)
                    try:
                        full = record_derived_snapshot(full)
                    except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
                        log_boundary_failure(logger, "measurement.save", exc, code="invalid", level=logging.DEBUG)
                    # A summary without editable inputs may only be restored against the whole source set.
                    if record and set(record["sources"]) - set(sources):
                        full = replace(full, strain=record["data"].strain)
                    all_sources = {**(record["sources"] if record else {}), **sources}
                    save_kwargs: dict[str, Any] = {"author_id": batch_author} if batch_author else {}
                    try:
                        result = self.repository.save(
                            uid,
                            full,
                            all_sources,
                            record["revision"] if record else 0,
                            **save_kwargs,
                        )
                    except MeasurementStorageError as save_exc:
                        if save_exc.code in ("invalid", "limit") and any(
                            getattr(full, name) is not None
                            for name in ("simpson_basis", "doppler_basis", "derived_snapshot")
                        ):
                            fallback = replace(full, simpson_basis=None, doppler_basis=None, derived_snapshot=None)
                            result = self.repository.save(
                                uid,
                                fallback,
                                all_sources,
                                record["revision"] if record else 0,
                                **save_kwargs,
                            )
                            full = fallback
                        else:
                            raise
                    self._contexts[uid] = (result, sources)
                    written[uid] = (full.bsa_basis, full.simpson_basis, full.doppler_basis, full.derived_snapshot)
                    if self._audit_callback is not None:
                        from echo_personal_tool.infrastructure.measurement_codec import study_key

                        self._audit_callback("saved", study_key(uid), int(result["revision"]))
                except (MeasurementStorageError, OSError) as exc:
                    raw_code = exc.code if isinstance(exc, MeasurementStorageError) else "io"
                    failures[uid] = safe_failure_code(raw_code, fallback="io")
                    log_boundary_failure(logger, "measurement.save", exc, code=failures[uid])
                    if isinstance(exc, OSError) and uid in self._contexts:
                        old_record, active_sources = self._contexts[uid]
                        self._reconcile_write(uid, old_record, full, all_sources, active_sources)
            return failures, written

        def applied(result: tuple[dict[str, str], dict[str, tuple[object, ...]]], error: str | None) -> None:
            self._saving = False
            self._inflight_uids = set()
            if error is None:
                failures, written = result
            else:
                failures, written = dict.fromkeys(batch, error), {}
            current = False
            for uid, data in batch.items():
                # A reset/delete/import barrier owns the newer state.  Do not
                # requeue this old snapshot after a late worker callback.
                if self._epochs.get(uid, 0) != batch_epochs[uid]:
                    continue
                current = True
                if uid in failures:
                    if self._versions.get(uid) == batch_versions[uid] and uid not in self._suppressed:
                        self._dirty.setdefault(uid, data)
                    self._errors.add(uid)
                else:
                    self._errors.discard(uid)
                    self.loaded.add(uid)
                    if uid in written:
                        self.saved.emit(uid, written[uid])
                    self._load_errors.pop(uid, None)
            newer = any(self._versions.get(uid, 0) > batch_versions.get(uid, -1) for uid in self._dirty)
            if newer and self.enabled:
                self.save_pending()  # coalesce edits that arrived during the single in-flight write
            if not current:
                # Every uid of this batch was superseded (discard/close):
                # a late failure must not re-report or re-block the UI.
                return
            current_failures = {
                uid: code for uid, code in failures.items() if self._epochs.get(uid, 0) == batch_epochs[uid]
            }
            self.status.emit(
                next(iter(current_failures.values()))
                if current_failures
                else (
                    "blocked"
                    if self._errors
                    else "saving"
                    if self._saving
                    else "dirty"
                    if self._dirty
                    else "saved_drafts"
                    if any(c.review_pending for d in batch.values() for c in d.contours)
                    else "saved"
                )
            )

        self._submit(save, applied, context="measurement.save")

    def _reconcile_write(
        self,
        uid: str,
        previous: _RECORD | None,
        data: StudyMeasurementData,
        all_sources: _SOURCES,
        active_sources: _SOURCES,
    ) -> None:
        """Worker-only: visible replace is not durable success; only advance retry CAS.

        Never absorb an unrelated revision or acknowledge the failed operation.
        RAM/dirty/error ownership remains with the caller.
        """
        try:
            observed = self.repository.load(uid)
            old_revision = previous["revision"] if previous else 0
            if (
                observed
                and observed["revision"] == old_revision + 1
                and observed["data"] == data
                and observed["sources"] == all_sources
            ):
                self._contexts[uid] = (observed, active_sources)
        except (MeasurementStorageError, OSError) as exc:
            log_boundary_failure(logger, "measurement.reconcile", exc, code="io", level=logging.DEBUG)

    def _reconcile_deleted(self, uids: Iterable[str]) -> None:
        """A failed directory sync may follow a successful unlink (or partial delete).

        Keep RAM for retry; only records now absent may reset their expected
        revision. Existing/conflicting/corrupt records are never overwritten.
        """
        for uid in uids:
            if uid not in self._contexts:
                continue
            try:
                if self.repository.load(uid) is None:
                    self._contexts[uid] = (None, self._contexts[uid][1])
            except (MeasurementStorageError, OSError) as exc:
                log_boundary_failure(logger, "measurement.reconcile", exc, code="io", level=logging.DEBUG)

    def flush(self, timeout_ms: int = 2000) -> bool:
        """Keep Qt processing completion events; a False result means unsaved edits
        remain — the caller offers the office-style save prompt, not a lockout."""
        if self._closed:
            return True
        if not self.enabled and not self._pending:
            return True  # disabled and idle is the default path: never stall the GUI
        for _ in range(2):
            self.save_pending()
            if self._pending:
                loop = QEventLoop()
                timer = QTimer()
                timer.setInterval(10)
                timer.timeout.connect(lambda: loop.quit() if not self._pending else None)
                deadline = QTimer()
                deadline.setSingleShot(True)
                deadline.timeout.connect(loop.quit)
                timer.start()
                deadline.start(timeout_ms)
                loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
                timer.stop()
                deadline.stop()
            if not self._dirty or not self.enabled:
                break
            # A destructive op that failed while draining (delete_all restores
            # the dirty snapshots on error) re-dirties the store after the
            # first save_pending() no-oped on disabled state: retry once so the
            # restored data is written instead of reported unsaved.
        return not self._pending and not self._dirty

    def delete_all(self, callback: Callable[..., None] | None) -> None:
        if self._can_delete is not None and not self._can_delete():
            self.status.emit("permission")
            self._deliver_callback(callback, "permission")
            return
        # UI prevents edits during this operation; discard queued RAM, then delete after in-flight saves.
        affected = set(self._studies) | set(self._contexts) | set(self._dirty) | set(self._versions)
        snapshots = {uid: self.store.snapshot(uid) for uid in affected}
        was_enabled = self.enabled
        self.barrier(*affected, discard_pending=True)
        self.enabled = False
        self.store.on_change = None
        self._dirty.clear()

        def remove() -> None:
            try:
                self.repository.delete_all()
            except OSError:
                self._reconcile_deleted(tuple(self._contexts))
                raise
            self._contexts.clear()
            self._load_errors.clear()

        def applied(_: object, error: str | None) -> None:
            if error:
                # The records were not confirmed deleted. Restore the previous
                # autosave policy and dirty RAM snapshots so retry/export remain
                # possible; do not claim the destructive operation succeeded.
                self.enabled = was_enabled
                self.store.on_change = self.changed if was_enabled else None
                if was_enabled:
                    for uid, snapshot in snapshots.items():
                        self.changed(uid, snapshot)
            else:
                self.loaded.clear()
                self.sources.clear()
                self._dirty.clear()  # an earlier failing save may have requeued data
                if self._audit_callback is not None:
                    self._audit_callback("delete_all", "", 0)
            self.status.emit(error or "disabled")
            self._deliver_callback(callback, error)

        self._submit(remove, applied, context="measurement.delete_all")

    def discard_pending(self) -> bool:
        """Explicit user decision only, and never while a write is in flight."""
        if self._pending:
            return False
        self.enabled = False
        self.store.on_change = None
        self._timer.stop()
        self._dirty.clear()
        self.status.emit("disabled")
        return True

    def discard_unsaved(self) -> bool:
        """Drop queued dirty snapshots of the CURRENT studies; autosave stays on.

        The office-style «Don't save» answer when leaving a study (switch,
        close, app exit): pending writes are abandoned, the RAM store keeps
        whatever the viewer shows until the study is actually left, and later
        edits of other studies save normally.  Safe even while a write is in
        flight: the epoch fence makes its late callback skip the requeue.
        """
        self._timer.stop()
        self._first_dirty = None
        for uid in set(self._dirty) | self._inflight_uids:
            # Fence late callbacks: an in-flight batch already handed to the
            # worker must not requeue its snapshot after this discard.
            self._epochs[uid] = self._epochs.get(uid, 0) + 1
        self._dirty.clear()
        self._errors.clear()
        self.status.emit("ready")
        return True

    def delete_record(self, key: str, callback: Callable[..., None] | None) -> None:
        if self._can_delete is not None and not self._can_delete():
            self.status.emit("permission")
            self._deliver_callback(callback, "permission")
            return
        from echo_personal_tool.infrastructure.measurement_codec import study_key

        uids = set()
        for uid in self.sources:
            try:
                if study_key(uid) == key:
                    uids.add(uid)
            except MeasurementStorageError as exc:
                log_boundary_failure(logger, "measurement.delete", exc, code="invalid", level=logging.DEBUG)
                continue
        self.barrier(*uids, discard_pending=True)
        self._suppressed.update(uids)
        for uid in uids:
            self._dirty.pop(uid, None)

        def remove() -> None:
            try:
                self.repository.delete_key(key)
            except OSError:
                self._reconcile_deleted(uids)
                raise
            for uid in list(self._contexts):
                if study_key(uid) == key:
                    self._contexts.pop(uid)
            for uid in list(self._load_errors):
                try:
                    if study_key(uid) == key:
                        self._load_errors.pop(uid)
                except MeasurementStorageError as exc:
                    log_boundary_failure(logger, "measurement.delete", exc, code="invalid", level=logging.DEBUG)
                    continue

        def applied(_: object, error: str | None) -> None:
            if error:
                # A failed delete must not leave a permanent autosave mute or
                # drop editable RAM.  Requeue the current snapshot for retry;
                # the explicit error still reaches the UI (never false success).
                self._suppressed.difference_update(uids)
                for uid in uids:
                    self.changed(uid, self.store.snapshot(uid))
            else:
                for uid in uids:
                    self._dirty.pop(uid, None)
                    self.loaded.discard(uid)
                if self._audit_callback is not None:
                    self._audit_callback("deleted", key, 0)
            self.status.emit(error or "disabled")
            self._deliver_callback(callback, error)

        self._submit(remove, applied, context="measurement.delete")

    def export_study(self, uid: str, path: Path, callback: Callable[..., None] | None) -> None:
        snapshot = self.store.snapshot(uid)

        def write() -> None:
            from datetime import datetime

            if path.resolve().is_relative_to(self.repository.root.resolve()):
                raise MeasurementStorageError("unsafe_path")
            if uid not in self._contexts:
                if uid not in self._studies:
                    raise MeasurementStorageError("source")
                self._contexts[uid] = (None, describe_study(self._studies[uid]))
            record, sources = self._contexts[uid]
            snapshot_data = committed_data(snapshot, record["data"] if record else None)
            data = combine(record["data"], snapshot_data, set(sources)) if record else snapshot_data
            output = dict(
                format=FORMAT,
                schema_version=VERSION,
                measurement_semantics_version=SEMANTICS_VERSION,
                study_uid=uid,
                revision=1,
                saved_at=datetime.now(_UTC).isoformat(),
                sources={**(record["sources"] if record else {}), **sources},
                data=data,
            )
            self.repository.atomic_write(path, dumps(output))

        self._submit(write, lambda _, error: self._deliver_callback(callback, error), context="measurement.export")

    @staticmethod
    def _import_target_digest(uid: str, sources: dict) -> str:
        return hashlib.sha256(json.dumps([uid, sources], sort_keys=True).encode()).hexdigest()

    def _checked_import_sources(self, uid: str) -> dict:
        # Rehash at preview AND confirmation, not the cached load-time descriptors.
        if uid not in self._studies:
            raise MeasurementStorageError("identity")
        return describe_study(self._studies[uid])

    def _preview_import_record(self, uid: str, path: Path, sources: dict) -> ImportPreview:
        with path.open("rb") as file:
            payload = file.read(MAX_DOCUMENT_BYTES + 1)
        record = loads(payload)
        category_counts = _import_category_counts(record["data"])
        categories = tuple(category for category, _count in category_counts)
        try:
            prepared, remapped = prepare_import(record, self._studies[uid], sources)
            error = ""
            unavailable = 0
        except MeasurementStorageError as exc:
            prepared, remapped = record, 0
            error = safe_failure_code(exc.code, fallback="io")
            unavailable = sum(sources.get(k) != v for k, v in record["sources"].items())
        return ImportPreview(
            compatible=not error,
            error=error,
            categories=categories or ("empty",),
            category_counts=category_counts or (("empty", 0),),
            source_count=len(record["sources"]),
            unavailable_sources=unavailable,
            additional_live_sources=len(set(sources) - set(prepared["sources"])),
            digest=hashlib.sha256(payload).hexdigest(),
            target_digest=self._import_target_digest(uid, sources),
            remapped_sources=remapped,
        )

    def preview_import(self, uid: str, path: Path, callback: Callable[..., None] | None) -> None:
        """Produce an import preview before Replace can affect RAM or disk.

        A malformed, foreign or incompatible export is a failed preview, not a
        confirmation dialog that happens to fail after the user selected
        Replace.  The callback receives one typed projection on the GUI thread.
        """

        def read() -> ImportPreview:
            sources = self._checked_import_sources(uid)
            return self._preview_import_record(uid, Path(path), sources)

        def applied(preview: ImportPreview | None, error: str | None) -> None:
            if error:
                self._deliver_callback(
                    callback, ImportPreview(compatible=False, error=safe_failure_code(error, fallback="io"))
                )
            else:
                self._deliver_callback(callback, preview)

        self._submit(read, applied, context="measurement.import_preview")

    def import_study(
        self,
        uid: str,
        path: Path,
        callback: Callable[..., None] | None,
        *,
        preview: ImportPreview | None,
    ) -> None:
        """Replace one study from a previously previewed export; never merge.

        A preview is mandatory: it is the explicit user-review boundary before
        RAM/disk mutation. Its digest is checked again inside the worker so
        replacing the export between preview and confirmation cannot import
        unchecked bytes.
        """
        if preview is None:
            self._deliver_callback(callback, "invalid")
            return
        if not preview.compatible:
            self._deliver_callback(callback, safe_failure_code(preview.error, fallback="invalid"))
            return
        if not self.flush():
            self._deliver_callback(callback, "blocked")
            return
        self.barrier(uid)
        import_epoch = self._epochs.get(uid, 0)

        def read() -> tuple[StudyMeasurementData, _SOURCES]:
            sources = self._checked_import_sources(uid)
            if self._import_target_digest(uid, sources) != preview.target_digest:
                raise MeasurementStorageError("source")
            current = self._contexts[uid][0] if uid in self._contexts else None
            with Path(path).open("rb") as file:
                payload = file.read(MAX_DOCUMENT_BYTES + 1)
            if hashlib.sha256(payload).hexdigest() != preview.digest:
                raise MeasurementStorageError("conflict")
            record, remapped = prepare_import(loads(payload), self._studies[uid], sources)
            if remapped != preview.remapped_sources:
                raise MeasurementStorageError("conflict")
            # Replacement is deliberately a full imported record.  In
            # particular, an empty category is an explicit deletion, not a
            # merge with RAM or the old repository record.
            if self._can_write is not None and not self._can_write():
                raise MeasurementStorageError("permission")
            if self.enabled:
                import_author = self._author_provider() if self._author_provider is not None else ""
                import_kwargs: dict[str, Any] = {"author_id": import_author} if import_author else {}
                try:
                    record = self.repository.save(
                        uid,
                        record["data"],
                        record["sources"],
                        current["revision"] if current else 0,
                        **import_kwargs,
                    )
                except OSError:
                    self._reconcile_write(uid, current, record["data"], record["sources"], sources)
                    raise
            self._contexts[uid] = (record, sources)
            return record["data"], sources

        def applied(result: tuple[StudyMeasurementData, _SOURCES], error: str | None) -> None:
            if not error and self._epochs.get(uid, 0) == import_epoch:
                data, sources = result
                self.sources[uid] = sources
                self.store.restore(uid, data)
                self.restored.emit(uid)
                self.loaded.add(uid)
                self._suppressed.discard(uid)
                self._errors.discard(uid)
                self.status.emit("restored")
            elif not error:
                # A later reset/delete/import owns RAM.  Do not tell the caller
                # the older import succeeded against the active study state.
                error = "conflict"
            self._deliver_callback(callback, safe_failure_code(error, fallback="io") if error else None)

        self._submit(read, applied, context="measurement.import")

    def close(self, timeout_ms: int = 2000) -> bool:
        first_close = not self._closed
        if first_close:
            if not self.flush(timeout_ms=timeout_ms):
                return False
            # Stop new work once the final flush succeeds; preserve the close
            # future so subsequent calls can observe its actual terminal result.
            self._closed = True
        timeout_s = max(0.001, float(timeout_ms) / 1000.0)
        try:
            if first_close:
                self._close_future = self._executor.submit(self.repository.close)
            if self._close_future is None:
                return False  # submission itself failed on the first attempt
            self._close_future.result(timeout=timeout_s)
            return True
        except (CancelledError, OSError, RuntimeError, TimeoutError) as exc:
            code = "timeout" if isinstance(exc, TimeoutError) else "io"
            log_boundary_failure(logger, "measurement.close", exc, code=code)
            return False
        finally:
            if first_close:
                self._executor.shutdown(wait=False, cancel_futures=True)
