- `feat(ui)`: #103 — в профиль «ОБП» добавлены измерения селезёнки (длина, ширина) со справочными нормами и ссылками на источники в обоих языках, а само исследование больше не читается как почечное: `study_profile.abdomen` — «УЗИ ОБП».

## Summary

Профиль органов брюшной полости вёл себя как исследование почек: селезёнки в
нём не было вовсе, а подпись исследования называла почки. Врач, измерявший
селезёнку, не находил инструмента, а отчёт назывался «УЗИ ОБП и почек» даже
когда почки не смотрели.

## Changes

- `domain/measurement_catalog.py` — `spleen.length` (`SPL-L`) и
  `spleen.width` (`SPL-W`) в секции «ОБП», перед брюшной аортой; каталог
  172 → 174.
- `presentation/measures_menu.py`, `domain/study_profiles.py` — кнопки меню
  измерений и `_ABDOMEN_TOOLS` профиля (оба измерения входят в профиль «ОБП»).
- `infrastructure/locales/ru.json`, `en.json` — названия измерений и
  `study_profile.abdomen`: «УЗИ ОБП» / «Abdominal ultrasound» (было «УЗИ ОБП и
  почек»). Ключи в обоих языках, паритет проверяет `test_i18n`.
- Справочные нормы уже были в `references_structured.yaml` (+`_ru`): длина
  80–130 мм (М) / 80–120 мм (Ж), ширина 40–70 мм (М) / 40–65 мм (Ж), источник
  2021 AIUM Abdomen Practice Parameter. Работа — в связке: новые метки
  `SPL-L`/`SPL-W` теперь находят эти нормы (`report_norm_lookup.py`), а
  «селезёнка»/«spleen»/«СПЛ» входят в группу органов отчёта
  (`report_label_groups.py`).
- `domain/tool_panel_view.py` — радиальное меню «УЗИ» показывает длину
  селезёнки вместо длины правой почки (`DEFAULT_RADIAL`).

## Validation

- `tests/unit/test_measurement_catalog.py`, `test_measures_menu.py`,
  `test_study_profiles.py`, `test_organ_reference_labels.py`,
  `test_system_bar.py`, `test_i18n.py` — обновлены и зелёные; каждая кнопка
  профиля доходит до отчёта.
- Прогон профильных наборов: 211 + 118 тестов зелёные (каталог, меню,
  профили, нормы, локали; последовательность калиперов и объём органов).
- Гейты: `check_class_size`, `check_test_signal`, `check_test_private_access`,
  `check_layer_directions`, `check_broad_excepts` — зелёные.
