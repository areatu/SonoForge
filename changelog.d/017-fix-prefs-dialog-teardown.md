- `fix(prefs)`: окно настроек снимает ButtonFeedback-оверлеи (`QGraphicsOpacityEffect` и
  event filter) при любом `done()` — «Готово», «Закрыть», Esc и крестик, а не только при
  принятии; `ReportTemplateEditor` подключает сигналы списка и кнопок к bound-слотам вместо
  лямбд, чтобы разрушение диалога не вызывало код полуудалённого виджета. Teardown-фикстура
  `test_presentation_user_preferences_dialog.py` использует тот же путь (SIGSEGV воркера
  `test-gui` shard 1/6 в PR #755). Baseline spec-ID ссылок обновлён под `study_switching.py`.
