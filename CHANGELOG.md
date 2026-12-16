# CHANGELOG — SonoForge

Все значимые изменения проекта. Формат записи: `[feat/fix/refactor/perf/docs/chore]: описание` (коммит-конвенция).

## Как устроен файл

* **`Unreleased`** — всё, что уже в `main`, но ещё не выпущено. Это **индекс**: одна строка на запись
  (новейшие сверху) со ссылкой на полный текст во фрагменте `changelog.d/NNN-<тип>-<область>-<ссылка>.md`.
  Так файл читается за минуту, а подробности и результаты прогонов остаются под рукой (issue 329).
* **`changelog.d/`** — по одному фрагменту на запись; формат и номера — в `changelog.d/README.md`.
* **`changelog/YYYY-MM.md`** — история по месяцам. При выпуске релиза фрагменты переезжают
  (в порядке номеров) в файл своего месяца, `changelog.d/` очищается, а в `Unreleased` остаётся только
  строка «выпущено в vX.Y.Z». Так `CHANGELOG.md` остаётся читаемым, а история — полной (S3-03, issue 312).
* Один PR = один фрагмент + одна строка индекса, с номерами issue/спеки и результатами прогонов.

## История по месяцам

| Месяц | Записей | Первая (свежая) запись |
|---|---|---|
| [2026-11](changelog/2026-11.md) | 274 | v0.4.2 — 2026-11-24 |
| [2026-10](changelog/2026-10.md) | 2 | v0.3.3 — 2026-10-15 |
| [2026-09](changelog/2026-09.md) | 19 | v0.3.1 — 2026-09-27 |
| [2026-08](changelog/2026-08.md) | 19 | 2026-08-23 |
| [2026-07](changelog/2026-07.md) | 24 | 2026-07-31 |
| [2026-06](changelog/2026-06.md) | 17 | 2026-06-30 |

---

## Unreleased

- `fix(arch)`: портовые ошибки `DimseAssociationError`/`DownloadCancelled` перенесены в `domain/exceptions.py` — presentation-шов поиска по заметкам больше не импортирует infrastructure (чинит рatchet `test_presentation_has_only_reviewed_infrastructure_imports`, красивший run 49645326711). ([полностью](changelog.d/047-fix-arch-domain-port-exceptions.md))
- `fix(ci)`: capacity healer с часовым sweep и `RETRY_CAP=8` переживает длительные провалы macOS arm64 capacity: недавние красные прогоны CI/Build с «not acquired by Runner» добираются и повторяются, пока не исчерпан лимит попыток. ([полностью](changelog.d/046-fix-ci-capacity-healer-sweep.md))
- `feat(orthanc)`: поиск по локальным комментариям (заметкам) в диалоге загрузки с сервера: строка поиска сравнивает полные и неполные слова и с ФИО, и с заметками, совпавшие исследования дозапрашиваются по Study UID. ([полностью](changelog.d/045-feat-orthanc-notes-search.md))
- `fix(ci)`: PR #790 — согласованы допплеровский порядок и миграция layout; внесены per-file BLE001 waivers, allowlist диагностики обновлён для local scanner. ([полностью](changelog.d/044-fix-ci-pr790-ratchets.md))
- `refactor(dicom)`: LocalMediaDirectoryScanner ловит типизированные ошибки DICOM/file I/O при чтении заголовка и fallback чтении пикселей; неожиданные reader-дефекты пробрасываются. ([полностью](changelog.d/043-refactor-scanner-dicom-read-errors.md))
- `refactor(dicom)`: в Orthanc metadata scan перечислены ожидаемые ошибки файла/структуры; ошибки mapper не маскируются. ([полностью](changelog.d/042-refactor-orthanc-metadata-read-catch.md))
- `refactor(dicom)`: raw PixelData span parser ловит только `UnicodeDecodeError` для не-ASCII VR. ([полностью](changelog.d/041-refactor-dicom-vr-decode-catches.md))
- `refactor(dicom)`: malformed StudyDate в local scanner обрабатывается как `ValueError` и диагностируется, неожиданный сбой парсера пробрасывается. ([полностью](changelog.d/040-refactor-local-scanner-date-exception.md))
- `fix(orthanc)`: кнопка «Сохранить» комментарий активна до явного нажатия; убран debounce, который сохранял и отключал её раньше времени. ([полностью](changelog.d/039-fix-orthanc-comment-save-button.md))
- `fix(dicom)`: Orthanc metadata builder восстанавливается на невалидной дате исследования, но не скрывает другие дефекты парсера. ([полностью](changelog.d/038-fix-dicom-narrow-study-date-exception.md))
- `ci(quality)`: снимок broad-except инвентаризации и правило Ruff `BLE001` с адресными waiver для текущих случаев. ([полностью](changelog.d/037-quality-broad-except-inventory-ruff.md))
- `feat(doppler)`: инструменты МК/АК и ТК/ЛК сгруппированы по показателю; RU-вкладка «Расчёты» переименована в «Калькуляторы». ([полностью](changelog.d/036-feat-doppler-tool-order-and-calculator-tab.md))
- `refactor(arch)`: первые два среза рекомендации №1 аудита — загрузка Orthanc и валидация импорта разделены на этапы; CC 37 → 3 и 38 → 3. ([полностью](changelog.d/035-refactor-arch-audit-complexity.md))

