"""DIMSE client implementation using pynetdicom."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from io import BytesIO
from typing import Any, Protocol, TypeVar, cast

import pydicom
from pydicom.dataset import Dataset
from pynetdicom import AE, StoragePresentationContexts, build_role, evt
from pynetdicom.sop_class import (
    StudyRootQueryRetrieveInformationModelFind,
    StudyRootQueryRetrieveInformationModelGet,
    StudyRootQueryRetrieveInformationModelMove,
    Verification,
)

from echo_personal_tool.application.transport_policy import (
    Decision,
    Finding,
    InsecureException,
    TransportPolicyError,
    Verdict,
    evaluate_dimse,
)
from echo_personal_tool.domain.exceptions import DimseAssociationError as DimseAssociationError
from echo_personal_tool.domain.models.orthanc import InstanceInfo, SeriesInfo, StudyInfo
from echo_personal_tool.domain.ports import CMoveResult
from echo_personal_tool.infrastructure.dimse_find_mapper import (
    map_instance,
    map_series,
    map_study,
)
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure
from echo_personal_tool.infrastructure.server_settings import (
    ServerSettings,
    effective_exceptions_for_settings,
)

logger = logging.getLogger(__name__)

_MOVE_DESTINATION_UNKNOWN = 0xA801

_Found = TypeVar("_Found")


class _Association(Protocol):
    """The slice of ``pynetdicom.Association`` this client actually uses.

    pynetdicom ships no type stubs, so the real object is ``Any`` to mypy and
    every call on it went unchecked until ``attr-defined`` was re-enabled
    (issue 325). Naming the surface keeps the calls checked without pretending
    we type the whole library; the return values stay ``Any`` because they are
    pynetdicom's own status/identifier objects.
    """

    is_established: bool

    def release(self) -> None: ...

    def abort(self) -> None: ...

    def send_c_echo(self) -> Any: ...

    def send_c_find(self, query: Dataset, model: object) -> Iterable[tuple[Any, Any]]: ...

    def send_c_get(self, query: Dataset, model: object) -> Iterable[tuple[Any, Any]]: ...

    def send_c_move(self, query: Dataset, move_aet: str, model: object) -> Iterable[tuple[Any, Any]]: ...

    def send_c_store(self, dataset: Dataset, msg_id: int | None = None) -> Any: ...


# DimseAssociationError lives in domain.exceptions since it is part of the
# DimseClient port contract; the name stays importable from this module for
# backwards compatibility.
class DimseTlsError(DimseAssociationError):
    """Raised when a DIMSE TLS handshake or certificate check fails (no plaintext downgrade)."""


class DimseMoveDestinationError(DimseAssociationError):
    """Raised when PACS does not know the C-MOVE destination AE."""


class PynetdimseClient:
    """DimseClient implementation via pynetdicom."""

    def __init__(
        self,
        *,
        ae_title: str = "ECHO2026",
        called_ae: str = "ORTHANC",
        host: str = "127.0.0.1",
        port: int = 4242,
        timeout_s: float = 10.0,
        use_tls: bool = False,
        tls_verify: bool = True,
        tls_ca_path: str = "",
        tls_cert_path: str = "",
        tls_key_path: str = "",
        exceptions: Iterable[InsecureException] = (),
        allow_insecure_transport: bool = False,
        needs_confirmation: bool = False,
    ) -> None:
        self._ae_title = ae_title
        self._called_ae = called_ae
        self._host = host
        self._port = port
        self._timeout_s = timeout_s
        self._use_tls = use_tls
        self._tls_verify = tls_verify
        self._tls_ca_path = tls_ca_path
        self._tls_cert_path = tls_cert_path
        self._tls_key_path = tls_key_path
        self._needs_confirmation = bool(needs_confirmation)
        self._allow_insecure_transport = bool(allow_insecure_transport)
        self._exceptions: tuple[InsecureException, ...] = tuple(exceptions)
        if self._allow_insecure_transport and not self._exceptions and not self._needs_confirmation:
            decision = evaluate_dimse(
                self._host,
                self._port,
                use_tls=self._use_tls,
                tls_verify=self._tls_verify,
                tls_ca_path=self._tls_ca_path,
                exceptions=(),
            )
            if decision.requires_exception and decision.endpoint is not None:
                self._exceptions = (InsecureException.for_endpoint(decision.endpoint),)

    @classmethod
    def from_settings(cls, settings: ServerSettings) -> PynetdimseClient:
        return cls(
            ae_title=settings.dimse_ae_title,
            called_ae=settings.dimse_called_ae,
            host=settings.dimse_host,
            port=settings.dimse_port,
            timeout_s=settings.network_timeout,
            use_tls=settings.dimse_use_tls,
            tls_verify=settings.dimse_tls_verify,
            tls_ca_path=settings.dimse_tls_ca_path,
            tls_cert_path=settings.dimse_tls_cert_path,
            tls_key_path=settings.dimse_tls_key_path,
            exceptions=effective_exceptions_for_settings(settings),
            needs_confirmation=settings.needs_confirmation,
        )

    def _ensure_transport_allowed(self) -> Decision:
        if getattr(self, "_needs_confirmation", False):
            raw = evaluate_dimse(
                self._host,
                self._port,
                use_tls=self._use_tls,
                tls_verify=self._tls_verify,
                tls_ca_path=self._tls_ca_path,
                exceptions=(),
            )
            if raw.blocked:
                raise TransportPolicyError(raw)
            raise TransportPolicyError(
                Decision(
                    Verdict.BLOCK,
                    "block-needs-confirmation",
                    findings=(
                        Finding(
                            "needs-confirmation",
                            "stored server profile requires transport security confirmation before network access",
                        ),
                    ),
                    endpoint=raw.endpoint,
                    requires_exception=True,
                )
            )
        decision = evaluate_dimse(
            self._host,
            self._port,
            use_tls=self._use_tls,
            tls_verify=self._tls_verify,
            tls_ca_path=self._tls_ca_path,
            exceptions=getattr(self, "_exceptions", ()),
        )
        if decision.blocked:
            raise TransportPolicyError(decision)
        return decision

    def _default_tls_args(self, tls_args: tuple | None) -> tuple | None:
        if tls_args is None and self._use_tls:
            return self._build_tls_context(
                use_tls=self._use_tls,
                verify=self._tls_verify,
                ca_path=self._tls_ca_path,
                cert_path=self._tls_cert_path,
                key_path=self._tls_key_path,
            )
        return tls_args

    def _raise_association_error(self, tls_args: tuple | None, cause: Exception | None = None) -> None:
        if tls_args is not None or self._use_tls:
            detail = f" ({cause})" if cause is not None else ""
            raise DimseTlsError(
                f"Cannot associate with {self._host}:{self._port} (called AE: {self._called_ae}): "
                f"TLS handshake or certificate verification failed{detail}; refusing plaintext fallback."
            ) from cause
        raise DimseAssociationError(
            f"Cannot associate with {self._host}:{self._port} (called AE: {self._called_ae})"
        ) from cause

    def _build_tls_context(
        self,
        *,
        use_tls: bool = False,
        verify: bool = True,
        ca_path: str = "",
        cert_path: str = "",
        key_path: str = "",
    ) -> tuple | None:
        """Build SSL context for TLS association."""
        if not use_tls:
            return None

        import ssl

        ssl_cx = ssl.create_default_context()
        if ca_path:
            ssl_cx.load_verify_locations(cafile=ca_path)
        if not verify:
            logger.warning("TLS certificate verification DISABLED — MITM risk!")
            ssl_cx.check_hostname = False
            ssl_cx.verify_mode = ssl.CERT_NONE
        if cert_path and key_path:
            ssl_cx.load_cert_chain(certfile=cert_path, keyfile=key_path)
        return (ssl_cx, self._host)

    def _build_ae(self) -> AE:
        ae = AE(ae_title=self._ae_title)
        ae.acse_timeout = self._timeout_s
        ae.dimse_timeout = self._timeout_s
        ae.network_timeout = self._timeout_s
        ae.add_requested_context(Verification)
        ae.add_requested_context(StudyRootQueryRetrieveInformationModelFind)
        for ctx in StoragePresentationContexts:
            if ctx.abstract_syntax is not None:
                ae.add_requested_context(ctx.abstract_syntax)
        return ae

    def _associate(self, tls_args: tuple | None = None) -> _Association:
        self._ensure_transport_allowed()
        ae = self._build_ae()
        effective_tls = self._default_tls_args(tls_args)
        try:
            assoc = ae.associate(
                self._host,
                self._port,
                ae_title=self._called_ae,
                tls_args=effective_tls,
            )
        except Exception as exc:  # noqa: BLE001
            self._raise_association_error(effective_tls, exc)
        if not assoc.is_established:
            self._raise_association_error(effective_tls)
        # pynetdicom is a `follow_imports = "skip"` dependency (#325).
        return cast(_Association, assoc)

    def c_echo(self) -> bool:
        """C-ECHO — verify connection to DICOM node."""
        self._ensure_transport_allowed()
        try:
            assoc = self._associate()
            try:
                status = assoc.send_c_echo()
                return bool(status and status.Status == 0x0000)
            finally:
                assoc.release()
        except TransportPolicyError:
            raise
        except DimseAssociationError:
            return False
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "dicom.dimse", exc, code="io", level=logging.DEBUG)
            return False

    def c_find_studies(
        self,
        *,
        patient_name: str | None = None,
        patient_id: str | None = None,
        study_date: str | None = None,
        study_uids: Sequence[str] | None = None,
    ) -> list[StudyInfo]:
        """C-FIND at STUDY level using Study Root model.

        ``study_uids`` looks up the given studies one C-FIND per UID (UID-list
        matching is not universally supported by SCPs); the caller uses it to
        resolve a handful of locally noted studies.
        """
        if study_uids:
            results: list[StudyInfo] = []
            for uid in study_uids:
                ds = Dataset()
                ds.QueryRetrieveLevel = "STUDY"
                ds.StudyInstanceUID = str(uid)
                ds.PatientName = ""
                ds.PatientID = ""
                ds.StudyDate = ""
                ds.StudyDescription = ""
                ds.NumberOfStudyRelatedSeries = ""
                results.extend(self._c_find(ds, map_study))
            return results
        ds = Dataset()
        ds.QueryRetrieveLevel = "STUDY"
        ds.StudyInstanceUID = ""
        ds.PatientName = f"*{patient_name}*" if patient_name else ""
        ds.PatientID = f"*{patient_id}*" if patient_id else ""
        ds.StudyDate = study_date or ""
        ds.StudyDescription = ""
        ds.NumberOfStudyRelatedSeries = ""
        return self._c_find(ds, map_study)

    def c_find_series(self, study_uid: str) -> list[SeriesInfo]:
        """C-FIND at SERIES level using Study Root model."""
        ds = Dataset()
        ds.QueryRetrieveLevel = "SERIES"
        ds.StudyInstanceUID = study_uid
        ds.SeriesInstanceUID = ""
        ds.Modality = ""
        ds.SeriesDescription = ""
        ds.NumberOfSeriesRelatedInstances = ""
        return self._c_find(ds, lambda identifier: map_series(identifier, study_uid))

    def c_find_instances(self, study_uid: str, series_uid: str) -> list[InstanceInfo]:
        """C-FIND at IMAGE level using Study Root model."""
        ds = Dataset()
        ds.QueryRetrieveLevel = "IMAGE"
        ds.StudyInstanceUID = study_uid
        ds.SeriesInstanceUID = series_uid
        ds.SOPInstanceUID = ""
        return self._c_find(
            ds,
            lambda identifier: map_instance(identifier, study_uid, series_uid),
        )

    def _c_find(self, query_ds: Dataset, mapper: Callable[[Dataset], _Found]) -> list[_Found]:
        """Run a C-FIND query.

        Unlike previous behaviour (which swallowed errors and returned an
        empty list — indistinguishable from "no results"), failures such as a
        refused association, timeout or mid-query connection loss raise
        :class:`DimseAssociationError`. Callers in auto-fallback mode catch
        the error and try the next protocol; explicit-source callers surface
        it to the UI.
        """
        self._ensure_transport_allowed()
        results: list = []
        assoc = None
        try:
            assoc = self._associate()
        except TransportPolicyError:
            raise
        except DimseTlsError:
            raise
        except Exception as exc:
            log_boundary_failure(logger, "dicom.dimse", exc, code="io", level=logging.WARNING)
            raise DimseAssociationError(f"C-FIND association failed: {exc}") from exc
        try:
            responses = assoc.send_c_find(query_ds, StudyRootQueryRetrieveInformationModelFind)
            for status, identifier in responses:
                if status is None:
                    raise DimseAssociationError("C-FIND: connection lost")
                if status.Status in (0xFF00, 0xFF01):
                    if identifier is not None:
                        results.append(mapper(identifier))
                elif status.Status == 0x0000:
                    break
        except DimseAssociationError:
            raise
        except Exception as exc:
            log_boundary_failure(logger, "dicom.dimse", exc, code="io", level=logging.WARNING)
            raise DimseAssociationError(f"C-FIND failed: {exc}") from exc
        finally:
            assoc.release()
        return results

    def c_store(self, dicom_bytes: bytes) -> bool:
        """C-STORE a single DICOM object."""
        self._ensure_transport_allowed()
        try:
            ds = pydicom.dcmread(BytesIO(dicom_bytes), force=True)
            assoc = self._associate()
            try:
                status = assoc.send_c_store(ds)
                return bool(status and status.Status == 0x0000)
            finally:
                assoc.release()
        except TransportPolicyError:
            raise
        except DimseAssociationError:
            return False
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "dicom.dimse", exc, code="io", level=logging.WARNING)
            return False

    def c_get_instance(
        self,
        study_uid: str,
        series_uid: str,
        instance_uid: str,
        *,
        tls_args: tuple | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> bytes:
        """Download a single instance via C-GET."""
        self._ensure_transport_allowed()
        received: dict[str, bytes] = {}

        def _handle_store(event: evt.Event) -> int:
            ds = event.dataset
            sop_uid = str(ds.SOPInstanceUID)
            file_meta = getattr(event, "file_meta", None)
            if file_meta is None:
                from pydicom.dataset import FileMetaDataset

                file_meta = FileMetaDataset()
            if not file_meta.get("TransferSyntaxUID"):
                from pydicom.uid import ExplicitVRLittleEndian

                file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
            ds.file_meta = file_meta
            buf = BytesIO()
            ds.save_as(buf, enforce_file_format=True)
            received[sop_uid] = buf.getvalue()
            return 0x0000

        ae = AE(ae_title=self._ae_title)
        ae.acse_timeout = self._timeout_s
        ae.dimse_timeout = self._timeout_s
        ae.network_timeout = self._timeout_s
        ae.add_requested_context(StudyRootQueryRetrieveInformationModelGet)
        storage_sop_classes = [
            ctx.abstract_syntax for ctx in StoragePresentationContexts if ctx.abstract_syntax is not None
        ]
        for sop_class in storage_sop_classes:
            ae.add_requested_context(sop_class)

        effective_tls = self._default_tls_args(tls_args)
        try:
            assoc = ae.associate(
                self._host,
                self._port,
                ae_title=self._called_ae,
                ext_neg=[build_role(sop_class, scp_role=True) for sop_class in storage_sop_classes],
                evt_handlers=[(evt.EVT_C_STORE, _handle_store)],
                tls_args=effective_tls,
            )
        except Exception as exc:  # noqa: BLE001
            self._raise_association_error(effective_tls, exc)
        if not assoc.is_established:
            self._raise_association_error(effective_tls)

        try:
            ds = Dataset()
            ds.QueryRetrieveLevel = "IMAGE"
            ds.StudyInstanceUID = study_uid
            ds.SeriesInstanceUID = series_uid
            ds.SOPInstanceUID = instance_uid

            for status, _identifier in assoc.send_c_get(ds, StudyRootQueryRetrieveInformationModelGet):
                if is_cancelled and is_cancelled():
                    assoc.abort()
                    raise DimseAssociationError("C-GET cancelled")
                if status is None:
                    raise DimseAssociationError("C-GET: connection lost")
                if status.Status == 0x0000:
                    break
                if status.Status in (0xFF00, 0xFF01):
                    continue
                if status.Status >= 0xA000:
                    raise DimseAssociationError(f"C-GET failed with status 0x{status.Status:04X}")
        finally:
            assoc.release()

        if instance_uid not in received:
            raise DimseAssociationError(f"C-GET: instance {instance_uid} not received")
        return received[instance_uid]

    def c_move_instances(
        self,
        study_uid: str,
        series_uid: str,
        instance_uids: list[str],
        *,
        move_destination_ae: str,
        scp_host: str,
        scp_port: int,
        received: dict[str, bytes],
        tls_args: tuple | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> CMoveResult:
        """Download instances via C-MOVE to embedded Storage SCP."""
        self._ensure_transport_allowed()
        ae = AE(ae_title=self._ae_title)
        ae.acse_timeout = self._timeout_s
        ae.dimse_timeout = self._timeout_s
        ae.network_timeout = self._timeout_s
        ae.add_requested_context(StudyRootQueryRetrieveInformationModelMove)

        effective_tls = self._default_tls_args(tls_args)
        try:
            assoc = ae.associate(
                self._host,
                self._port,
                ae_title=self._called_ae,
                tls_args=effective_tls,
            )
        except Exception as exc:  # noqa: BLE001
            self._raise_association_error(effective_tls, exc)
        if not assoc.is_established:
            self._raise_association_error(effective_tls)

        try:
            # Build query for all instances in series
            ds = Dataset()
            ds.QueryRetrieveLevel = "IMAGE"
            ds.StudyInstanceUID = study_uid
            ds.SeriesInstanceUID = series_uid
            ds.SOPInstanceUID = ""

            # Send C-MOVE
            responses = assoc.send_c_move(
                ds,
                move_destination_ae,
                StudyRootQueryRetrieveInformationModelMove,
            )

            completed = 0
            failed = 0
            warning = 0

            for status, _identifier in responses:
                if is_cancelled is not None and is_cancelled():
                    assoc.abort()
                    raise DimseAssociationError("C-MOVE cancelled")
                if status is None:
                    break
                if status.Status == 0x0000:
                    break
                if status.Status in (0xFF00, 0xFF01):
                    # Pending - check sub-operation counts
                    if hasattr(status, "NumberOfCompletedSuboperations"):
                        completed = status.NumberOfCompletedSuboperations
                    if hasattr(status, "NumberOfFailedSuboperations"):
                        failed = status.NumberOfFailedSuboperations
                    if hasattr(status, "NumberOfWarningSuboperations"):
                        warning = status.NumberOfWarningSuboperations
                elif status.Status == _MOVE_DESTINATION_UNKNOWN:
                    raise DimseMoveDestinationError(
                        "C-MOVE: unknown move destination AE — add an entry in Orthanc "
                        "DicomModalities (Host/Port must match SCP bind address)."
                    )
                elif status.Status >= 0xA000:
                    failed += 1

        finally:
            assoc.release()

        return CMoveResult(completed=completed, failed=failed, warning=warning)

    def c_move_series(
        self,
        study_uid: str,
        series_uid: str,
        *,
        move_destination_ae: str,
        scp_host: str,
        scp_port: int,
        received: dict[str, bytes],
        tls_args: tuple | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> CMoveResult:
        """Download all instances in a series via C-MOVE (series-level query)."""
        self._ensure_transport_allowed()
        ae = AE(ae_title=self._ae_title)
        ae.acse_timeout = self._timeout_s
        ae.dimse_timeout = self._timeout_s
        ae.network_timeout = self._timeout_s
        ae.add_requested_context(StudyRootQueryRetrieveInformationModelMove)

        effective_tls = self._default_tls_args(tls_args)
        try:
            assoc = ae.associate(
                self._host,
                self._port,
                ae_title=self._called_ae,
                tls_args=effective_tls,
            )
        except Exception as exc:  # noqa: BLE001
            self._raise_association_error(effective_tls, exc)
        if not assoc.is_established:
            self._raise_association_error(effective_tls)

        try:
            # Series-level query — more efficient than per-instance
            ds = Dataset()
            ds.QueryRetrieveLevel = "SERIES"
            ds.StudyInstanceUID = study_uid
            ds.SeriesInstanceUID = series_uid

            responses = assoc.send_c_move(
                ds,
                move_destination_ae,
                StudyRootQueryRetrieveInformationModelMove,
            )

            completed = 0
            failed = 0
            warning = 0

            for status, _identifier in responses:
                if is_cancelled is not None and is_cancelled():
                    assoc.abort()
                    raise DimseAssociationError("C-MOVE cancelled")
                if status is None:
                    break
                if status.Status == 0x0000:
                    break
                if status.Status in (0xFF00, 0xFF01):
                    if hasattr(status, "NumberOfCompletedSuboperations"):
                        completed = status.NumberOfCompletedSuboperations
                    if hasattr(status, "NumberOfFailedSuboperations"):
                        failed = status.NumberOfFailedSuboperations
                    if hasattr(status, "NumberOfWarningSuboperations"):
                        warning = status.NumberOfWarningSuboperations
                elif status.Status == _MOVE_DESTINATION_UNKNOWN:
                    raise DimseMoveDestinationError(
                        "C-MOVE: unknown move destination AE — add an entry in Orthanc "
                        "DicomModalities (Host/Port must match SCP bind address)."
                    )
                elif status.Status >= 0xA000:
                    failed += 1

        finally:
            assoc.release()

        return CMoveResult(completed=completed, failed=failed, warning=warning)
