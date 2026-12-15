# Комплексный анализ кодовой базы SonoForge (echo_personal_tool)

> **Снимок на 2026-12-14.** Документ фиксирует состояние на эту дату и не обновляется вслед за кодом: актуальное состояние — в коде, `README.md`, HELP и открытых issues.

**Дата:** 2026-12-14. Замеры относятся к состоянию `main` до PR #782. Ниже сохранён текст аудита; последующие уточнения и статус приведены отдельно в конце.

**Методология:** анализ структуры и архитектуры, запуск `ruff`, `bandit`, `radon`, выборочный `mypy --strict`, статистика по тестам, поиск антипаттернов и проблем безопасности. Всё проверено на фактическом состоянии `/workspace` (882 Python-файла, ~226 тыс. строк кода в `src/`, ~227 тыс. строк в 988 тестовых файлах).

## 💪 Сильные стороны

### 1. Архитектура и слои

- **Чистая слоистая архитектура без циклов зависимостей.** Проверено: `domain` не импортирует PySide6/pyqtgraph вообще (0 файлов), ни `domain`, ни `application`, ни `infrastructure` не ссылаются на `presentation`. Домен (калькуляторы ASE, strain, фазы) полностью отделён от UI — эталонно для медицинского ПО.
- Есть пакет `tests/architecture` — архитектурные ограничения, похоже, защищены тестами (плюс `test_type_ignore_ratchet.py` — «трещотка», не дающая ослабить mypy).

### 2. Качество кода и инструменты

- `ruff check src` **— «All checks passed»** при осмысленном наборе правил (`E,F,I,UP,S110,T201`).
- **mypy** `strict = true` распространён на domain, imaging, application, infrastructure, ui, constructor и ~300 файлов presentation; исторические послабления последовательно сняты (задокументировано в pyproject). Выборочная проверка `domain/calculations --strict`: 1 замечание на 24 файла.
- **Средняя цикломатическая сложность A (3.7)** по radon для всей кодовой базы — отличный результат для GUI-приложения такого размера.
- Дисциплина исключений: 0 «голых» `except:`, 128 мест `raise ... from`, всего 3 `contextlib.suppress`.

### 3. Тестирование

- Тестов по объёму **столько же, сколько кода** (~227k строк, 988 файлов) с богатой таксономией: unit / integration / gui / gui_smoke / acceptance / security / regression / migration / system / compat / bench.
- `xfail_strict = true`, таймауты pytest, строгий фильтр `DeprecationWarning` для домена, **мутационное тестирование (mutmut)** чистых калькуляторов, снапшоты (syrupy), property-based тесты (hypothesis), бенчмарки с базлайнами (`bench/`, `gold/`).

### 4. Безопасность и надёжность поставок

- **Bandit: 0 High / 0 Medium**, только 66 Low (в основном `assert` — приемлемо). Нет pickle/eval/exec, нет хардкода секретов (пароли — через keyring/Fernet).
- Слабый SHA-1 использован корректно, с `usedforsecurity=False`; TLS везде с `minimum_version=TLSv1.2`; отключение проверки сертификатов — сознательный fallback для self-signed PACS с явным логированием и политикой `transport_policy.py`.
- Богатый CI: 21 workflow (CodeQL, dependency-review, pip-audit, SBOM/cyclonedx, воспроизводимые сборки из uv.lock, security-audit, nightly-suites).
- Отличительная черта — **культура документации**: SECURITY.md (37KB), ROADMAP, CHANGELOG, ~даты и ссылки на issue прямо в комментариях (например, обоснование pinning Pillow 13 и отказа от PySide 6.12 из-за SIGABRT). Просроченных TODO/FIXME почти нет (4 вхождения).

### 5. Данные и совместимость

- Версионируемые JSON-схемы хранилища измерений v1–v7 + отдельный класс миграционных тестов — зрелый подход к данным пациентов.
- i18n (en/ru locales), vendor-профили оборудования.

## ⚠️ Слабые стороны и риски

### 1. Крупные файлы / «god objects»

| Файл | Проблема |
|---|---|
| `domain/measurement_catalog.py` | 122 KB — каталог в одном модуле |
| `presentation/user_preferences_dialog.py` | 94 KB, `_build_pages()` — **328 строк** |
| `application/workers/speckle_worker.py` | 91 KB; `_run_trajectories` — CC=24 (D) |
| `application/app_controller.py` | 71 KB, **166 функций** в модуле |
| `presentation/coordinators/report_coordinator.py`, `report_builder.py`, `orthanc_study_dialog.py` | 78–85 KB каждый |

Функций ≥150 строк — 23; блоков сложности C+ — сотни. Худшие точки (класс E, CC 31–38): `OrthancDownloadWorker.run` (CC=37, 201 строка), `_validate_import_document` (CC=38), `StructuredReferenceWidget._render_parameter_table` (CC=36), `Win32Chrome.handle_native_event` (CC=36), `SpeckleTrackingWorker._run_trajectories` (CC=24). Это основные кандидаты на декомпозицию (по образцу уже идущего рефакторинга `presentation/window/*`).