- `docs(audit)`: опубликован комплексный аудит 2026-12-14 с уточнениями и статусом рекомендаций. ([полностью](changelog.d/034-docs-audit-2026-12-14.md))

- `refactor(arch)`: аудит 2026-12-14, рекомендация №2 — пакет `ui/` упразднён и слит в `presentation/` (17 модулей strain/STE + `ste/`, четыре реэкспорт-шима удалены), направление `presentation>ui` теперь запрещено с нулевым базлайном и закреплено архитектурными тестами. ([полностью](changelog.d/033-refactor-arch-ui-package-merge.md))
- `refactor(arch)`: аудит 2026-12-06 — хвост CC ≥ 40 исчерпан: `loads`/`_decode` 43/40 → 5/10, `summary` 43 → 2, `try_parse_from_dataset` 43 → 9, `detect_samsung_doppler_scales` 43 → 1, `parse_annotation` 41 → 1, `show_result` 53 → 2, `update_from_snapshot` 39 → 6, `refresh_start_page_recents` 38 → 3; блоков ≥ 40 в `src` 10 → 0. ([полностью](changelog.d/032-refactor-audit-cc-exhausted.md))
- `refactor(arch)`: аудит 2026-12-06 — первые два участка хвоста CC ≥ 40: `resolve_study_views` 42 → 4, `format_study_details` 45 → 8, блоков ≥ 40 в `src` 10 → 8, поведение подтверждено дифференциальной сверкой и мутациями. ([полностью](changelog.d/031-refactor-audit-cc-tail.md))
- `docs(audit)`: аудит 2026-12-06 — независимая сверка Definition of Done после #780: подтверждённые пункты, фактические отклонения (10 блоков CC ≥ 40, 121 блок D/F, три класса >120 методов, mixin-декомпозиция вместо суб-координаторов) и объём оставшегося хвоста по функциям. ([полностью](changelog.d/030-docs-audit-dod-status.md))
- `ci(audit)`: P2/P3 — noqa ratchet, PHI-log регрессии, advisory Radon и чистка прокси. ([полностью](changelog.d/029-ci-audit-p2-p3.md))
- `ci(ci)`: диагностика шардов больше не публикуется отменённым прогоном и не подменяет свежую при перезапуске: `logic_evidence` требует ровно три шарда в каждой ячейке, а `lint` больше не спотыкается о форматирование `imt_editor.apply_guides`. ([полностью](changelog.d/028-ci-ci-777.md))
- `fix(ui)`: смена масштаба интерфейса больше не «залипает» на один запуск после возврата на `Авто`: переменная приложения помечается маркером и снимается при `Авто`/100 %, ручной `QT_SCALE_FACTOR` пользователя не трогается. ([полностью](changelog.d/027-fix-ui-ui-scale-restart.md))
- `feat(pacs/export)`: локальные комментарии к исследованию в PACS, выбор измерений и оверлея для сохранённого кадра, явный повторный запуск авто-КИМ с поворотом рамки вокруг верхнего угла; повторная попытка хранилища заново разрешает ключ и не сохраняет незашифрованные данные. ([полностью](changelog.d/026-feat-pacs-study-comments-frame-export.md))
- `feat(ui)`: в профиль «ОБП» добавлены измерения селезёнки (длина, ширина) со справочными нормами в обоих языках, а исследование больше не читается как почечное: `study_profile.abdomen` — «УЗИ ОБП». ([полностью](changelog.d/025-feat-ui-abdomen-spleen.md))
- `fix(ui)`: цепочка калиперов не начинает следующий отрезок в конце предыдущего там, где отрезки независимы: «объём по трём измерениям» продолжается с исследования после смены кадра или клипа и печатается одной строкой объёма. ([полностью](changelog.d/024-fix-ui-caliper-sequence.md))
- `feat(export)`: выбор «Впечатать измерения и результаты в изображение» (по умолчанию выключен) в диалоге экспорта кадров: калиперы, контуры и строки оверлея рисуются в кадрах DICOM/MP4-экспорта, маска обезличивания накладывается после слоя. ([полностью](changelog.d/023-feat-export-burn-in.md))
- `refactor(arch)`: аудит P1 / C3–C5 — MainWindow и ViewerWidget сведены к фасадам над фичевыми mixin-ми методами (740/421 строк), пять целевых функций снижены до CC ≤ 15; Qt-стабы активируются воспроизводимо, presentation mypy ratchet 664 → 598. ([полностью](changelog.d/022-refactor-arch-p1-widgets-complexity.md))
- `refactor(arch)`: аудит P0 / C2 — `measurement_codec.validate_data` (CC 111) стал тонким диспетчером над упорядоченной таблицей из 15 семейств правил; F 111 → A 2, коды ошибок и их приоритет подтверждены записью до/после и дифференциальным фаззингом. ([полностью](changelog.d/021-refactor-arch-measurement-codec.md))
- `refactor(arch)`: аудит P0 / C1 — `report_builder`: таблица правил групп `report_label_groups.GROUP_RULES` вместо `group_for_label` (CC 47) и реестр из 16 секций вместо 7 функций D-уровня; блоков ≥ D 7 → 0, поведение подтверждено записью до/после. ([полностью](changelog.d/020-refactor-arch-report-builder.md))
- `refactor(arch)`: шаг 5, первый срез — 45 методов MainWindow вынесены в leaf-модули, удалены 92 приватных прокси MainWindow / ViewerWidget; patch-точки и ViewerContract сохранены, size/mypy baseline снижены. ([полностью](changelog.d/019-refactor-shell-delegate-floor.md))
- `refactor(arch)`: #97919 — AppController < 1500/2000 строк и выпущен из size-базы (швы 146–150): 24 метода → `controller/*` листья, worker-классы разрешаются в момент вызова, monkeypatch-швы сохранены. ([полностью](changelog.d/018-refactor-arch-97919.md))
- `fix(prefs)`: окно настроек снимает ButtonFeedback-оверлеи при любом закрытии, редактор бланка — bound-слоты вместо лямбд; teardown GUI-теста без SIGSEGV воркера. ([полностью](changelog.d/017-fix-prefs-dialog-teardown.md))

