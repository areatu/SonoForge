# Шаг 5: снятие делегатного пола ViewerWidget / MainWindow

> **Снимок на 2026-12-05.** Документ фиксирует состояние на эту дату и не обновляется вслед за кодом: актуальное состояние — в коде, `README.md`, HELP и открытых issues.

## Фактический результат

Размеры измерены по AST и физическим строкам исходников. Исходная точка —
`57eddd86fc31052d5f075929ef3484b9ce99af7c`, а не округлённая оценка из плана.

| Объект | Строки модуля до → после | Строки класса до → после | Методы до → после |
| --- | --- | --- | --- |
| `MainWindow` | 4521 → 3246 | 4244 → 2974 | 417 → 354 |
| `ViewerWidget` | 2594 → 2447 | 2255 → 2125 | 388 → 359 |

`class_size_baseline.json` снижен до фактического результата. Оба класса
пока **выше 1500 строк**: это очередной срез, а не заявление о завершении
декомпозиции. У `MainWindow` больше нет методов от 20 строк, кроме конструктора.
У всех сохранённых методов обоих классов сигнатуры и декораторы совпадают
с исходными; новых методов в оболочках нет.

## Перенос логики

Перенесены все 45 оставшихся методов `MainWindow` длиной 20–37 строк:

- меню приложения / Presenter, fullscreen и native/custom frame;
- M-mode splitter и восстановление frame-local Doppler / vessel state;
- focus surfaces, demographics и окно справочника;
- layout preferences, язык, tool-panel geometry и состояние кнопок;
- persistence prompts / saved-record cache, загрузка папки и last session;
- prepared anatomy, HR / FPS / caliper requests, strain curves;
- chamber contour / biplane LA workflow, protocol port, status tokens;
- `event` / `eventFilter` с явным callback базового Qt-обработчика.

Реализации находятся в тематических `presentation/window/*`. Состояние,
Qt overrides и тестируемые patch-точки по-прежнему принадлежат оболочке.
Это перенос поведения, а не перенос владения всем состоянием окна.

## Удаление приватных прокси

Удалены **63 метода MainWindow и 29 методов ViewerWidget**. Их полный перечень
зафиксирован в `tests/architecture/removed_shell_proxies.json`. Межмодульные
вызовы заменены вызовами leaf-функций или реальных владельцев
(`TabCoordinator`, comparison coordinator, viewer controllers). Callback-места
подключены явно, с сохранением нужных аргументов и значений по умолчанию.
Динамических fallback-прокси, mixin-оболочек и нового `__getattr__` нет.

Для каждого кандидата проверены:

1. Упоминания в Python-тестах, включая строки для patch/getattr.
2. Весь `src/`, включая callbacks, протоколы и строковый динамический доступ.
3. Для виджета — `facade`, `promoted` и `other_objects` в ViewerContract allowlist.

Отсутствие упоминания в тестах само по себе не означает, что метод мёртв.
Поэтому не удалены методы с собственной логикой, Qt overrides, профилируемые
швы и необходимые композиционные / patch-границы. В частности:

- `_build_app_menu` остаётся узкой композиционной точкой для user-session
  coordinator: обратный импорт реализации меню дал бы цикл;
- `_sync_ctmr_surface` остаётся опциональным hook, обнаруживаемым через getattr;
- `_apply_user_preferences_inner`, `_apply_current_theme`, `_save_diagnostics`,
  `_create_prepared_anatomy`, `_settle_unsaved_measurements` и сохранение last
  session продолжают разрешать нужные зависимости в namespace `main_window`.

`QMessageBox`, `save_user_preferences` и `apply_clinical_theme` не закэшированы
в leaf-модулях вместо shell patch-точек: где необходимо, передаются при вызове.
Сохранена также runtime patch-точка `qobject_is_alive` для защиты Qt teardown.
Фоновые сигналы контроллера подключаются к bound-методам `TabCoordinator`,
а не к lambda с сильной ссылкой на окно; нормализация payload и игнорирование
текста ошибки перенесены в существующие обработчики координатора. Отдельный
тест проверяет и сигнальные payload, и освобождение receiver через weakref.

