# Инвентаризация широких `except` — 2026-12-15

> **Снимок на 2026-12-15.** Документ фиксирует состояние на эту дату и не обновляется вслед за кодом: актуальное состояние — в коде, `README.md`, HELP и открытых issues.

Актуальный снимок `src/echo_personal_tool` после PR #782; генерация через AST, включает `except:`, `Exception`, `BaseException` и кортежи с ними. Строки исключений сами по себе не раскрывают смысл: каждую границу следует оценивать по контракту (fallback, безопасное сообщение/лог, typed error/rethrow, отмена).

## Сводка

| Слой | Обработчики |
|---|---:|
| `(root)` | 5 |
| `application` | 57 |
| `constructor` | 6 |
| `domain` | 14 |
| `infrastructure` | 72 |
| `presentation` | 125 |
| **Итого** | **279** |

Silent broad catches: **0** по определению `scripts/check_broad_excepts.py`; broad count: 279 (аудит исторически сообщал 277). Имеющийся CI gate — AST-трещотка `python scripts/check_broad_excepts.py --github-summary`: лимиты по слоям, новые слои начинаются с нуля; `--list` выводит silent-обработчики. Шаг проверки уже находится в lint job. Точечное правило Ruff `BLE001` включено глобально; 269 существующих `except Exception` в `src` и ещё 5 в тестах снабжены явными `# noqa: BLE001` как временными review-waivers, новые broad catches становятся ошибкой Ruff. Голые `except`, `BaseException` и кортежи с ними не покрываются BLE001, поэтому их рост удерживает AST-трещотка #474. Семейства `B` и `TRY` не включались: это отдельные проверки вне предмета этого среза.

## Полный перечень по файлам

