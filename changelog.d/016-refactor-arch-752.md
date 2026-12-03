- `refactor(arch)`: #752 — Шаг 2, оставшиеся non-worker seams 136–140 из `AppController`:
  `controller/study_switching.py`, `persistence_lifecycle.py`, `lv_segment_outcomes.py`,
  `la_segment_outcomes.py`, `temporal_fusion_outcomes.py`. Вынесены 24 метода; фасад сохраняет
  сигнатуры, staticmethod и вызовы через `self`, состояние остаётся у контроллера.
  Переключение studies, generation guards, persistence barriers и single-use publication
  tickets не меняются. Создание/подключение воркеров и их patch-точки остаются в `app_controller`;
  только non-worker monkeypatch-цели quality gate и `begin_fusion_run` перенесены в новые модули.
  Класс: **3341 → 2707** строк, модуль: **3575 → 2954**, size baseline понижен без роста потолков.
  Проверки: 455 целевых тестов (44 новых прямых теста пяти швов, регрессии контроллера,
  auto-segmentation, persistence/tab memory, MainWindow tabs, study projection,
  segmentation/fusion publication, docs/architecture и ratchets); Ruff и strict mypy
  по всем 112 модулям `application`. Ratchets size/function-length/broad-except/private-access/
  test-signal/type-ignore/layer-directions/untranslated-UI/untested-modules проходят.
  AST-сверка с базой: сигнатуры/декораторы всех 163 методов и тела всех 14 методов, создающих
  воркеры, неизменны. Offscreen-проверки не заменяют native GUI acceptance.