Общий label-picker context / mapping выделен в `viewer/label_context.py`, чтобы
прямые вызовы из point menu не создавали цикл с `label_offer`. Прежние
публичные импорты helper-функций из `label_offer` сохранены.
`viewer_contract_allowlist.json` и сам адаптер не изменены.

## Проверки

Добавлены поведенческие тесты leaf-модулей и runtime patch-точек, проверки
Qt base-event fallback / удалённого QObject, а также AST-guard против возврата
удалённых приватных прокси и нарушения allowlist.

Проверены Ruff lint / format, размер классов и функций, broad except,
test-signal, test-private-access, ID references, layer directions,
untested modules, type ignores, UI colors, UI strings и документационные ссылки.
Тест графа импортов подтверждает отсутствие циклов. Новые листья, чистые
по графу зависимостей, включены в strict mypy; остальные также проверяются
общим presentation-ratchet без новых допусков. Ошибки оболочек уменьшаются. Strict mypy: 735 проверенных файлов
без ошибок; presentation baseline: 682 → 664 ошибки. Для comparison press
импорт состояния направлен к его настоящему владельцу `compare_tools`, а не
через re-export из graphics items: это убирает лишнюю зависимость от графических классов. Прежнее strict-покрытие
сборки contour/caliper сохранено; оба модуля проверяются напрямую без ошибок.


Финальные запуски:

- **865 passed** — целевой offscreen Qt-прогон: MainWindow, `window/*`,
  tab coordinator, ViewerContract / characterization, сборка viewer и labels.
- **63 passed** — отдельный быстрый прогон tab coordinator / новых leaf seams /
  proxy-removal guard, включая новый тест weak receiver (выборки пересекаются).
- Добавлены **32 новых теста**; существующие тесты поведения не переписывались.
- Полная более широкая выборка из 141 файла в sandbox не завершилась из-за
  исчерпания памяти workers; она не заявляется как пройденная. Итоговая целевая
  выборка выше завершилась успешно в двух workers.


Offscreen Qt-тесты не заменяют native GUI acceptance на Windows: для ручной
проверки остаются смена рамки / fullscreen, M-mode splitter, повторное открытие
окон справочника / strain и применение темы / языка.


## Исправления после первого CI-прогона

Первый CI выявил пропущенный snapshot-заголовок этой заметки и устаревшие
снимки ID references / type ignores. Снимки синхронизированы: суммарное число
ID references осталось 620, число type ignores уменьшилось с 54 до 53.

В минимальном locked toolchain строгий mypy также находил 21 ошибку в старых
модулях оконной панели: новый путь импортов шёл через `controller_providers`
и `image_export` к приватному загрузчику иконок `system_bar`. Меню теперь
использует лёгкий `icon_loader.load_action_icon`, сохраняя прежние метрики
16 + 4 px. Константы system bar остаются доступны по прежним именам.
Добавлены проверки сохранения отступа и отсутствия импортов известного
presentation-долга из strict-модулей.

После исправления `controller_providers` и `image_export` включены в strict
список; прежние strict-модули не исключались. Локально на Python 3.11 с
минимальными locked-зависимостями проверены mypy target versions 3.11 / 3.12 /
3.13: **737 файлов без ошибок** для каждой цели. Это не запуск интерпретаторов
3.12 / 3.13: их реальная матрица остаётся за CI. Presentation ratchet проходит
с прежними **664 ошибками в 69 файлах**, strict-покрытие выросло до **236/344**.
Ruff lint / format проходят; целевой offscreen-прогон меню экспорта,
провайдеров, иконок и затронутых ratchet / документационных проверок:
**129 passed**.
