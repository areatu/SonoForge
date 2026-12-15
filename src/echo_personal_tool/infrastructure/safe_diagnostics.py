"""Small privacy-safe projection for known error boundaries, not a log sanitizer.

Only static operation/code tokens and a coarse exception category are emitted.
Never serialize exception messages, arguments, custom class names or tracebacks.
This does not change UI outcomes or make other/raw logging PHI-free.
"""

from __future__ import annotations

import logging
import re

_OPERATIONS = frozenset(
    {
        "measurement.task",
        "measurement.list",
        "measurement.load",
        "measurement.save",
        "measurement.reconcile",
        "measurement.delete_all",
        "measurement.delete",
        "measurement.export",
        "measurement.import",
        "measurement.import_preview",
        "measurement.retry",
        "measurement.close",
        "measurements.vault",
        "ef_validation.cli",
        "model_to_data.cli",
        "model_to_data.study",
        "persistence.source",
        "calibration.manual",
        "calibration.auto",
        "calibration.grid",
        # Item 2 of the 2026-11-06 list: the tick-derived time axis of a Doppler
        # spectrum asks the scale detector, whose failures stay on the boundary.
        "doppler.tick_time",
        # Samsung calibration probes optional ROI/baseline fallbacks. Their
        # diagnostics must remain projectable without formatting parser errors.
        "vendor_calibration.dark_band_roi",
        "vendor_calibration.samsung_baseline",
        "contour.assist",
        "diagnostics.bundle",
        "dicom.annotations",
        "dicom.decode",
        "dicom.deidentify",
        "dicom.dimse",
        "dicom.orthanc",
        "dicom.query",
        "dicom.retrieve",
        "dicom.session",
        "local_scan.study_datetime",
        "dicom.upload",
        "dicom.waveform",
        "frame.load",
        "i18n.format",
        "i18n.load",
        "i18n.reload",
        "media.video_reader",
        "video.metadata",
        "bench.pixel_spacing",
        "heart_rate.estimate",
        "heart_rate.ecg",
        "cine_phase.detect",
        "cine_phase.ecg",
        "cine_phase.strip",
        "optical_flow.refine",
        "speckle.track",
        "speckle.la_strain",
        "speckle.rv_strain",
        "mp4.export",
        "dcm.export",
        "orthanc.download",
        "orthanc.export",
        "orthanc.preview",
        "orthanc.upload",
        "onnx.submit",
        "auto_ef.validation",
        "onnx.result",
        "onnx.timeout",
        "onnx.cleanup",
        "patient.demographics",
        "presenter.sync",
        "reference.bridge",
        "reference.dialog",
        "reference.phrases",
        "report.conclusion",
        "report.export",
        "report.print",
        "report.render",
        "runtime.opengl",
        "runtime.setup",
        "runtime.startup",
        "scanner.dicom_datetime",
        "scanner.dicom_instance",
        "scanner.dicom_study_uid",
        "scanner.error_log",
        "scanner.image_instance",
        "scanner.legacy_log_migration",
        "scanner.mp4_instance",
        "scanner.study_folder",
        "scanner.worker",
        "strain.gold_contour",
        "strain.window",
        "ui.cleanup",
        "viewer.context_propagate",
        "viewer.context_sync",
        "magnifier.configure",
        "results_overlay.apply_style",
        "tags_overlay.apply_style",
        "crash.main",
        "crash.thread",
        "logging.qt_message",
        "logging.cleanup",
        "auth.startup",
        "audit.append",
        "animations.reduce_motion",
        "deidentify.transfer_syntax",
        "diagnostics.peak_rss_psutil",
        "diagnostics.peak_rss_resource",
        "diagnostics.process_handle",
        "diagnostics.rss",
        "dicom_session.decode_color_frame",
        "dicom_session.decode_frame",
        "doppler.basis",
        "doppler.calibration.read",
        "frame_panels.read",
        "html_exporter.embed_image",
        "multiview.playing_probe",
        "presenter_diagnostics.brightness",
        "presenter_view.framebuffer_brightness",
        "presenter_view.hit_test",
        "presenter_view.preference_merge",
        "preview.decode",
        "simpson.basis",
        "styled_dialogs.recents_strip",
        "support.os_build_probe",
        "system_profiler.gl_import",
        "system_profiler.gl_renderer",
        "system_profiler.remote_session",
        "tabs.active_probe",
        "tag_inspector.read",
        "theme.macos_theme",
        "theme.reduce_motion_probe",
        "theme.windows_theme",
        "thumbnail.size_probe",
        "ui_scale.restart",
        "ui_scale.screen_width",
        "vendor_calibration.baseline",
        "viewer_clip_context.read",
        "win32_chrome.api_probe",
    }
)
_CODES = frozenset(
    {
        "io",
        "identity",
        "invalid",
        "limit",
        "source",
        "unaccepted",
        "version",
        "busy",
        "conflict",
        "quota",
        "unsafe_path",
        "blocked",
        "permission",
        "corrupt",
        "corrupt_store",
        "corrupt_tail",
        "short_write",
        "io_error",
        "storage_error",
        "inference",
        "timeout",
        "cleanup",
        "cancelled",
        "no_adapter",
        "not_received",
        "move_destination",
        "all_sources_failed",
        "no_adapters",
        "scan",
        "load",
        "encrypted_unavailable",
        "key_unavailable",
        "key_mismatch",
        "decryption_failed",
        "encryption_failed",
        "unsupported_envelope",
        "vault_locked",
        "unexpected",
    }
)
# Order matters: TimeoutError is an OSError subclass. Unknown/custom classes
# fall back to a built-in parent, never to their potentially identifying name.
_CATEGORIES = (TimeoutError, OSError, ValueError, TypeError, RuntimeError, MemoryError)
_SAFE_LOG_LINE = re.compile(
    r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} "
    r"\[(?:DEBUG|INFO|WARNING|ERROR|CRITICAL)\] [A-Za-z0-9_.-]+: "
    r"operation=(?P<operation>[a-z0-9_.]+) code=(?P<code>[a-z_]+) error_type=(?P<category>[A-Za-z]+)$"
)
_SAFE_CATEGORIES = frozenset(kind.__name__ for kind in _CATEGORIES) | {"Exception", "QtMessage"}


