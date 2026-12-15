"""Unit tests for OrthancDownloadWorker."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from echo_personal_tool.application.workers.orthanc_download_worker import (
    DownloadFailure,
    OrthancDownloadWorker,
    aggregate_error_messages,
)
from echo_personal_tool.domain.models.orthanc import InstanceInfo
from echo_personal_tool.infrastructure.fake_dicom_web_client import FakeDicomWebClient
from echo_personal_tool.infrastructure.orthanc_cache import OrthancSessionCache
from echo_personal_tool.infrastructure.server_settings import ServerSettings

FIXTURES = Path("tests/fixtures/orthanc")
STUDY_UID = "1.2.410.200001.1.1185.2062614048.1.20240404.1120546412.448.1"
SERIES_UID = "1.2.410.200001.1.1185.2062614048.1.20240404.1120546412.448.2"
INSTANCE_UID = "1.2.410.200001.1.1185.2062614048.1.20240404.1120546412.448.3"


class _SignalCapture:
    def __init__(self) -> None:
        self.progress: list[tuple[int, int, str]] = []
        self.series_done: list[tuple[str, str]] = []
        self.done: list[tuple[str, str]] = []
        self.failed: list[tuple[str, str]] = []
        self.partial_failed: list[tuple[str, str]] = []
        self.cancelled: list[str] = []

    def connect(self, worker: OrthancDownloadWorker) -> None:
        worker.signals.progress.connect(
            lambda current, total, series_uid: self.progress.append((current, total, series_uid))
        )
        worker.signals.series_done.connect(lambda series_uid, status: self.series_done.append((series_uid, status)))
        worker.signals.done.connect(lambda session_id, study_uid: self.done.append((session_id, study_uid)))
        worker.signals.failed.connect(lambda uid, message: self.failed.append((uid, message)))
        worker.signals.partial_failed.connect(lambda uid, message: self.partial_failed.append((uid, message)))
        worker.signals.cancelled.connect(lambda session_id: self.cancelled.append(session_id))


class _FailingDownloadClient(FakeDicomWebClient):
    def download_instance(self, study_uid: str, series_uid: str, instance_uid: str) -> bytes:
        raise TimeoutError("WADO timeout")


class _PartialDownloadClient(FakeDicomWebClient):
    def query_instances(self, study_uid: str, series_uid: str) -> list[InstanceInfo]:
        return [
            InstanceInfo(INSTANCE_UID, SERIES_UID, STUDY_UID),
            InstanceInfo("1.2.410.200001.1.1185.2062614048.1.20240404.1120546412.448.4", SERIES_UID, STUDY_UID),
        ]

    def download_instance(self, study_uid: str, series_uid: str, instance_uid: str) -> bytes:
        return b"downloaded-payload"


class _QueryErrorClient(FakeDicomWebClient):
    def query_instances(self, study_uid: str, series_uid: str) -> list[InstanceInfo]:
        raise RuntimeError("QIDO failed")


class _SlowDownloadClient(FakeDicomWebClient):
    def __init__(self, worker: OrthancDownloadWorker, fixtures_dir: Path | None = None) -> None:
        super().__init__(fixtures_dir)
        self._worker = worker
        self._calls = 0

    def download_instance(self, study_uid: str, series_uid: str, instance_uid: str) -> bytes:
        self._calls += 1
        if self._calls == 1:
            self._worker.cancel()
        return super().download_instance(study_uid, series_uid, instance_uid)


def test_download_saves_instances_and_emits_done(tmp_path: Path) -> None:
    client = FakeDicomWebClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    capture = _SignalCapture()

    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    capture.connect(worker)
    worker.run()

    saved_paths = list(cache.study_path(session_id, STUDY_UID).glob("*.dcm"))
    assert len(saved_paths) == 1
    expected_path = saved_paths[0]
    assert STUDY_UID not in str(expected_path)
    assert INSTANCE_UID not in expected_path.name
    assert expected_path.read_bytes()[128:132] == b"DICM"
    assert capture.progress
    assert capture.progress[-1][0] == capture.progress[-1][1]  # current == total
    assert len(capture.done) == 1
    assert capture.done[0][1] == STUDY_UID
    assert capture.failed == []
    assert capture.cancelled == []


def test_partial_instance_failure_is_reported_without_discarding_successes(tmp_path: Path) -> None:
    client = _PartialDownloadClient(FIXTURES)
    payload = b"downloaded-payload"
    cache = OrthancSessionCache(tmp_path, max_size_bytes=len(payload))
    session_id = cache.create_session()
    capture = _SignalCapture()

    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    capture.connect(worker)
    with patch.object(worker, "_build_studies_metadata", return_value=[]):
        worker.run()

    assert capture.done == [(session_id, STUDY_UID)]
    assert capture.failed == []
    assert len(capture.partial_failed) == 1
    assert capture.partial_failed[0][0] == STUDY_UID
    from echo_personal_tool.infrastructure.i18n import tr

    assert "1/2" in capture.partial_failed[0][1]
    assert tr("orthanc.cache_quota_exceeded") in capture.partial_failed[0][1]
    saved_files = list(cache.session_path(session_id).rglob("*.dcm"))
    assert len(saved_files) == 1
    assert saved_files[0].read_bytes() == payload


def test_series_failed_when_download_fails(tmp_path: Path) -> None:
    client = _FailingDownloadClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    capture = _SignalCapture()

    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    capture.connect(worker)
    worker.run()

    assert capture.progress
    assert len(capture.failed) == 1
    assert capture.failed[0][0] == STUDY_UID
    assert "0/1" in capture.failed[0][1]
    assert list((tmp_path / f"session-{session_id}").rglob("*.dcm")) == []


def test_catastrophic_error_emits_failed(tmp_path: Path) -> None:
    client = _QueryErrorClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    capture = _SignalCapture()

    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    capture.connect(worker)
    worker.run()

    assert capture.failed == [(STUDY_UID, "Study download failed")]
    assert capture.done == []


def test_transport_policy_failure_does_not_emit_formatted_exception(tmp_path: Path, caplog) -> None:
    from echo_personal_tool.application.transport_policy import Decision, Finding, TransportPolicyError, Verdict
    from echo_personal_tool.infrastructure.i18n import tr

    sentinel = "POLICY_SECRET https://patient.example/private?token=secret"
    decision = Decision(
        Verdict.BLOCK,
        "block-plaintext-remote",
        findings=(Finding("plaintext-remote", sentinel),),
    )

    class _PolicyFailureClient(FakeDicomWebClient):
        def query_instances(self, study_uid: str, series_uid: str) -> list[InstanceInfo]:
            raise TransportPolicyError(decision, message=sentinel)

    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    capture = _SignalCapture()
    worker = OrthancDownloadWorker(_PolicyFailureClient(FIXTURES), cache, session_id, STUDY_UID, [SERIES_UID])
    capture.connect(worker)
    worker.run()

    assert capture.failed == [(STUDY_UID, tr("orthanc.transport_policy_blocked"))]
    assert sentinel not in caplog.text
    assert "operation=orthanc.download code=blocked error_type=RuntimeError" in caplog.text
    assert capture.done == []


class TestDownloadClientReuse:
    def test_reuses_thread_local_client_per_thread(self, tmp_path: Path) -> None:
        """_attempt_download should reuse thread-local client instead of
        creating a new one per download — this prevents connection churn
        that causes 'Server disconnected without sending a response' errors."""
        client = FakeDicomWebClient(FIXTURES)
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(
            client,
            cache,
            session_id,
            STUDY_UID,
            [SERIES_UID],
            base_url="http://localhost:8042",
        )

        mock_thread_client = MagicMock()
        mock_thread_client.download_instance.return_value = b"test_data"

        with patch.object(worker, "_make_thread_client", return_value=mock_thread_client) as mock_make:
            result1 = worker._attempt_download(STUDY_UID, SERIES_UID, INSTANCE_UID)
            result2 = worker._attempt_download(STUDY_UID, SERIES_UID, INSTANCE_UID)
            assert result1 == b"test_data"
            assert result2 == b"test_data"
            # Should create only one client per thread (not per download)
            assert mock_make.call_count == 1

    def test_no_settings_uses_shared_client(self, tmp_path: Path) -> None:
        """When no server_settings/base_url, uses self._client directly."""
        client = FakeDicomWebClient(FIXTURES)
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])

        with patch.object(worker, "_make_thread_client") as mock_make:
            result = worker._attempt_download(STUDY_UID, SERIES_UID, INSTANCE_UID)
            assert result is not None
            mock_make.assert_not_called()

    def test_thread_client_not_used_for_downloads(self, tmp_path: Path) -> None:
        """_thread_client (used for query_instances in run()) must NOT be reused
        for downloads to avoid thread-safety issues. Downloads use thread-local clients."""
        client = FakeDicomWebClient(FIXTURES)
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(
            client,
            cache,
            session_id,
            STUDY_UID,
            [SERIES_UID],
            base_url="http://localhost:8042",
        )

        worker._thread_client = MagicMock()
        worker._thread_client.download_instance.return_value = b"should_not_be_used"

        mock_dl_client = MagicMock()
        mock_dl_client.download_instance.return_value = b"thread_local_data"

        with patch.object(worker, "_make_thread_client", return_value=mock_dl_client):
            result = worker._attempt_download(STUDY_UID, SERIES_UID, INSTANCE_UID)
            assert result == b"thread_local_data"
            # _thread_client.download_instance should NOT have been called
            worker._thread_client.download_instance.assert_not_called()


class TestRetryBackoff:
    def test_exponential_backoff_delays(self, tmp_path: Path) -> None:
        """Retry should use exponential backoff: 1s, 2s, 4s (not fixed 1s)."""
        client = FakeDicomWebClient(FIXTURES)
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])

        # Patch _attempt_download to always fail and track sleep calls
        _call_count = 0

        _original_attempt = worker._attempt_download

        def failing_attempt(study_uid, series_uid, instance_uid):
            return DownloadFailure("download failed: boom")

        worker._attempt_download = failing_attempt

        sleeps: list[int] = []
        _original_sleep = worker._interruptible_sleep

        def tracking_sleep(seconds: int) -> None:
            sleeps.append(seconds)
            # Don't actually sleep

        worker._interruptible_sleep = tracking_sleep

        worker._download_one(STUDY_UID, SERIES_UID, INSTANCE_UID)

        # 3 attempts, 2 retries with exponential backoff: 2^0=1, 2^1=2
        assert sleeps == [1, 2], f"Expected [1, 2], got {sleeps}"

    def test_interruptible_sleep_responds_to_cancel(self, tmp_path: Path) -> None:
        """_interruptible_sleep should exit immediately when _cancelled is set."""
        import time

        client = FakeDicomWebClient(FIXTURES)
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])

        worker._cancelled.set()
        start = time.monotonic()
        worker._interruptible_sleep(10)  # Would sleep 10s if not interrupted
        elapsed = time.monotonic() - start
        assert elapsed < 1.0, f"Sleep took {elapsed:.2f}s, should be near-instant"

    def test_timeout_reduced_to_60s(self, tmp_path: Path) -> None:
        """Download timeout should be 60s (not 300s) when no server_settings."""
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(
            FakeDicomWebClient(FIXTURES),
            cache,
            session_id,
            STUDY_UID,
            [SERIES_UID],
            base_url="http://localhost:8042",
        )
        with patch(
            "echo_personal_tool.application.workers.orthanc_download_worker.OrthancDicomWebClient"
        ) as mock_client_cls:
            mock_client_cls.return_value = MagicMock()
            worker._make_thread_client()
            args, kwargs = mock_client_cls.call_args
            assert kwargs["timeout"] == 60.0, f"Expected timeout=60.0, got {kwargs.get('timeout')}"

    def test_server_settings_timeout_uses_60s_floor(self, tmp_path: Path) -> None:
        """When server_settings present, download timeout is max(net*10, 60)."""
        from echo_personal_tool.infrastructure.server_settings import ServerSettings

        settings = ServerSettings(
            description="test",
            url="http://localhost:8042",
            network_timeout=30.0,  # 30 * 10 = 300, floor is 60
        )
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        worker = OrthancDownloadWorker(
            FakeDicomWebClient(FIXTURES),
            cache,
            session_id,
            STUDY_UID,
            [SERIES_UID],
            server_settings=settings,
        )
        client = worker._make_thread_client()
        assert client._timeout == 60.0, f"Expected timeout=60.0, got {client._timeout}"


def test_cancel_clears_session_and_emits_cancelled(tmp_path: Path) -> None:
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    capture = _SignalCapture()

    worker = OrthancDownloadWorker(
        FakeDicomWebClient(FIXTURES),
        cache,
        session_id,
        STUDY_UID,
        [SERIES_UID],
    )
    client = _SlowDownloadClient(worker, FIXTURES)
    worker._client = client
    capture.connect(worker)
    worker.run()

    assert capture.cancelled == [session_id]
    assert capture.done == []
    assert not (tmp_path / f"session-{session_id}").exists()


class _CancellingRetrieveService:
    """Minimal retrieve-service stub that triggers worker.cancel() on the
    first instance download, like a real in-flight WADO request would."""

    default_source = "auto"

    def __init__(self, worker: OrthancDownloadWorker) -> None:
        self._worker = worker
        self.cancel_inflight_calls = 0
        self.cancel_check: object | None = None
        self.calls = 0

    def set_cancel_check(self, fn) -> None:  # noqa: ANN001
        self.cancel_check = fn

    def set_cancel_web_hook(self, hook) -> None:  # noqa: ANN001
        pass

    def cancel_inflight(self) -> None:
        self.cancel_inflight_calls += 1

    def prefetch_series(self, study_uid: str, series_uid: str) -> None:
        pass

    def retrieve_instance(self, study_uid: str, series_uid: str, instance_uid: str) -> bytes:
        self.calls += 1
        if self.calls == 1:
            # Simulate: user pressed Cancel while this request was in flight.
            self._worker.cancel()
        return b"instance-data"


def test_cancel_reaches_retrieve_service_and_still_clears_session_once(tmp_path: Path) -> None:
    """worker.cancel() must call retrieve_service.cancel_inflight() (so blocked
    HTTP sockets are aborted immediately) and clear the session only after all
    download threads have finished (no dir recreation race)."""
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    capture = _SignalCapture()

    worker = OrthancDownloadWorker(
        FakeDicomWebClient(FIXTURES),
        cache,
        session_id,
        STUDY_UID,
        [SERIES_UID],
    )
    retrieve = _CancellingRetrieveService(worker)
    worker._retrieve_service = retrieve
    capture.connect(worker)
    worker.run()

    assert retrieve.cancel_inflight_calls >= 1
    assert capture.cancelled == [session_id]
    assert capture.done == []
    assert not (tmp_path / f"session-{session_id}").exists()


class TestErrorReporting:
    """CHANGELOG item 1: real failure reasons, deduped and bounded."""

    def test_aggregate_dedupes_repeated_reasons(self) -> None:
        text = aggregate_error_messages(["cache write failed: [Errno 2]"] * 4 + ["download failed: timeout"])
        assert "cache write failed: [Errno 2] ×4" in text
        assert "download failed: timeout" in text
        assert len(text) <= 160

    def test_aggregate_limits_unique_reasons(self) -> None:
        text = aggregate_error_messages([f"reason-{index}" for index in range(6)])
        assert text.startswith("reason-0; reason-1; reason-2;")
        assert "+3 more" in text
        assert len(text) <= 160

    def test_aggregate_caps_total_length(self) -> None:
        text = aggregate_error_messages([f"{index}" + "x" * 300 for index in range(3)])
        assert len(text) <= 160
        assert text.endswith("…")

    def test_aggregate_ignores_blank_reasons(self) -> None:
        assert aggregate_error_messages([]) == ""
        assert aggregate_error_messages(["", "   "]) == ""

    def _worker(self, client, tmp_path: Path) -> OrthancDownloadWorker:
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        return OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])

    def test_cache_write_failure_is_not_retried_or_disclosed(self, tmp_path: Path, caplog) -> None:
        worker = self._worker(FakeDicomWebClient(FIXTURES), tmp_path)
        with (
            patch.object(worker, "_interruptible_sleep") as sleep,
            patch.object(worker._cache, "save_instance", side_effect=OSError(2, "No such file or directory")),
        ):
            result = worker._download_one(STUDY_UID, SERIES_UID, INSTANCE_UID)
        assert isinstance(result, DownloadFailure)
        from echo_personal_tool.infrastructure.i18n import tr

        assert result.retryable is False
        assert result.reason == tr("orthanc.instance_download_failed")
        assert "No such file" not in result.reason
        assert "operation=orthanc.download code=io error_type=OSError" in caplog.text
        assert "No such file" not in caplog.text
        sleep.assert_not_called()

    def test_network_failure_uses_safe_reason_and_retries(self, tmp_path: Path, caplog) -> None:
        worker = self._worker(_FailingDownloadClient(FIXTURES), tmp_path)
        with patch.object(worker, "_interruptible_sleep") as sleep:
            result = worker._download_one(STUDY_UID, SERIES_UID, INSTANCE_UID)
        assert isinstance(result, DownloadFailure)
        from echo_personal_tool.infrastructure.i18n import tr

        assert result.retryable is True
        assert result.reason == tr("orthanc.instance_download_failed")
        assert "WADO timeout" not in result.reason
        assert "WADO timeout" not in caplog.text
        assert result.code == "timeout"
        assert sleep.call_count == 2  # still retried for a network error

    def test_empty_payload_reports_reason(self, tmp_path: Path) -> None:
        client = MagicMock()
        client.download_instance.return_value = b""
        worker = self._worker(client, tmp_path)
        with patch.object(worker, "_interruptible_sleep"):
            result = worker._download_one(STUDY_UID, SERIES_UID, INSTANCE_UID)
        assert isinstance(result, DownloadFailure)
        assert result.reason == "empty response from server"
        assert "empty data" not in result.reason

    def test_failed_signal_uses_safe_reason(self, tmp_path: Path) -> None:
        client = _FailingDownloadClient(FIXTURES)
        cache = OrthancSessionCache(tmp_path)
        session_id = cache.create_session()
        capture = _SignalCapture()
        worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
        capture.connect(worker)
        with patch.object(OrthancDownloadWorker, "_interruptible_sleep"):
            worker.run()

        from echo_personal_tool.infrastructure.i18n import tr

        assert len(capture.failed) == 1
        message = capture.failed[0][1]
        assert "empty data" not in message
        assert "WADO timeout" not in message
        assert tr("orthanc.instance_download_failed") in message
        assert len(message) <= 160


class TestMockModeClient:
    """use_mock must also apply to downloads, not just to queries."""

    def test_thread_client_is_fake_in_mock_mode(self, tmp_path: Path) -> None:
        settings = ServerSettings(use_mock=True)
        worker = OrthancDownloadWorker(
            MagicMock(),
            OrthancSessionCache(tmp_path),
            "session",
            STUDY_UID,
            [SERIES_UID],
            server_settings=settings,
        )
        client = worker._make_thread_client()
        assert isinstance(client, FakeDicomWebClient)
        assert client.ping() is True

    def test_thread_client_is_http_without_mock(self, tmp_path: Path) -> None:
        settings = ServerSettings(use_mock=False, url="http://orthanc.local:8042")
        worker = OrthancDownloadWorker(
            MagicMock(),
            OrthancSessionCache(tmp_path),
            "session",
            STUDY_UID,
            [SERIES_UID],
            server_settings=settings,
        )
        client = worker._make_thread_client()
        assert not isinstance(client, FakeDicomWebClient)
        client.close()


class TestResolveConcurrency:
    """`SONOFORGE_ORTHANC_CONCURRENCY` tunes the download worker count."""

    def test_default_without_env(self, monkeypatch) -> None:
        from echo_personal_tool.application.workers.orthanc_download_worker import (
            _DEFAULT_CONCURRENT_DOWNLOADS,
            _resolve_concurrency,
        )

        monkeypatch.delenv("SONOFORGE_ORTHANC_CONCURRENCY", raising=False)
        assert _resolve_concurrency() == _DEFAULT_CONCURRENT_DOWNLOADS

    def test_env_override_is_clamped(self, monkeypatch) -> None:
        from echo_personal_tool.application.workers.orthanc_download_worker import (
            _resolve_concurrency,
        )

        monkeypatch.setenv("SONOFORGE_ORTHANC_CONCURRENCY", "12")
        assert _resolve_concurrency() == 12
        monkeypatch.setenv("SONOFORGE_ORTHANC_CONCURRENCY", "999")
        assert _resolve_concurrency() == 16
        monkeypatch.setenv("SONOFORGE_ORTHANC_CONCURRENCY", "0")
        assert _resolve_concurrency() == 1

    def test_invalid_env_falls_back(self, monkeypatch) -> None:
        from echo_personal_tool.application.workers.orthanc_download_worker import (
            _DEFAULT_CONCURRENT_DOWNLOADS,
            _resolve_concurrency,
        )

        monkeypatch.setenv("SONOFORGE_ORTHANC_CONCURRENCY", "fast")
        assert _resolve_concurrency() == _DEFAULT_CONCURRENT_DOWNLOADS


def test_metadata_datetime_recovery_only_swallows_invalid_date_value_errors(tmp_path: Path) -> None:
    import pytest

    from echo_personal_tool.application.workers import orthanc_download_worker as worker_module

    client = FakeDicomWebClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    study_dir = cache.study_path(session_id, STUDY_UID)
    study_dir.mkdir(parents=True, exist_ok=True)
    (study_dir / "sample.dcm").write_bytes((FIXTURES / "sample.dcm").read_bytes())

    with patch.object(worker_module, "parse_study_datetime", side_effect=ValueError("invalid DICOM date")):
        assert worker._build_studies_metadata()
    with patch.object(worker_module, "parse_study_datetime", side_effect=RuntimeError("unexpected parser bug")):
        with pytest.raises(RuntimeError, match="unexpected parser bug"):
            worker._build_studies_metadata()


def test_metadata_scan_does_not_hide_unexpected_mapper_defects(tmp_path: Path) -> None:
    import pytest

    from echo_personal_tool.application.workers import orthanc_download_worker as worker_module

    client = FakeDicomWebClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    study_dir = cache.study_path(session_id, STUDY_UID)
    study_dir.mkdir(parents=True, exist_ok=True)
    (study_dir / "sample.dcm").write_bytes((FIXTURES / "sample.dcm").read_bytes())

    with patch.object(worker_module, "map_instance_metadata", side_effect=RuntimeError("mapper defect")):
        with pytest.raises(RuntimeError, match="mapper defect"):
            worker._build_studies_metadata()


def test_run_deduplicates_instances_across_series_and_orders_completion(tmp_path: Path) -> None:
    """The first series owns a duplicate SOP; metadata precedes the done signal."""
    second_series = "1.2.3.4"
    client = FakeDicomWebClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID, second_series])
    events: list[tuple] = []
    worker.signals.progress.connect(lambda *args: events.append(("progress", *args)))
    worker.signals.studies_ready.connect(lambda studies: events.append(("studies", studies)))
    worker.signals.done.connect(lambda *args: events.append(("done", *args)))
    duplicate = InstanceInfo(INSTANCE_UID, SERIES_UID, STUDY_UID)
    with (
        patch.object(client, "query_instances", side_effect=[[duplicate, duplicate], [duplicate]]) as query,
        patch.object(worker, "_download_one", return_value=b"payload") as download,
        patch.object(worker, "_build_studies_metadata", return_value=[]) as metadata,
    ):
        worker.run()

    assert query.call_args_list == [((STUDY_UID, SERIES_UID),), ((STUDY_UID, second_series),)]
    download.assert_called_once_with(STUDY_UID, SERIES_UID, INSTANCE_UID)
    metadata.assert_called_once_with()
    assert events == [
        ("progress", 0, 1, SERIES_UID),
        ("progress", 1, 1, SERIES_UID),
        ("progress", 1, 1, second_series),
        ("studies", []),
        ("done", session_id, STUDY_UID),
    ]


def test_run_empty_query_completes_without_download_or_metadata(tmp_path: Path) -> None:
    client = FakeDicomWebClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    events: list[tuple] = []
    worker.signals.studies_ready.connect(lambda studies: events.append(("studies", studies)))
    worker.signals.done.connect(lambda *args: events.append(("done", *args)))
    with (
        patch.object(client, "query_instances", return_value=[]),
        patch.object(worker, "_download_one") as download,
        patch.object(worker, "_build_studies_metadata") as metadata,
    ):
        worker.run()
    download.assert_not_called()
    metadata.assert_not_called()
    assert events == [("studies", []), ("done", session_id, STUDY_UID)]


def test_run_unexpected_future_failure_is_safe_and_logged(tmp_path: Path, caplog) -> None:
    client = FakeDicomWebClient(FIXTURES)
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    worker = OrthancDownloadWorker(client, cache, session_id, STUDY_UID, [SERIES_UID])
    capture = _SignalCapture()
    capture.connect(worker)
    sentinel = "sensitive patient information"
    with patch.object(worker, "_download_one", side_effect=RuntimeError(sentinel)):
        worker.run()

    assert len(capture.failed) == 1
    assert "Instance download failed" in capture.failed[0][1]
    assert sentinel not in capture.failed[0][1]
    assert sentinel not in caplog.text
    assert "operation=orthanc.download code=unexpected error_type=RuntimeError" in caplog.text
    assert capture.done == []


def test_connection_failure_emits_safe_failure_and_cleans_up(tmp_path: Path, caplog) -> None:
    cache = OrthancSessionCache(tmp_path)
    session_id = cache.create_session()
    worker = OrthancDownloadWorker(
        FakeDicomWebClient(FIXTURES), cache, session_id, STUDY_UID, [SERIES_UID], base_url="https://example.invalid"
    )
    capture = _SignalCapture()
    capture.connect(worker)
    sentinel = "private endpoint credentials"
    with patch.object(worker, "_make_thread_client", side_effect=RuntimeError(sentinel)):
        worker.run()
    assert capture.failed == [(STUDY_UID, "Study download failed")]
    assert capture.done == []
    assert sentinel not in caplog.text
    assert caplog.text.count("operation=orthanc.download code=unexpected error_type=RuntimeError") == 1
    assert worker._thread_client is None


def test_stage_error_is_typed_chained_and_logged_once(tmp_path: Path, caplog) -> None:
    import pytest

    from echo_personal_tool.application.workers.orthanc_download_worker import _DownloadStageError

    cache = OrthancSessionCache(tmp_path)
    worker = OrthancDownloadWorker(FakeDicomWebClient(FIXTURES), cache, "session", STUDY_UID, [SERIES_UID])
    error = ValueError("private data")

    def fail() -> None:
        raise error

    with pytest.raises(_DownloadStageError) as captured:
        worker._run_stage("query", lambda: worker._run_stage("download", fail))
    assert captured.value.stage == "download"
    assert captured.value.original is error
    assert captured.value.__cause__ is error
    assert "private data" not in caplog.text
    assert caplog.text.count("operation=orthanc.download code=unexpected error_type=ValueError") == 1