- `refactor(arch)`: #752 — non-worker seams 136–140 из `AppController`: study switching, persistence, LV/LA outcomes и temporal fusion; worker patch-точки сохранены. ([полностью](changelog.d/016-refactor-arch-752.md))

- `feat(ui)`: компактная стартовая страница с выбором источника и историей папок; рабочие панели скрыты до открытия исследования. ([полностью](changelog.d/015-feat-compact-start-page.md))
- `feat(ml)`: #418 — вариант B «модель едет к данным»: headless-прогон авто-ФВ и авто-вида по папке DICOM, отчёты только из агрегатов, `ef_validation` считает отказы и пишет копию без путей. ([полностью](changelog.d/015-feat-ml-model-to-data-418.md))
- `feat(ui)`: добавлены индикаторы ожидания при декодировании, загрузке исследований и подготовке тяжёлых диалогов; предложен компактный splash screen 480 × 280 DIP. ([полностью](changelog.d/014-feat-waiting-feedback-splash-proposal.md))
- `feat(security)`: профиль экспорта DICOM «для передачи в датасет» по PS3.15 (Basic Profile + Retain Patient Characteristics, новые UID на экспорт, `PatientIdentityRemoved = YES`). ([полностью](changelog.d/014-feat-security-ps315-dataset-profile.md))
- `fix(ui)`: исправлены двойной клик и сглаживание контуров в «Демонстрационной анатомии», сквозной регистронезависимый поиск инструментов, радиальное меню с настройкой «Ещё…» (`2D`, `M`, `Doppler`, `УЗИ`) и автопереход «ЛЖ-диастола» → «КСР ЛЖ» в М-режиме. ([полностью](changelog.d/013-fix-ui-workflow-radial-mmode.md))
- `fix(ui)`: исправлены 10 замечаний по калиперу, калибровке Samsung RS85 и `.mp4`, блоку «Рост · Вес · ППТ», счётчику недавних исследований, PACS, диалогу папок, Win10-рамке и учебному режиму анатомии. ([полностью](changelog.d/012-fix-ui-clinical-qa.md))
- `feat(ml)`: `SAX` слит с `PSAX`, `TEE` выведен из Auto-view (словари, диалоги, адаптер опубликованной модели, пресеты обучения). ([полностью](changelog.d/011-feat-ml-retire-sax-tee.md))
- `feat(ml)`: контракт и целостность ONNX (граф + `.onnx.data`), ошибка границы в мм рядом с Dice, контрольная ФВ по контурам эксперта, явные ограничения в отчётах. ([полностью](changelog.d/010-feat-ml-quality-contracts.md))
- `feat(ml)`: одна точка подтверждения контура — три раздельных стока: Training archive, Auto-view, Gold. ([полностью](changelog.d/009-feat-ml-confirmed-fanout.md))
- `feat(security)`: Full/Presenter parity-гейт замеров, live-пересчёт валидации auto-EF на карточке, at-rest шифрование Z2-M включено по умолчанию. ([полностью](changelog.d/008-feat-security-parity-live-recompute-default-on.md))