def project_safe_diagnostic_lines(text: str) -> str:
    """Project only complete, allowlisted boundary events into shareable logs.

    Raw session/crash logs are useful locally but contain untrusted tracebacks,
    Qt messages and exception text.  Support bundles may include only events
    written in the strict ``log_boundary_failure`` schema; the logger name,
    timestamp and all other producer text are discarded.
    """
    safe_lines: list[str] = []
    for line in text.splitlines():
        match = _SAFE_LOG_LINE.fullmatch(line)
        if match is None:
            continue
        operation = match.group("operation")
        code = match.group("code")
        category = match.group("category")
        if operation not in _OPERATIONS or code not in _CODES or category not in _SAFE_CATEGORIES:
            continue
        safe_lines.append(f"operation={operation} code={code} error_type={category}")
    return "\n".join(safe_lines)


def log_boundary_event(
    logger: logging.Logger,
    operation: str,
    code: str,
    category: str,
    *,
    level: int = logging.WARNING,
) -> None:
    """Emit a fully static allowlisted diagnostic event without an exception object."""
    operation = operation if type(operation) is str and operation in _OPERATIONS else "unknown"
    code = safe_failure_code(code)
    category = category if type(category) is str and category in _SAFE_CATEGORIES else "Exception"
    logger.log(
        level,
        "operation=%s code=%s error_type=%s",
        operation,
        code,
        category,
        exc_info=None,
        stack_info=False,
    )


def safe_failure_code(code: object, *, fallback: str = "unexpected") -> str:
    """Return only a stable, approved diagnostic/status code.

    Storage boundaries may receive a custom ``MeasurementStorageError.code``
    from an adapter or a fault-injection test.  It must not cross into a UI
    status or log line as arbitrary text, where it can carry a path, UID or
    payload fragment.
    """
    if type(code) is str and code in _CODES:
        return code
    return fallback if type(fallback) is str and fallback in _CODES else "unexpected"


def safe_error_category(error: BaseException | object) -> str:
    """Return a coarse built-in exception category, never a custom class name."""
    if isinstance(error, BaseException):
        return next((kind.__name__ for kind in _CATEGORIES if isinstance(error, kind)), "Exception")
    return "Exception"


def log_boundary_failure(
    logger: logging.Logger,
    operation: str,
    error: BaseException,
    *,
    code: str = "unexpected",
    level: int = logging.WARNING,
) -> None:
    """Record allowlisted context without formatting the untrusted exception."""
    log_boundary_event(logger, operation, code, safe_error_category(error), level=level)
