- `feat(security)`: в диалоге экспорта DICOM появился профиль «Для передачи в датасет (DICOM PS3.15)». Он нужен для клипов, которые уходят из клиники в обучающий датасет; по умолчанию выключен.
  1. Профиль применяет Basic Application Level Confidentiality Profile (PS3.15 Annex E) с опцией Retain Patient Characteristics. Пол, возраст, рост и вес остаются; возраст старше 89 лет записывается как `090Y`.
  2. Удаляются: дата рождения, учреждение и отделение, станция, серийный номер аппарата, врачи и оператор, описания исследования и серии, свободный текст. Также удаляются приватные блоки, оверлеи `60xx` и `IconImageSequence`.
  3. Даты и время type 2 (`StudyDate`, `ContentDate`, …), `AccessionNumber` и `StudyID` записываются пустыми. Даты не сдвигаются, а удаляются: `LongitudinalTemporalInformationModified = REMOVED`.
  4. Страховочный проход очищает любой оставшийся элемент с VR `PN`/`DA`/`DT`/`TM` на любой глубине вложенности.
  5. UID генерируются заново как `2.25.<uuid>` с солью экспорта. Внутри одного экспорта связи серия → исследование и ссылки сохраняются; два экспорта одного исследования по UID не связать. `PatientID` хэшируется с той же солью.
  6. В файле ставятся `PatientIdentityRemoved = YES`, `DeidentificationMethod` и `DeidentificationMethodCodeSequence` (113100, 113108; 113101 — только если маска пикселей действительно применена).
  7. Без изменений остаются `Manufacturer`/`ManufacturerModelName`, `SequenceOfUltrasoundRegions`, `PixelSpacing` и `FrameTime`.
  8. Галочка фиксирует вариант B и обе необязательные очистки. Если её снять, вернётся прежний выбор.
  9. Побайтовая проверка экспорта дополнительно ищет исходные дату рождения, учреждение, ФИО персонала, станцию, серийный номер и старые UID.
  10. Модуль: `infrastructure/dicom_dataset_profile.py`. Тесты: `tests/unit/test_dicom_dataset_profile.py` и новые случаи в `test_dicom_deidentifier.py`, `test_dicom_export_dialog.py`, `test_dicom_deidentify_worker.py`.