| Файл относительно `src/echo_personal_tool` | Количество |
|---|---:|
| `application/composition.py` | 1 |
| `application/controller/instance_loading.py` | 2 |
| `application/controller/record_provenance.py` | 2 |
| `application/dicom_io.py` | 1 |
| `application/dicom_query_service.py` | 7 |
| `application/measurement_persistence.py` | 1 |
| `application/package_smoke.py` | 1 |
| `application/saved_records.py` | 1 |
| `application/services/dicom_retrieve_service.py` | 2 |
| `application/thumbnail_queue_coordinator.py` | 1 |
| `application/workers/cine_phase_worker.py` | 3 |
| `application/workers/dcm_export_worker.py` | 1 |
| `application/workers/dicom_decode_worker.py` | 1 |
| `application/workers/dicom_deidentify_worker.py` | 1 |
| `application/workers/dicom_upload_worker.py` | 1 |
| `application/workers/echo_template_worker.py` | 1 |
| `application/workers/frame_loader_worker.py` | 1 |
| `application/workers/heart_rate_worker.py` | 3 |
| `application/workers/mp4_export_worker.py` | 1 |
| `application/workers/onnx_worker.py` | 3 |
| `application/workers/optical_flow_refine_worker.py` | 1 |
| `application/workers/orthanc_download_worker.py` | 11 |
| `application/workers/orthanc_enrichment_worker.py` | 1 |
| `application/workers/report_export_worker.py` | 2 |
| `application/workers/scan_worker.py` | 1 |
| `application/workers/speckle_worker.py` | 4 |
| `application/workers/thumbnail_loader_worker.py` | 1 |
| `application/workers/video_decode_worker.py` | 1 |
| `constructor/constructor_dialog.py` | 2 |
| `constructor/constructor_widget.py` | 3 |
| `constructor/editors/image_editor.py` | 1 |
| `domain/calculators/reference_hints.py` | 1 |
| `domain/services/doppler_baseline_evidence.py` | 1 |
| `domain/services/ecg_ed_es_mapper.py` | 2 |
| `domain/services/ecg_rpeak_detector.py` | 1 |
| `domain/services/measurement_results_formatter.py` | 1 |
| `domain/services/provenance_notes.py` | 1 |
| `domain/services/reference_card.py` | 1 |
| `domain/services/reference_data_store.py` | 2 |
| `domain/services/reference_topics.py` | 1 |
| `domain/services/report_builder.py` | 1 |
| `domain/services/segmentation_service.py` | 2 |
| `infrastructure/dicom_deidentifier.py` | 3 |
| `infrastructure/dicom_doppler_calibration.py` | 7 |
| `infrastructure/dicom_frame_panels.py` | 1 |
| `infrastructure/dicom_session.py` | 8 |
| `infrastructure/dicom_waveform_parser.py` | 1 |
| `infrastructure/dimse_client.py` | 8 |
| `infrastructure/i18n.py` | 1 |
| `infrastructure/local_scanner.py` | 5 |
| `infrastructure/measurement_codec.py` | 1 |
| `infrastructure/measurement_report_pdf.py` | 2 |
| `infrastructure/orthanc_client.py` | 3 |
| `infrastructure/phi_mask_profiles.py` | 4 |
| `infrastructure/playback_diagnostics.py` | 5 |
| `infrastructure/profiler.py` | 2 |
| `infrastructure/runtime_setup.py` | 2 |
| `infrastructure/samsung_calibration_builder.py` | 1 |
| `infrastructure/server_settings.py` | 5 |
| `infrastructure/support_report.py` | 1 |
| `infrastructure/system_profiler.py` | 4 |
| `infrastructure/ui_scale.py` | 2 |
| `infrastructure/vendor_calibration_bridge.py` | 4 |
| `infrastructure/video_reader.py` | 2 |
| `main.py` | 5 |
| `presentation/ase_reference_dialog.py` | 7 |
| `presentation/cine_panel.py` | 1 |
| `presentation/comparison_coordinator.py` | 1 |
| `presentation/coordinators/report_coordinator.py` | 2 |
| `presentation/ctmr_stack_viewer.py` | 1 |
| `presentation/dicom_tag_inspector_widget.py` | 1 |
| `presentation/doppler_tools/auto_apply.py` | 2 |
| `presentation/doppler_tools/autovti_click.py` | 4 |
| `presentation/doppler_tools/graphics_redraw.py` | 2 |
| `presentation/download_coordinator.py` | 2 |
| `presentation/ecg_strip_loader.py` | 1 |
| `presentation/magnifier_cursor.py` | 1 |
| `presentation/main_window.py` | 2 |
| `presentation/multiview_controller.py` | 4 |
| `presentation/multiview_transport.py` | 1 |
| `presentation/orthanc_preview_loader.py` | 1 |
| `presentation/orthanc_study_dialog.py` | 12 |
| `presentation/presenter_diagnostics.py` | 2 |
| `presentation/presenter_view.py` | 25 |
| `presentation/pyqtgraph_export.py` | 1 |
| `presentation/report_mode/phrases.py` | 1 |
| `presentation/report_mode/preview.py` | 2 |
| `presentation/server_settings_dialog.py` | 2 |
| `presentation/strain_helpers.py` | 1 |
| `presentation/strain_window.py` | 3 |
| `presentation/study_header_controls.py` | 1 |
| `presentation/styled_dialogs.py` | 8 |
| `presentation/tab_coordinator.py` | 4 |
| `presentation/theme/button_feedback.py` | 1 |
| `presentation/theme/system_theme.py` | 2 |
| `presentation/ui_animations.py` | 2 |
| `presentation/user_preferences_dialog.py` | 2 |
| `presentation/viewer/context.py` | 2 |
| `presentation/viewer/doppler_controller.py` | 4 |
| `presentation/viewer/doppler_interval_guide.py` | 1 |
| `presentation/viewer/label_context.py` | 1 |
| `presentation/viewer/overlay_controller.py` | 1 |
| `presentation/viewer/state_sync.py` | 1 |
| `presentation/viewer/user_preferences.py` | 2 |
| `presentation/viewer_clip_context.py` | 1 |
| `presentation/web_reference/web_reference_bridge.py` | 3 |
| `presentation/window/diagnostics.py` | 1 |
| `presentation/window/focus_surfaces.py` | 1 |
| `presentation/window/mixins/session.py` | 1 |
| `presentation/window/mmode_surface.py` | 2 |
| `presentation/window/reference_window.py` | 1 |
| `presentation/window_chrome/win32_chrome.py` | 1 |

## Очерёдность ручной оценки

1. `application/workers/orthanc_download_worker.py` (11): внешняя сеть/параллельные загрузки; сохранять типизированный результат, structured diagnostics и отдельную отмену.
2. DICOM и persistence: `infrastructure/dicom_session.py` (8), `infrastructure/dimse_client.py` (8), `infrastructure/dicom_doppler_calibration.py` (7), `application/dicom_query_service.py` (7), `infrastructure/local_scanner.py` (5), `application/measurement_persistence.py` (1), плюс de-identification/codecs; приоритет — не допустить тихой потери/изменения медицинских данных.
3. UI/worker границы: broad catch допустим только с устойчивым fallback или передачей ошибки через стабильный UI-safe код; не показывать raw exception/PHI.

Это baseline для следующих небольших срезов, а не предписание механически заменить все 279 обработчиков.
