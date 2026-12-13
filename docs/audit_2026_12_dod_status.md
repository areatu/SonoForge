# Аудит 2026-12-06 — сверка Definition of Done

Состояние на ветке `arena/405cb4d1-sonoforge`, базовый коммит `6047f61`
(merge PR #780). Метрики получены статическим анализом Radon 6.0.1 по
`src/echo_personal_tool`; локальный запуск Qt-тестов в этой среде невозможен
(нет `libGL.so.1` / `libxkbcommon.so.0`), авторитет по ним — CI.

## 1. Статус PR #780 и CI

| Что проверялось | Факт |
| --- | --- |
| PR #780 | **MERGED** 2026-12-12T21:30Z, merge-коммит `6047f61` |
| Основной `CI` на `6047f61` | success (все обязательные задачи, включая `lint`, `typecheck`, `test_security`, финальный gate) |
| Прочие workflow на `6047f61` | CodeQL, Build, Mirror, Website, Benchmark, Release Drafter, Dependency Graph — success |
| `Nightly Suites` на `6047f61` | failure: `integration-orthanc` (live Orthanc Docker) и `mutation` (mutmut) |
| То же на `6324436` (коммит **до** #780) | **те же два падения** — это не регрессия #780, а устойчивое состояние nightly-контура |
| Логи упавших nightly-задач | недоступны из sandbox (blob-хранилище GitHub Actions не входит в allowlist хостов) |

Вывод: обязательный gate зелёный; nightly-падения предшествуют #780 и
требуют отдельного разбора (orthanc-интеграция и mutation score), но не
блокируют аудит.

## 2. Уточнение по P1

Пользователь сообщил, что P1 выполнен в #774. Проверено: **PR #774 —
`feat(references): add bilingual echo how_to texts and fix handbook metadata`**,
к P1 отношения не имеет. Утверждение «P1 закрыт в #774» не подтверждается
номером PR; фактическое состояние P1 проверено напрямую по коду (ниже).

## 3. Таблица DoD

| # | Критерий (из аудита) | Текущая метрика | Статус | Остаток |
| --- | --- | --- | --- | --- |
| 1 | Нет функций с CC ≥ 40 | **7** блоков (10 на базовом коммите; три закрыты в этой ветке) | ❌ не выполнен | 7 функций, см. §8 |
| 2 | `report_builder` и `measurement_codec.validate_data` без блоков F | `report_builder` max CC **12** (C); `validate_data` CC **2**; `_decode` CC 40 (E), `loads` CC 43 (F), `_encode` CC 37 (E) | ✅ для названных объектов | `measurement_codec` всё ещё содержит F в `loads`/`_decode` (не в `validate_data`) |
| 3 | Строгая форма: нет блоков D/F во всём `src` | CC ≥ 20: **142** (A 8185, B 1455, C 524, D 90, E 29, F 6) | ❌ не выполнен | 119 блоков D/F; объём и порядок — §9 |
| 4 | `main_window.py` < 800 строк | **740** строк | ✅ выполнен | — |
| 5a | Ни одного класса > 120 методов | **3** класса: `AppController` 166, `OrthancStudyDialog` 153, `DopplerOverlayTools` 121 (по объявленным в классе) | ❌ не выполнен | 3 класса |
| 5b | MainWindow < 80 методов | собственных методов **44**; с учётом 13 mixin-баз — **351** | ⚠️ выполнено формально | уменьшение файла не равно декомпозиции: методы живут в `Window*Mixin`, а не в суб-координаторах |
| 5c | ViewerWidget | собственных методов **8**; с учётом 8 mixin-баз — **354**; файл 422 строки | ⚠️ аналогично | то же |
| 6 | P0/P1 целевые задачи | см. §2 | частично | §2 |
| 7 | `noqa`-baseline не растёт | **29** директив, `check_noqa.py` проходит | ✅ выполнен | — |
| 8 | TODO/FIXME/XXX/HACK сокращены ≥ 50% | в `src` **4** совпадения, все — рабочий `StepState.TODO`; долговых маркеров **0** | ✅ выполнен по существу | исходные «198» на текущем baseline не воспроизводятся |
| 9 | PHI-in-logs и fuzzing в основном gate | `tests/security/test_no_phi_in_logs.py` в `required-tests/security.txt`; `test_api_fuzzing`, `test_dicom_fuzzing` уже в инвентаре; `test_security` — зависимость финального gate | ✅ выполнен | — |
| 10 | Модули > 2000 строк | **0** (`check_class_size.py` проходит) | ✅ выполнен | — |
| 11 | `mypy` (конфигурация проекта) | 747 файлов, без ошибок (в CI на `6047f61` — typecheck success) | ✅ выполнен | `mypy --strict` сверх конфигурации: 139 ошибок в 39 файлах — не часть DoD |
| 12 | Полный `pytest` зелёный | основной CI зелёный; nightly — нет (§1) | ⚠️ частично | nightly `mutmut`/`orthanc` |

## 4. Целевые задачи P0/P1

### P0-1 — `report_builder`

| Цель | Факт |
| --- | --- |
| `display_area` (770 строк) | **удалён**; max CC в модуле — `_strain_report_notes` 12 (C) |
| `row_for` (420), `_fmt` (346) | **удалены** |
| Нет блоков F | подтверждено (max CC 12) |
| Реестр форматтеров по `MeasurementId` | буквального `MeasurementFormatter`-реестра нет: декомпозиция выполнена выделением 14 модулей `report_*` (`report_groups`, `report_sections`, `report_imt`, `report_stress_echo`, `report_value_layout`, `report_norm_lookup`, …) и мелких функций-форматтеров. Цель «нет F, целевые методы вне D/F» достигнута; **цель «реестр по MeasurementId» достигнута архитектурно иначе** |

Замечание: в аудите предполагалось `-1800` строк; фактически модуль 1857
строк при 82 блоках (max 12) — сложность убрана, объём вынесен в соседние
модули, а не сокращён. Это допустимо, но в отчётности не стоит подавать как
«файл стал меньше в 10 раз».

### P0-2 — `measurement_codec.validate_data`

Реализовано именно как задумано: `_DATA_VALIDATORS` — таблица из 21
пер-полевого валидатора (`_validate_imt`, `_validate_bsa_basis`,
`_validate_contour`, `_validate_doppler_repeats`, `_validate_instance_entries`,
`_validate_provenance…`), оркестратор `validate_data` — CC **2**. Граничные и
приоритетные тесты есть: `tests/unit/test_measurement_codec_validation.py`
(33 теста, hypothesis; **проверены локально — зелёные**).

Отклонение: сложность осталась в кодеке, но сместилась в
`loads` (43, F), `_decode` (40, E), `_encode` (37, E) — это сериализация, не
валидация; в DoD-пункте 2 формально «`measurement_codec` без F» не выполнено.

### P1-1 — презентационный слой

`main_window.py` 740 строк (44 собственных метода + 13 mixin),
`viewer_widget.py` 422 строки (8 + 8 mixin), три внутренних прокси
`ViewerToolsMixin` удалены в #780. Qt-overrides, совместимые API и
ViewerContract-методы сохранены — это правильно.

Оговорка по существу: **файл уменьшен за счёт mixin-композиции**, а не
суб-координаторов. Суммарное число методов `MainWindow` (351) и
`ViewerWidget` (354) практически не изменилось; цель «< 80 методов» достигнута
только для класса-фасада. Как архитектурная декомпозиция это не засчитывается.

### P1-2 — пять целевых функций (каждая ≤ 15)

| Функция | Было | Стало |
| --- | --- | --- |
| `vendor_calibration_bridge.try_parse_samsung_tick_calibration` | 64 | **5 (A)** |
| `presenter_view._sync_live_overlays` | 51 | **4 (A)** |
| `window/keyboard.handle_key_press` | 50 | **4 (A)** |
| `cine_phase_timeline.build_phase_timeline` | 46 | **4 (A)** |
| `lv_temporal_fusion.temporal_fuse` | 46 | **10 (B)** |

Все пять — ✅. Примечание: `phase_field.temporal_fuse` из аудита не
существует; фактическая функция — `domain/services/lv_temporal_fusion.py::temporal_fuse`.

## 5. Хвост CC ≥ 40 на базовом коммите `6047f61` (10 функций, исходный список)

| CC | Файл | Функция | Строк | Локальная тестируемость |
| --- | --- | --- | --- | --- |
| 53 | `ui/strain_window.py` | `show_result` | 230 | Qt |
| 45 | `domain/services/patient_display.py` | `format_study_details` | 105 | **pure-core, 15 тестов** |
| 44 | `domain/services/rv_segmentation_service.py` | `explain_rv_auto_reject_reason` | 78 | **pure-core, 5 тестов** |
| 43 | `infrastructure/dicom_doppler_calibration.py` | `try_parse_from_dataset` | 196 | частично |
| 43 | `imaging/samsung_tick_detector.py` | `detect_samsung_doppler_scales` | 168 | частично |
| 43 | `infrastructure/playback_diagnostics.py` | `summary` | 154 | частично |
| 43 | `infrastructure/measurement_codec.py` | `loads` | 68 | **pure-core, 33 теста** |
| 42 | `domain/services/study_view_resolver.py` | `resolve_study_views` | 90 | **pure-core, 21 тест** |
| 41 | `application/prepared_anatomy.py` | `parse_annotation` | 56 | Qt-фикстуры (частично) |
| 40 | `infrastructure/measurement_codec.py` | `_decode` | 69 | **pure-core, 33 теста** |

## 6. Что предлагается дальше

Первый участок выбирается по критерию «поведение зафиксировано тестами,
проверка доступна локально, клиническая логика не меняется». Выполнены
пункты 1–3 (см. §8); оставшиеся кандидаты:

1. `study_view_resolver.resolve_study_views` (CC 42) — чистый domain, 21 тест;
2. `patient_display.format_study_details` (CC 45) — чистый domain, 15 тестов;
3. `rv_segmentation_service.explain_rv_auto_reject_reason` (CC 44) — чистый
   domain, коды отказа клинически значимы, 5 тестов;
4. `measurement_codec.loads`/`_decode` (CC 43/40) — инфраструктура с
   граничными тестами.

Qt-зависимые (`strain_window.show_result`, `playback_diagnostics.summary`,
`prepared_anatomy`) в этой среде проверяются только в CI.

Строгая цель «нет D/F во всём `src`» — 119 блоков, из них 90 D, 29 E и 6 F. Это
существенно шире 10 блоков ≥ 40 и требует отдельного согласования объёма.

## 7. Дефекты отчётности предыдущей сессии

1. «10 блоков ≥ 40» и «149 блоков ≥ 20» — актуально (сегодня 10 и 147).
2. Названный в отчёте список ≥ 40 (`strain_window`, `patient_display`,
   `rv_segmentation_service`, `samsung_tick_detector`) неполон: после него
   стоят ещё 6 функций ≥ 40 (`dicom_doppler_calibration`, `playback_diagnostics`,
   `measurement_codec.loads`, `study_view_resolver`, `prepared_anatomy`,
   `measurement_codec._decode`).
3. `phase_field.temporal_fuse` в отчёте — несуществующая функция.
4. Цель «ни одного класса > 120 методов»: три класса превышают порог, в
   отчётах она не поднималась.

## 8. Выполнено в этой ветке

| Коммит | Функция | CC до → после | Доказательство |
| --- | --- | --- | --- |
| `b539bbf` | `study_view_resolver.resolve_study_views` | 42 (F) → **4 (A)** | 21 тест зоны; дифференциальная сверка на 4000 случайных исследованиях — 0 расхождений; 8 мутаций убиты |
| `d7a9833` | `patient_display.format_study_details` | 45 (F) → **8 (B)** | 51 тест (было 15); сверка на 8000 случайных исследованиях — 0 расхождений; 10 мутаций убиты |
| `9be838c` | `rv_segmentation_service.explain_rv_auto_reject_reason` | 44 (F) → **11 (C)** | 40 тестов (было 5); сверка на 3000 случайных контурах — 0 расхождений; 16 мутаций проверены, выжившие закрыты тестами (одна признана эквивалентной) |
| `32364bd` | `measurement_codec.loads` / `_decode` | 43 (F) / 40 (F) → **5 (A)** / **10 (B)** | 125 тестов; сверка на 3000 документов — 0 расхождений; каждая ветвь `_decode` покрыта |
| `cae3e2f` | `playback_diagnostics.summary` | 43 (F) → **2 (A)** | 13 секций вместо одного тела; 400 документов — 0 расхождений; 24 теста |
| `3e9a779` | `dicom_doppler_calibration.try_parse_from_dataset` | 43 (F) → **9 (B)** | 300 калибровок — 0 расхождений; 20 тестов; приоритет vendor → strict → bounded → Samsung |
| `562fc65` | `samsung_tick_detector.detect_samsung_doppler_scales` | 43 (F) → **1 (A)** | 200×2 профилей — 0 расхождений; 46 тестов; 9 мутаций убиты |
| `060ef12` | `prepared_anatomy.parse_annotation` | 41 (E) → **1 (A)** | 101 манифест — 0 расхождений; 40 тестов; 2 эквивалентных мутанта задокументированы |
| `f5de619` | `strain_window.show_result` | 53 (F) → **2 (A)** | 8 стадий; AST-харнесс без Qt; 11 тестов; 9 мутаций убиты |
| `9dee8f7` | `properties_panel.update_from_snapshot` | 39 (E) → **6 (B)** | 6 стадий `_render_*_rows`; дифф-харнесс 11 кейсов — 0 расхождений; 11 тестов; 8/8 мутаций убиты |
| `78353a8` | `start_page_recents.refresh_start_page_recents` | 38 (E) → **3 (A)** | 6 стадий; дифф-харнесс 22 кейса — 0 расхождений; 21 тест; 9/9 мутаций убиты |

`patient_display` больше не содержит блоков D/E/F
(`_study_volume_line` 23 → 8 через `_volume_modalities`,
`_volume_series_count`, `_volume_instances_count`).

Побочный результат: в `format_study_details` найдены и **сохранены** две
неочевидные ветки поведения, которые «естественная» переделка ломала:
список серий сам по себе даёт бейдж экземпляров, если ни `stats`, ни
исследование не несут счётчик, а объявленный счётчик экземпляров всегда
перекрывает сумму по сериям. Обе зафиксированы тестами.

## 9. Оставшиеся блоки CC ≥ 40

**Их больше нет.** Полный прогон `radon cc -j src` на вершине ветки: 10 646 блоков,
**CC ≥ 40 = 0**, CC ≥ 20 = 136 (A 8516 / B 1478 / C 533 / D 91 / E 28 / F 0).
Исходный список из десяти функций закрыт целиком, включая `show_result`, который
сначала считался доступным только в CI: его тело извлечено AST-ом и проверено
без Qt.

Следующий по величине блок — `start_page_recents.refresh_start_page_recents` 38
(закрыт в `78353a8`); после него вершина списка сместилась к `tool_settings._validate_import_document` 38,
`event_dispatch.dispatch_graphics_event` 37, `measurement_remap.prepare_import` 37
и `measurement_codec._encode` 37.

Как это проверялось. Семь участков — чистый domain без Qt, они покрыты
pure-core и дифференциальными сверками на случайных данных. Три оставшихся
(`show_result`, `update_from_snapshot`, `refresh_start_page_recents`) требуют
окружения, которого в песочнице нет (Qt падает на `libdbus`), поэтому их тела
извлечены AST-ом и прогнаны против записывающих double-объектов: стадии
компилируются отдельным модулем и биндятся к двойнику. Ни один из них не
проверялся «на глаз» — у каждого есть бинарная сверка старой и новой версии
на одном наборе входов.

Полный CI на ветке зелёный до зоны 10 включительно: 51 задача `pass`
(`release` — `skipping` по дизайну), включая `lint`, `mypy` на 3.11/3.12/3.13,
`test-logic` на ubuntu/windows/macOS и всех трёх версиях Python, `test-gui`
(6 шардов), `test-gui-smoke` (Windows и macOS), `test-security`,
`test-acceptance`, `test-exploratory`, `test-regression-migration`, счётчики
pytest, `package-smoke`, `security-audit`, `ui-colors`, CodeQL, сборки на трёх
платформах и advisory-отчёт сложности.

Все восемь ratchet-гейтов репозитория проходят локально (`function-length`,
`class-size`, `broad-excepts`, `noqa`, `type-ignores`, `test-private-access`,
`test-signal`, `layer-directions`, `id-references`), pure-core — 1146 passed,
6 skipped, 0 failed.