### 2. Дублирование слоёв UI

Пакеты `ui/` и `presentation/` сосуществуют: `presentation → ui` импортирует в 9 файлах, а в `ui/` дублируются модули (`strain_window.py` 67KB, `cine_phase_geometry.py`, `segment_labels.py`, `theme`-подобные `ui_metrics.py`) — видны пары «ui/X + presentation/X». Нужен план окончательного переезда в `presentation/`, иначе граница размоется.

### 3. Обработка ошибок

- **277 мест** `except Exception` (12% всех except-блоков). Многие легитимны (границы worker/UI), но концентрация в `app_controller`, `measurement_persistence`, DICOM-кодеках требует инвентаризации: broad-catch в персистентности медицинских данных может маскировать потерю измерений.

### 4. Тестовая пирамида смещена

- Маркеров: **gui = 420**, acceptance = 6, integration = 2, system = 3, compat = 2. Логика DICOM-сетевых путей (dimse/mllp/FHIR/Orthanc) покрыта в основном моками; реальных интеграционных прогонов почти нет (и те gated env-переменными). Для приложения, работающего с PACS, это риск регрессий на живых серверах.

### 5. Мелкие, но показательные шероховатости

- **Историческое расхождение имён**: проект называется `sonoforge`, пакет — `echo_personal_tool` (переименование не завершено; в корне лежит `SONOFORGE_UI_AUDIT.md`).
- mypy-конфиг перечисляет ~300 файлов presentation **вручную** вместо `presentation/**` с исключениями — хрупкий whitelist.
- `ruff target-version = "py310"` при requires-python ≥3.11 — осознанный долг, но задокументирован как отложенный рефакторинг (`datetime.UTC`, `enum.StrEnum`).
- 52 `type: ignore`, 28 `noqa`, 44 `print(` в src (частично оправданы CLI-скриптами).
- Документация/докстринги: покрытие докстрингами ~46% функций; много comment-heavy кода на русском — барьер для внешних контрибьюторов.
- В `tests/` лежат скрипты вне структуры (debug_doppler_tags.py и др.) — мусор в корне тестов.

## 📋 Рекомендации (по приоритету)

1. **Декомпозиция E-класса сложности**: `OrthancDownloadWorker.run`, `_validate_import_document`, `Win32Chrome.handle_native_event`, `SpeckleTrackingWorker._run_trajectories` — разбить на этапы/state machine (шаблон уже есть в coordinators).
2. **Завершить слияние** `ui/` **→** `presentation/`: удалить 9 обратных импортов, перенести strain-виджеты, добавить архитектурный тест, запрещающий `presentation → ui`.
3. **Инвентаризация 277** `except Exception`: ввести правило «log + rethrow или typed error» для слоёв persistence/DICOM; расширить ruff-набор (`B`, `TRY`, `PLR0912/0915` точечно).
4. **Усилить интеграционный слой**: регулярный (nightly) прогон против реального Orthanc/pynetdicom-сервера, чтобы разгрузить перекос gui≫integration.
5. Заменить whitelist файлов mypy на glob + «трещотку» численности; завершить переименование пакета в `sonoforge` одним атомарным релизом с алиасом.

**Общий вердикт:** кодовая база необычно зрелая для проекта такого рода — строгая типизация, чистые границы слоёв, сильная CI/безопасность и документация решений. Главные долги сосредоточены в «толстых» GUI/worker-модулях и переходном состоянии двух UI-пакетов; ни один из них не является критическим дефектом, но все они ограничивают скорость будущих изменений.

## Уточнения после аудита

- При последующей проверке распределения `except Exception` в `app_controller` найдено 0, в `measurement_persistence` — 1, в `application/workers/orthanc_download_worker.py` — 11. Утверждение выше о концентрации в первых двух модулях неверно; приоритет инвентаризации — воркеры и DICOM-границы.
- CC=24 соответствует классу D, а не E; `_run_trajectories` остаётся кандидатом на декомпозицию. Приведённые величины — исторические оценки, а не замеры после PR #782.
- Nightly-прогон против Orthanc уже существует; рекомендация №4 остаётся открытой для расширения покрытия и PR smoke.

Сводка кандидатов по приведённым выше оценкам аудита:

| Кандидат | CC | Класс |
|---|---:|---|
| `OrthancDownloadWorker.run` | 37 | E |
| `_validate_import_document` | 38 | E |
| `Win32Chrome.handle_native_event` | 36 | E |
| `StructuredReferenceWidget._render_parameter_table` | 36 | E |
| `SpeckleTrackingWorker._run_trajectories` | 24 | D |

## Статус выполнения

- [ ] №1 — декомпозиция сложных функций.
- [x] №2 — слияние `ui/` → `presentation/`, PR #782, 2026-12-14.
- [ ] №3 — инвентаризация широких обработчиков и правила ошибок.
- [ ] №4 — усиление интеграционного слоя.
- [ ] №5 — mypy и переименование пакета.