- `feat(security)`: at-rest шифрование Z2-M (AES-256-GCM, keychain/обёртка) и research-каркас валидации auto-EF #418: метрики, EchoNet-адаптер, манифест, строка валидации в UI, research-баннер в PDF. ([полностью](changelog.d/007-feat-security-z2m-418.md))
- `feat(imt)`: проверка КИМ на кадре, поворот области, понятная калибровка и явное принятие в отчёт. ([полностью](changelog.d/007-feat-imt-overlay-rotation.md))

- `fix(pacs)`: убрана неоднозначная метка «завершено» при выборе исследования. ([полностью](changelog.d/006-fix-pacs-completion.md))

- `fix(ui)`: отбор ML-контуров на изображении, выбор пола для норм и сохранность роста/веса. ([полностью](changelog.d/005-fix-ui-training-header.md))

- `fix(ui)`: сохранение флажка ML и авто-КИМ по области на кадре. ([полностью](changelog.d/004-fix-ui-ml-imt.md))

- `feat(ml)`: #699 — локальный сбор, просмотр и перенос Windows ↔ Debian, этап 1. ([полностью](changelog.d/003-feat-ml-699.md))
- `feat(arch)`: #552 — publication ownership для temporal fusion и LA-assist: одноразовые тикеты публикации, late-callbacks отменённого прогона не публикуют, supersede и ревокация освобождают промежуточные маски; починен мёртвый dict-контракт LA-assist (ndarray), neighbor/assist workers — `.copy()` и retain/release. ([полностью](changelog.d/002-feat-arch-552.md))
- `fix(arch)`: #553 — закрывающий срез приёмки очередей decode/prefetch: интерактивная латентность scrub-цели «submit → published» в живом отчёте `ECHO_PLAYBACK_DIAG=1` (avg/p95/max, заменённые цели не считаются), метрика отделена от prefetch batch round trip; чек-лист критериев сведён в `docs/reviews/2026-11-25-553-queue-closeout-ru.md`. ([полностью](changelog.d/001-fix-arch-553.md))

Выпущено в 0.4.2 (2026-11-24); состав релиза — [примечания 0.4.2](docs/release/0.4.2-release-notes.md).
