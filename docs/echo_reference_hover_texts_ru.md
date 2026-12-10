# ЭхоКГ — hover-тексты `how_to` (RU + EN) для справочника: ревью-документ

> **Статус: УТВЕРЖДЕНО И ПРИМЕНЕНО (`references_structured_ru.yaml`, `references_structured.yaml`, `measurement_results_formatter.py`).**
> Документ по issue **#277 (UQ-12 / REF-1)**: вставлены `how_to` (RU+EN) для всех 124 ЭхоКГ-параметров,
> исправления метаданных §3 (A1–A25, включая добавление `other/general/heart_rate` в RU-YAML)
> и §3.2 п. 3 (`measurement_results_formatter.py`: `rv.fac` → `param_id="fac_rv"` + unit-тест).
> Ветка: `arena/43595594-sonoforge` · Дата: 2026-12-09.

## 0. Что это и как читать

- **Область:** все ЭхоКГ-параметры справочника — **123 в RU-YAML** (`references_structured_ru.yaml`)
  и **124 в EN-YAML** (`references_structured.yaml`, + EN-only `heart_rate`).
  11 топиков: `left_ventricle`, `left_atrium`, `right_ventricle`, `right_atrium`,
  `mitral_valve`, `aortic_valve`, `tricuspid_valve`, `pulmonary_valve`, `aorta`,
  `prosthetic_valves`, `other`. Не-ЭхоКГ топики (сонные артерии, щитовидка, почки и др.) — вне области.
- **Схема:** `ParameterRef.how_to = { ru: [str], en: [str] }` (`references_schema.json`).
  Каждый элемент списка — один bullet в hover-карточке `ReferenceCard`
  (`domain/services/reference_card.py`, `presentation/reference_card.py`, задержка 400 мс).
  Сейчас `how_to` пуст у всех 205/207 параметров (проверено скриптом по обоим YAML).
- **Длина:** 1–2 bullet на язык (1–2 предложения суммарно). Второй bullet — только где
  техника требует (формула, ASE vs BSE, ограничение метода). Пороги/градации в `how_to`
  не дублируются — они уже есть в `norm_*`/`gradations`; здесь только **как измерять**.
- **Языки:** RU и EN — смысловые эквиваленты (не дословный перевод), одинаковое число bullet.
  Тексты ниже — готовое содержимое `how_to.ru` / `how_to.en` (копирование без правок).
  Пример вставки:
  ```yaml
  how_to:
    ru:
    - "PLAX, zoom: ..."
    en:
    - "PLAX zoom: ..."
  ```
- **ASE vs BSE:** у каждого параметра строка `ASE vs BSE` — **совпадает** или **расхождение**
  с явной формулировкой различия. Где расхождение — оно же продублировано вторым bullet
  в `how_to` (иначе hover-карточка не покажет разницу). Сводка расхождений — §1.
- **Источники:** §2 — проверенные официальные гайды ASE (`asecho.org`) и BSE (`bsecho.org`, PMC)
  с DOI и прямыми ссылками. В §4 у каждого параметра — текущий `source` из YAML дословно.
- **Аномалии:** §3 — таблица точных исправлений подписей/источников/единиц
  (ID и привязки кода не ломаются). Применять только после утверждения.

## 1. Сводка расхождений ASE vs BSE (что влияет на `how_to`)

| # | Параметр(ы) | ASE | BSE | Как отражено в `how_to` |
|---|---|---|---|---|
| D1 | Корень/восходящая аорта: `asc_aorta`, `sinotubular`, `ascending_aorta` | PLAX zoom, конец диастоли, **L–L** (leading-to-leading), индекс к **BSA** | PLAX zoom, конец диастоли, **I–I** (inner-to-inner), индекс к **росту** (height) | 2 bullet: техника + L–L/BSA vs I–I/height |
| D2 | Линейные ЛЖ: `lvedd`, `lvesd`, `lvpwd`, `ivsd` (+ `*_hyp`) | 2D-guided M-mode **или** прямой 2D на уровне кончиков МК | **Прямой 2D PLAX** предпочтителен; M-mode/Teichholz не рекомендуются; только компактный миокард | 2 bullet |
| D3 | Объём ЛП: `lav`, `lavi`, `la_vol_index` | Биплайн Simpson (MOD) **или** area-length (если Simpson невозможен) | **Только** биплайн Simpson MOD (area-length завышает на 10–15%); A4C/A2C без форшортинга, длины в пределах 5 мм, конец систолы | 2 bullet |
| D4 | Диаметр ВТЛЖ (для `svi`, `as_ava`, `as_ava_indexed`, `as_dsi`, `av_prosth_dvi`) | На уровне кольца **или** 3–10 мм субвальвулярно, совпадая с PW-окном | На уровне **вставки створок / hinge points**, zoomed PLAX, середина систолы, I–I | 2 bullet в каждом зависящем параметре |
| D5 | Размер ПП: `ra_area`, `ra_volume`, `ra_vol_index` | Абсолютная площадь + **single-plane MOD** `RAVi` (<30; area-length <32) | **Индексированная площадь** `RAAi` (≤11 см²/м²), не `RAVi` | 2 bullet |
| D6 | Передне-задний размер ЛП: `la_antpost` | Допустим как вспомогательный (PLAX, I–I) | **Не рекомендуется рутинно** (плохая воспроизводимость) | 2 bullet |
| D7 | IVRT: `ivrt` | Описан в алгоритме диастолики 2025 | **Не рутинно** | 2 bullet |
| D8 | Ar–A: `pv_ar_duration` | A — митральный PW (на кончиках створок) | A — **аннулярный** PW | 2 bullet (указаны оба окна) |
| D9 | E/Vp: `evp_ratio` | Описан (цветной M-mode, сдвиг ≥50 см/с) | **Не рутинно** / ограниченно | 2 bullet |
| D10 | ПЖОТ/ЛСт: `pa_rvot`, `pa_diameter` | PLAX + PSAX, конец диастоли | **PSAX, I–I, конец диастоли** (RVOT1/RVOT2 + MPA) | 1–2 bullet с указанием PSAX I–I |
| D11 | ЛГ-вероятность: `tr_vmax_ph`, `paat`, `pa_ao_ratio`, `rv_lv_ratio`, `pr_early_velocity` | ASE 2025: TRV + ≥2 признаков; AccT | BSE PH 2018: аналогично; ESC/ERS 2022: TRV + признаки + PAAT | Техника одна; различия алгоритмов — в строке `ASE vs BSE`, в `how_to` — только техника |
| D12 | Стрейн ЛП/ЛЖ/ПЖ: `gls`, `lars`, `la_strain_*`, `rv_gls`, `rvfwls` | ASE Strain 2025: энд-систолический (у AVC), ноль R–R/QRS, знак минус | BSE Diastolic 2024: zoomed ЛП-стрейн; вендорные пороги | Техника одна; ноль и zoom — в `how_to` |

Где в строке `ASE vs BSE` написано **совпадает** — техника ASE и BSE одинакова,
в `how_to` различие не упоминается (только техника). Пороги при этом могут отличаться
в `gradations` — это вне `how_to`.

## 2. Проверенные источники (официальные ASE / BSE + прочие)

### 2.1 ASE (`asecho.org/guidelines/`)

- **Chamber Quantification 2015** — Lang et al., *JASE* 2015;28(1):1–39.
  DOI: `10.1016/j.echo.2014.10.003` ·
  PDF: https://www.asecho.org/wp-content/uploads/2025/04/2015_ChamberQuantificationREV.pdf
  (ЛЖ линейные 2D-guided M-mode/2D на кончиках МК; масса — куб; биплайн Simpson ЛЖ/ЛП;
  аорта SoV/STJ/тубулярная в PLAX zoom конец диастоли L–L; кольцо — середина систолы I–I.)
- **Thoracic Aorta 2015** — Goldstein et al., *JASE* 2015;28(2):119–182.
  DOI: `10.1016/j.echo.2014.11.005` ·
  PDF: https://www.asecho.org/wp-content/uploads/2015/01/2015_Thoracic-Aorta.pdf
  (TTE L–L конец диастоли для корня/восходящей; супрастернальная дуга; нисходящая/брюшная.)
- **Native Valvular Regurgitation 2017** — Zoghbi et al., *JASE* 2017;30(4):303–371.
  DOI: `10.1016/j.echo.2017.01.007` ·
  PDF: https://www.asecho.org/wp-content/uploads/2025/04/2017VavularRegurgitationGuideline.pdf
  (VC, PISA EROA/RVol, объёмная RF, AR PHT/реверс в нисходящей аорте, PR индекс/PHT/ширина струи.)
- **Aortic Stenosis 2017** — Baumgartner et al., *JASE* 2017;30(4):372–392.
  DOI: `10.1016/j.echo.2017.02.009` ·
  PDF: https://www.asecho.org/wp-content/uploads/2017/04/2017ValveStenosisGuideline.pdf
  (мультиоконный CW Vmax/средний градиент; continuity AVA/AVAi; DVI.)
- **Valve Stenosis 2009** — ASE, *JASE* 2009. DOI: `10.1016/j.echo.2008.11.029` ·
  PDF: https://www.asecho.org/wp-content/uploads/2025/04/2009_Echo-Assessment-of-Valve-Stenosis_note_added.pdf
  (МС 2D/3D планиметрия на кончиках створок; PHT 220/PHT; ЛС CW Vmax.)
- **Rheumatic Heart Disease 2023** — Pandian et al., *JASE* 2023;36(1):3–28.
  DOI: `10.1016/j.echo.2022.10.009` ·
  PDF: https://www.asecho.org/wp-content/uploads/2023/01/PIIS0894731722005211.pdf
- **ASD & PFO 2015** — Silvestry et al., *JASE* 2015;28(8):910–958.
  DOI: `10.1016/j.echo.2015.05.015` ·
  PDF: https://www.asecho.org/wp-content/uploads/2025/04/2015_ASD-PFO.pdf
  (допплер Qp:Qs = (CSA_RVOT×VTI_RVOT)/(CSA_LVOT×VTI_LVOT).)
- **Prosthetic Valve Function 2024** — Zoghbi et al., *JASE* 2024;37(1):2–63.
  DOI: `10.1016/j.echo.2023.10.004` ·
  PDF: https://www.asecho.org/wp-content/uploads/2024/01/PIIS0894731723005333.pdf
  (в YAML указан как «2023» — это online-год; печатный — 2024, см. A15.)
- **Right Heart & PH 2025** — Mukherjee et al., *JASE* 2025;38(3):141–186.
  DOI: `10.1016/j.echo.2025.01.006` (erratum `2025.05.001`).
  (RVD1/2/3, FAC >35%, TAPSE >1.7 см, TDI S′ >9.5 см/с, RVFWLS <−20% в RV-focused A4C;
  RVWT субкостально конец диастоли <0.5 см; RA площадь <19 см², RAVi single-plane MOD <30;
  IVC субкостально 1–2 см от ПП; TRV ≥2.8 м/с + ≥2 признаков ЛГ; RVOT AccT; mPAP = ⅓PASP+⅔PAEDP.)
- **LV Diastolic Function & HFpEF 2025** — Nagueh et al., *JASE* 2025;38(7):537–569.
  DOI: `10.1016/j.echo.2025.03.011` ·
  PDF: https://www.asecho.org/wp-content/uploads/2025/07/Left-Ventricular-Diastolic-Function.pdf
  (митральный PW на кончиках 1–3 мм SV; TDI e′ 5–10 мм SV; E/e′; LAVi; TR Vmax; IVRT;
  PV S/D и systolic filling fraction; Ar–A; E/Vp цветной M-mode ≥50 см/с; LARS.)
- **Clinical Applications of Strain 2025** — Thomas et al., *JASE* 2025;38(11):985–1020.
  DOI: `10.1016/j.echo.2025.07.007` ·
  PDF: https://www.asecho.org/wp-content/uploads/2025/11/Strain-2025-Guideline-2.pdf
  + EACVI/ASE 2018 (Badano/Voigt, DOI: `10.1093/ehjci/jey042`).
  (энд-систолический LVGLS у AVC, знак минус; RVFWLS; LA LASr/LAScd/LASct, ноль R–R/QRS.)
- **Adult Echo Reporting 2025** — Taub et al., *JASE* 2025;38(9):735–774.
  DOI: `10.1016/j.echo.2025.06.001`.

### 2.2 BSE (`bsecho.org/Public/Public/Education/Guidelines.aspx`)

- **Minimum Dataset 2020** — Robinson et al., *Echo Res Pract* 2020;7(4):G29–G43.
  DOI: `10.1530/ERP-20-0026` · PMC7923056.
- **Normal Reference Intervals 2020** — Harkness et al., *ERP* 2020;7(1):G1–G18.
  DOI: `10.1530/ERP-19-0050` · PMC7040881 (erratum PMC8117370).
  (аорта SoV/STJ/прокс. восходящая: PLAX zoom конец диастоли **I–I**, индекс к **росту**;
  ЛЖ линейные/масса: **прямой 2D PLAX** предпочтителен, M-mode/Teichholz не рекомендуются,
  только компактный миокард; ЛП AP I–I рутинно не рекомендуется; LAVi — **только биплайн Simpson MOD**;
  ВТЛЖ — zoomed PLAX середина систолы I–I **на вставке створок / hinge points**.)
- **Right Heart 2020** · PMC7077526. **TV & PV 2020** · PMC8052586. **PH 2018** · PMC6055509.
  (RV-focused A4C для RVD1/2/3 и FAC; PSAX конец диастоли I–I для RVOT1/RVOT2 и MPA;
  размер ПП — **индексированная площадь RAAi ≤11 см²/м²**.)
- **LV Diastolic Function 2024** — Robinson et al., *Echo Res Pract* 2024;11:16.
  DOI: `10.1186/s44156-024-00051-2` · PMC11145885.
  (митральные кончики PW 1–3 мм SV; аннулярный PW для A (Ar–A); RUPV PW 1–2 см в вене;
  септальный/латеральный TDI e′ 5–10 мм SV, возрастные/половые пороги; LAVi только Simpson;
  zoomed LA strain LARs <18%, LAPs <8%; IVRT не рутинно.)
- **HCM 2021** — Turvey et al., *ERP* 2021;8(1):G61–G86. DOI: `10.1530/ERP-20-0042` · PMC8243716.
- **MV 2021** · PMC8495880. **AR 2025** · PMC11773781. **Replacement Valves 2019** · PMC6410760.
  **ACHD 2022** · PMC9578224. **AS 2021** — Ring et al., DOI: `10.1530/ERP-20-0035`.
- **Jenni et al. 2001** (LVNC) — *Heart* 2001;86:666. DOI: `10.1136/heart.86.6.666`
  (+ Stöllberger et al. для трабекул). BSE HCM 2021 сохраняет критерии Jenni в контексте ГКМП.

### 2.3 Прочие (уже в YAML, сохраняются как вторичные)

ESC/EACTS Valvular 2021; ESC/ERS PH 2022; ACC/AHA Aortic Disease 2022; AHA/ACC ACHD 2018;
EACVI/NORRE Kou 2014 (только референсные значения, не техника); Bargiggia 1989 (dP/dt, исторический).

## 3. Предлагаемые исправления метаданных YAML (ID не меняются)

> Применять **только после утверждения** этого документа. Все правки — только
> `name` / `full_name` / `unit` / `source` / `how_to`. `id`, `slug`, `norm_*`, `gradations`
> не трогаются (пороги — отдельное клиническое решение, не часть этого шага).
> Привязки кода (`PROJECTION_TO_HANDBOOK`, `report_norm_lookup`, `measurement_results_formatter`)
> не меняются этим YAML-патчем; единственное кодовое следствие (A1) — отдельным PR.

| # | Параметр(ы) | Поле | Сейчас (RU / EN) | Предлагается (RU / EN) | Почему / риск |
|---|---|---|---|---|---|
| A1 | `fac` (`left_ventricle/lv_systolic`) | `name`, `full_name`, `source`, `how_to` | RU `Фракция укорочения (FAC)`; EN `FAC`; source — ASE Right Heart 2025 (верный гайд, неверный топик) | RU `Фракция изменения площади ПЖ (FAC, алиас)` + `full_name`: `Фракционное изменение площади правого желудочка (FAC) — алиас fac_rv; не путать с фракцией укорочения ЛЖ (FS)`; EN `RV fractional area change (FAC, alias)` + `full_name`: `Right ventricular fractional area change (FAC) — alias of fac_rv; not LV fractional shortening (FS)`; source — как у `fac_rv`; `how_to` — идентичен `fac_rv` | FAC — это ПЖ (RV-focused A4C), а не ЛЖ; запись под `lv_systolic` с именем «укорочения» вводит в заблуждение. ID `fac` сохранён (его читает `measurement_results_formatter.py:454` как `param_id="fac"`), канонический `fac_rv` (`PROJECTION_TO_HANDBOOK["rv.fac"]="fac_rv"`, `report_norm_lookup["fac"]="fac_rv"`) не меняется. Кодовое следствие (отдельный PR, не YAML): `param_id="fac"` → `"fac_rv"`. Риск YAML-правки: нет. |
| A2 | `asc_aorta` (`aorta/aortic_dimensions`) | `name`, `full_name`, `source` | RU `Синусы` / `Восходящая аорта (анулярный уровень)`; EN `Sinuses` / `Ascending Aorta (Annular Level)` | RU `Синусы Вальсальвы (корень аорты)` / `Корень аорты на уровне синусов Вальсальвы (SoV)`; EN `Sinuses of Valsalva (aortic root)` / `Aortic root at the sinuses of Valsalva (SoV)`; source: `2015, ASE/EACVI, Chamber Quantification; 2015, ASE, Thoracic Aorta; 2020, BSE, Minimum Dataset` (+ ACC/AHA 2022 как вторичный) | `full_name` сейчас описывает восходящую аорту, а не синусы; ID `asc_aorta` звучит как «восходящая», но привязка `ao.sinus → asc_aorta` верна — ID не менять. Риск: нет. |
| A3 | `ascending_aorta` | `full_name`, `source` | RU `Восходящая аорта (на уровне лёгочной артерии)`; EN `Ascending Aorta (Pulmonary Artery Level)` | RU `Восходящая аорта (тубулярная часть)`; EN `Ascending aorta (tubular portion)`; source — как в A2 | «На уровне ЛА» путается с корнем; тубулярная часть — отдельный сегмент от SoV/STJ. Риск: нет. |
| A4 | `as_vmax`, `as_mg_aha`, `as_mg_esc`, `as_ava`, `as_ava_indexed`, `as_dsi` | `source` (6×) | `Bonita Anderson, Echo Reference Values, March 2017` (конспект, не гайд) | RU: `2017, ASE, Aortic Stenosis (Baumgartner et al., JASE 2017;30:372–392); 2009, ASE, Valve Stenosis; 2021, BSE, Aortic Stenosis (Ring et al.)` · EN аналогично | Пороги в `gradations` не менять: `as_mg_aha` (20/40) vs `as_mg_esc` (30/50) — осознанная разница AHA vs ESC, `how_to` у обоих одинаков (техника), разница — только в интерпретации. Риск: нет. |
| A5 | `gls` | `source` | `2015, ASE/EACVI, Chamber Quantification` | `2025, ASE, Clinical Applications of Strain (Thomas et al.); 2018, EACVI/ASE, Strain Standardization` | GLS — стрейн, не камерная квантификация 2015. Риск: нет. |
| A6 | `svi` | `source` | `2025, ASE, Diastolic Function` | `2015, ASE/EACVI, Chamber Quantification (LVOT SV); 2025, ASE, Diastolic Function (SVi)` | SVi = LVOT SV/BSA; техника — из Chamber Quant, применение — из Diastolic. Риск: нет. |
| A7 | `lars` | `source` | `2023, ASE, Left Atrial Strain: A Clinical Review` | `2025, ASE, Diastolic Function (LARS); 2025, ASE, Strain; 2024, BSE, Diastolic Function` | LARS — резервуарный стрейн ЛП в алгоритме диастолики 2025. Дублирует `la_strain_reservoir` по технике (разный контекст) — оба ID сохранить, `how_to` кросс-ссылаются. Риск: нет. |
| A8 | `lav`, `la_antpost` | `source` | `2014, EACVI/NORRE (Kou)` | `2015, ASE/EACVI, Chamber Quantification; 2020, BSE, Minimum Dataset` (Kou — только референсные значения) | Техника — из ASE/BSE, Kou — только нормы. Риск: нет. |
| A9 | `la_strain_reservoir`, `la_strain_conduit`, `la_strain_contractile` | `source` (3×) | `2018, EACVI/ASE (Sugimoto)` | `2018, EACVI/ASE, LA Strain; 2025, ASE, Strain; 2024, BSE, Diastolic Function` | Актуализация без смены техники. Риск: нет. |
| A10 | `ra_vol_index` | `source` | Локальный СОП BJCardio + альтернативы (Lang 2015, ASE 2025) | `2025, ASE, Right Heart & PH (RAVi, single-plane MOD); 2020, BSE, Right Heart (RAAi); локальные пороги BJCardio — см. gradations` | Официальный метод — ASE single-plane MOD; BSE — RAAi (см. D5). Локальные пороги остаются в `gradations`. Риск: нет. |
| A11 | `mr_eroa_secondary` | `source` | `2021, ESC/EACTS` (у primary — ASE 2017) | `2017, ASE/SCMR, Native Valvular Regurgitation (вторичная МР: пороги ниже); 2021, ESC/EACTS` | Техника PISA одна; пороги primary vs secondary различаются — это в `gradations`, не в `how_to`. Риск: нет. |
| A12 | `ar_edv_reversal` | `source` | `2021, ESC/EACTS` (остальные AR — ASE 2017) | `2017, ASE/SCMR, Native Valvular Regurgitation; 2021, ESC/EACTS` | Гармонизация. Риск: нет. |
| A13 | `ms_area`, `ms_mg`, `ms_pht`, `ts_area`, `ts_mg`, `ts_pht`, `ps_vmax` | `source` (7×) | Только `2021, ESC/EACTS` | Добавить `2009, ASE, Valve Stenosis` + BSE (`MV 2021` / `TV & PV 2020`) + для МС `2023, ASE, Rheumatic Heart Disease` | Техника ASE/BSE совпадает с ESC; ESC остаётся вторичным. Риск: нет. |
| A14 | `pa_diameter`, `pa_rvot`, `mpap`, `dpap`, `pvr`, `tr_vmax_ph`, `paat`, `pa_ao_ratio`, `rv_lv_ratio`, `pr_early_velocity` | `source` (10×) | Только `2022, ESC/ERS PH` | Добавить `2025, ASE, Right Heart & PH` + BSE (`PH 2018`; для RVOT/MPA — `Right Heart 2020` / `TV & PV 2020`) | Техника ASE/BSE — в `how_to`; ESC остаётся для алгоритма вероятности. Риск: нет. |
| A15 | `mv_prosth_*` (3×), `av_prosth_*` (3×) | `source` (6×) | `2023, ASE, Prosthetic Valve Function` | `2024, ASE, Prosthetic Valve Function (Zoghbi et al., JASE 2024;37:2–63; online 2023); 2019, BSE, Replacement Valves` | Только год/полная ссылка; пороги не менять. Риск: нет. |
| A16 | `qp_qs` | `source` | `2018, AHA/ACC ACHD` | `2015, ASE, ASD & PFO (допплер Qp:Qs); 2018, AHA/ACC ACHD; 2022, BSE, ACHD` | Формула — из ASE 2015. Риск: нет. |
| A17 | `heart_rate` (EN-only) | RU-запись + `source` | В RU-YAML отсутствует; EN source — `2015, ASE/EACVI, Chamber Quantification` | Добавить RU-запись `other/general/heart_rate`: RU `ЧСС`, unit `уд/мин`, тот же `id`; source RU/EN: `ECG; 2025, ASE, Adult Echo Reporting (ЧСС — по ЭКГ, не эхо-измерение)` | ЧСС — не эхо-параметр; `how_to` объясняет усреднение эхо за 3–5 циклов. Добавление RU-записи с тем же ID безопасно (EN уже есть). Риск: низкий — проверить, что RU-сторона не ожидает отсутствия `heart_rate`. |
| A18 | `lvedd` | `full_name` (RU) | `КДД ЛЖ (LVEDD)` при `name` `КДР ЛЖ (LVEDD)` | `Конечно-диастолический диаметр ЛЖ (LVEDD)` | Унификация КДД/КДР; EN уже `Left Ventricular End-Diastolic Dimension`. Риск: нет. |
| A19 | Отсутствующие/пустые `unit`: `e_e_prime_avg`, `rwt_hyp`, `evp_ratio`, `pr_index`, `nc_c_ratio`, `nc_trabeculations`, `mv_prosth_regurg`, `av_prosth_regurg`, `qp_qs` (`''`) | `unit` | `None` / `''` (схема требует `unit`) | Безразмерные → `''`→`ед.`? Нет: оставить пустым строкой? Предлагается: `e_e_prime_avg`/`rwt_hyp`/`evp_ratio`/`pr_index`/`nc_c_ratio`/`qp_qs` → `unit: ''` (безразмерный, как сейчас у `qp_qs`); `nc_trabeculations` → `шт.`/`count`; `mv_prosth_regurg`/`av_prosth_regurg` → `степень`/`grade` | Приведение к схеме без смены смысла; безразмерные не получают выдуманных единиц. Риск: нет (проверить рендер пустого unit в карточке). |
| A20 | Дубли-контексты (намеренные): `lvpwd_hyp`/`ivsd_hyp` ↔ `lvpwd`/`ivsd`; `la_vol_index` ↔ `lavi`; `tr_vmax` ↔ `tr_vmax_ph`; `fac` ↔ `fac_rv` (A1) | `how_to` (кросс-ссылка) | — | `how_to` дубликатов — та же техника + `см. также <id>`; ID не объединять | Объединение сломает `PROJECTION_TO_HANDBOOK`/`report_norm_lookup` и историю. Риск: нет. |
| A21 | `ra_lax`, `ra_sax` | `full_name` (добавить) | RU `Длина ПП (ПЗК)` / `Ширина ПП (КЖК)`; EN `RA Length (SAG)` / `RA Width (CLS)` | RU `Длина ПП (сагиттальная плоскость)` / `Ширина ПП (коронарная плоскость)`; EN `RA length (sagittal plane)` / `RA width (coronal plane)`; `name` не менять | Аббревиатуры ПЗК/КЖК/SAG/CLS неочевидны; `full_name` раскрывает плоскости. Риск: нет. |
| A22 | `descending_aorta`, `abdominal_aorta` | `source` | Только `2022, ACC/AHA Aortic Disease` | Добавить `2015, ASE, Thoracic Aorta (TTE-окна)` | TTE-техника — из ASE 2015. Риск: нет. |
| A23 | `lv_dpdt` | `source` | `1989, Bargiggia + калькуляторы` | Сохранить Bargiggia как исторический + `ASE/BSE: только при МР (CW), не рутинно для сократимости` | Предотвращает чтение dP/dt как рутинного индекса сократимости. Риск: нет. |
| A24 | `rv_gls` | `source` | Только ASE Right Heart 2025 | Добавить `2025, ASE, Strain` | Техника стрейн — из Strain 2025. Риск: нет. |
| A25 | `rimp`, `pvr`, `pr_index` | `how_to` (оговорка) | — | В `how_to` — формула + «не рутинно / только ориентир, катетеризация — референс» (см. §4) | Честное ограничение метода вместо умолчания. Риск: нет. |

### 3.1 Что НЕ менять этим патчем

- `id` всех 124 параметров, `slug` топиков/патологий, `norm_male/female`, `gradations` (пороги).
- `PROJECTION_TO_HANDBOOK` (`rv.fac → fac_rv`, `ao.sinus → asc_aorta` и др.),
  `report_norm_lookup.LABEL_TO_PARAM_ID` (`fac → fac_rv`), `measurement_results_formatter` (`param_id="fac"` — см. A1, отдельным PR).
- Не-ЭхоКГ топики и `pediatric_norms.yaml`.

### 3.2 Порядок применения после утверждения

1. Вставить `how_to` из §4 (RU+EN) в оба YAML (скриптом по `id`, валидация по `references_schema.json`).
2. Применить A1–A25 (только `name`/`full_name`/`unit`/`source` + RU `heart_rate` из A17).
3. Отдельным PR (не YAML): `measurement_results_formatter.py:454` `param_id="fac"` → `"fac_rv"` + тест.
4. Клинический рецензент подтверждает формулировки (REF-1); без текста блок `how_to` в карточке скрыт (UQ-12).

## 4. Параметры: текущие имена, ASE vs BSE и предлагаемые `how_to`

> Формат записи: `id` · раздел · имена RU/EN (с `full_name` и `unit`) · текущий `source` ·
> строка `ASE vs BSE` · `how_to.ru` / `how_to.en` (готовое содержимое YAML, каждый bullet — один элемент списка).

### 4.1 Левый желудочек (`left_ventricle`)

#### `lvedd` — RU: КДР ЛЖ (LVEDD) / EN: LVEDD
- Раздел: `left_ventricle / lv_dimensions` · unit: мм / mm
- Full: RU `КДД ЛЖ (LVEDD)` · EN `Left Ventricular End-Diastolic Dimension`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **расхождение (D2)** — ASE: 2D-guided M-mode или прямой 2D; BSE: прямой 2D PLAX, M-mode/Teichholz не рекомендуются.
- how_to.ru:
  - `PLAX, zoom: линейный размер ЛЖ в конце диастоли (перед QRS) на уровне кончиков створок МК, перпендикулярно длинной оси ЛЖ; только компактный миокард, без трабекул и папиллярных мышц.`
  - `ASE — 2D-guided M-mode или прямой 2D; BSE — прямой 2D PLAX (M-mode/Teichholz не рекомендуются).`
- how_to.en:
  - `PLAX zoom: LV linear dimension at end-diastole (before QRS) at mitral leaflet tips, perpendicular to the LV long axis; compacted myocardium only, excluding trabeculae and papillary muscles.`
  - `ASE — 2D-guided M-mode or direct 2D; BSE — direct 2D PLAX preferred (M-mode/Teichholz discouraged).`

#### `lvesd` — RU: КСР ЛЖ (LVESD) / EN: LVESD
- Раздел: `left_ventricle / lv_dimensions` · unit: мм / mm
- Full: RU `Конечно-систолический диаметр (LVESD)` · EN `Left Ventricular End-Systolic Dimension`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **расхождение (D2)** — как у `lvedd` (M-mode vs прямой 2D).
- how_to.ru:
  - `PLAX, zoom: линейный размер ЛЖ в конце систолы (минимальная полость, перед открытием МК) на уровне кончиков створок МК, перпендикулярно длинной оси ЛЖ; только компактный миокард.`
  - `ASE — 2D-guided M-mode или прямой 2D; BSE — прямой 2D PLAX (M-mode/Teichholz не рекомендуются).`
- how_to.en:
  - `PLAX zoom: LV linear dimension at end-systole (smallest cavity, before mitral opening) at mitral leaflet tips, perpendicular to the LV long axis; compacted myocardium only.`
  - `ASE — 2D-guided M-mode or direct 2D; BSE — direct 2D PLAX preferred (M-mode/Teichholz discouraged).`

#### `lvedv` — RU: КДО ЛЖ (LVEDV) / EN: LVEDV
- Раздел: `left_ventricle / lv_dimensions` · unit: мл / mL
- Full: RU `Конечно-диастолический объём ЛЖ (биплайн Симпсона)` · EN `Left Ventricular End-Diastolic Volume (biplane Simpson)`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults (биплайн Симпсона)`
- ASE vs BSE: **совпадает** — обе биплайн Simpson (MOD), A4C+A2C.
- how_to.ru:
  - `А4С+А2С, биплайн Simpson (MOD): эндокардиальная граница в конце диастоли (перед QRS), без форшортинга; усреднение за 3–5 циклов (при ФП — больше).`
- how_to.en:
  - `A4C+A2C biplane Simpson (MOD): endocardial border at end-diastole (before QRS), avoiding foreshortening; average 3–5 beats (more in AF).`

#### `lvedvi` — RU: КДО ЛЖ (LVEDVi) / EN: LVEDVi
- Раздел: `left_ventricle / lv_dimensions` · unit: мл/м² / mL/m²
- Full: RU `Конечно-диастолический объём (LVEDVi)` · EN `Left Ventricular End-Diastolic Volume Index`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults (биплайн Симпсона)`
- ASE vs BSE: **совпадает** — как у `lvedv`, затем деление на BSA.
- how_to.ru:
  - `Как у LVEDV (А4С+А2С, биплайн Simpson, конец диастоли, без форшортинга); индекс = объём / площадь тела (BSA).`
- how_to.en:
  - `As for LVEDV (A4C+A2C biplane Simpson, end-diastole, no foreshortening); indexed value = volume / body surface area (BSA).`

#### `lvesv` — RU: КСО ЛЖ (LVESV) / EN: LVESV
- Раздел: `left_ventricle / lv_dimensions` · unit: мл / mL
- Full: RU `Конечно-систолический объём ЛЖ (биплайн Симпсона)` · EN `Left Ventricular End-Systolic Volume (biplane Simpson)`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults (биплайн Симпсона)`
- ASE vs BSE: **совпадает** — обе биплайн Simpson (MOD), A4C+A2C.
- how_to.ru:
  - `А4С+А2С, биплайн Simpson (MOD): эндокардиальная граница в конце систолы (минимальный объём), без форшортинга; усреднение за 3–5 циклов (при ФП — больше).`
- how_to.en:
  - `A4C+A2C biplane Simpson (MOD): endocardial border at end-systole (smallest volume), avoiding foreshortening; average 3–5 beats (more in AF).`

#### `lvesvi` — RU: КСО ЛЖ (LVESVi) / EN: LVESVi
- Раздел: `left_ventricle / lv_dimensions` · unit: мл/м² / mL/m²
- Full: RU `Конечно-систолический объём (LVESVi)` · EN `Left Ventricular End-Systolic Volume Index`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults (биплайн Симпсона)`
- ASE vs BSE: **совпадает** — как у `lvesv`, затем деление на BSA.
- how_to.ru:
  - `Как у LVESV (А4С+А2С, биплайн Simpson, конец систолы, без форшортинга); индекс = объём / площадь тела (BSA).`
- how_to.en:
  - `As for LVESV (A4C+A2C biplane Simpson, end-systole, no foreshortening); indexed value = volume / body surface area (BSA).`

#### `lvpwd` — RU: ЗСЛЖ (LVPWd) / EN: LVPWd
- Раздел: `left_ventricle / lv_dimensions` · unit: мм / mm
- Full: RU `Толщина задней стенки (LVPWd)` · EN `LV Posterior Wall Thickness`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** (BSE подчёркивает только компактный миокард).
- how_to.ru:
  - `PLAX, zoom, конец диастоли: толщина задней стенки ЛЖ перпендикулярно стенке на уровне кончиков МК; только компактный миокард, без трабекул.`
- how_to.en:
  - `PLAX zoom, end-diastole: LV posterior wall thickness perpendicular to the wall at mitral leaflet tips; compacted myocardium only, excluding trabeculae.`

#### `ivsd` — RU: МЖП (IVSd) / EN: IVSd
- Раздел: `left_ventricle / lv_dimensions` · unit: мм / mm
- Full: RU `Толщина МЖП (IVSd)` · EN `Interventricular Septum Thickness`
- Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** (BSE подчёркивает только компактный миокард).
- how_to.ru:
  - `PLAX, zoom, конец диастоли: толщина МЖП перпендикулярно стенке на уровне кончиков МК; только компактный миокард, без трабекул и папиллярных мышц.`
- how_to.en:
  - `PLAX zoom, end-diastole: interventricular septal thickness perpendicular to the wall at mitral leaflet tips; compacted myocardium only, excluding trabeculae and papillary muscles.`

#### `lvm` — RU: ММ ЛЖ (LVM) / EN: LVM
- Раздел: `left_ventricle / lv_geometry` · unit: г / g
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** по формуле (куб); входные линейные размеры — см. D2.
- how_to.ru:
  - `По линейным размерам конца диастоли (LVEDD, IVSd, LVPWd): масса = 0.8×1.04×[(LVEDD+IVSd+LVPWd)³ − LVEDD³] + 0.6 (куб, ASE).`
- how_to.en:
  - `From end-diastolic linear dimensions (LVEDD, IVSd, LVPWd): mass = 0.8×1.04×[(LVEDD+IVSd+LVPWd)³ − LVEDD³] + 0.6 (ASE cube formula).`

#### `lvmi_hyp` — RU: Индекс массы миокарда (LVMI) / EN: LVMI
- Раздел: `left_ventricle / lv_geometry` · unit: г/м² / g/m²
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — как у `lvm`, затем деление на BSA.
- how_to.ru:
  - `Как у LVM (куб по LVEDD/IVSd/LVPWd конца диастоли); индекс = масса / площадь тела (BSA).`
- how_to.en:
  - `As for LVM (cube formula from end-diastolic LVEDD/IVSd/LVPWd); indexed value = mass / body surface area (BSA).`

#### `rwt_hyp` — RU: Относительная толщина стенок (RWT) / EN: RWT
- Раздел: `left_ventricle / lv_geometry` · unit: — / —
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — безразмерное отношение.
- how_to.ru:
  - `Безразмерное: RWT = 2×LVPWd / LVEDD (конец диастоли, PLAX zoom на уровне кончиков МК).`
- how_to.en:
  - `Dimensionless: RWT = 2×LVPWd / LVEDD (end-diastole, PLAX zoom at mitral leaflet tips).`

#### `lvpwd_hyp` — RU: Толщина задней стенки (LVPWd) / EN: LVPWd
- Раздел: `left_ventricle / lv_geometry` · unit: мм / mm
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — дубликат-контекст `lvpwd` (гипертрофия vs размеры), см. A20.
- how_to.ru:
  - `Как у LVPWd (PLAX zoom, конец диастоли, компактный миокард); см. также lvpwd.`
- how_to.en:
  - `As for LVPWd (PLAX zoom, end-diastole, compacted myocardium); see also lvpwd.`

#### `ivsd_hyp` — RU: Толщина МЖП (IVSd) / EN: IVSd
- Раздел: `left_ventricle / lv_geometry` · unit: мм / mm
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — дубликат-контекст `ivsd` (гипертрофия vs размеры), см. A20.
- how_to.ru:
  - `Как у IVSd (PLAX zoom, конец диастоли, компактный миокард); см. также ivsd.`
- how_to.en:
  - `As for IVSd (PLAX zoom, end-diastole, compacted myocardium); see also ivsd.`

#### `lvef` — RU: Фракция выброса (LVEF, Симпсон) / EN: LVEF (Simpson)
- Раздел: `left_ventricle / lv_systolic` · unit: % / %
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — обе биплайн Simpson; 3D — при хорошем качестве (см. `lvef3d`).
- how_to.ru:
  - `А4С+А2С, биплайн Simpson: ФВ = (КДО − КСО)/КДО×100%, без форшортинга; усреднение за 3–5 циклов (при ФП — больше).`
- how_to.en:
  - `A4C+A2C biplane Simpson: EF = (EDV − ESV)/EDV×100%, avoiding foreshortening; average 3–5 beats (more in AF).`

#### `gls` — RU: Глобальный продольный стрейн (GLS) / EN: GLS
- Раздел: `left_ventricle / lv_systolic` · unit: % / %
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** по технике (спекл-трекинг); пороги вендор-специфичны. Source — см. A5.
- how_to.ru:
  - `Спекл-трекинг в А4С/А2С/А3С, энд-систолический пик (у AVC), усреднение по сегментам; знак минус сохраняется, без форшортинга.`
- how_to.en:
  - `Speckle-tracking in A4C/A2C/A3C, end-systolic peak (at AVC), averaged across segments; negative sign retained, avoiding foreshortening.`

#### `lvef3d` — RU: Фракция выброса 3D (LVEF 3D) / EN: LVEF 3D
- Раздел: `left_ventricle / lv_systolic` · unit: % / %
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — обе принимают 3D full-volume как референс при хорошем качестве.
- how_to.ru:
  - `3D full-volume: эндокардиальная граница в 3D, КДО/КСО без геометрических допущений; ФВ = (КДО − КСО)/КДО×100%.`
- how_to.en:
  - `3D full-volume: 3D endocardial border, EDV/ESV without geometric assumptions; EF = (EDV − ESV)/EDV×100%.`

#### `lv_dpdt` — RU: dP/dt ЛЖ (MR) / EN: LV dP/dt (MR)
- Раздел: `left_ventricle / lv_systolic` · unit: мм рт. ст./с / mmHg/s
- Full: — · Source сейчас: `1989, Bargiggia et al., Circulation 80:1287–1292 (dP/dt по CW-допплеру); порог >1200 мм рт. ст./с — как в клинических эхо-калькуляторах`
- ASE vs BSE: **совпадает** — обе не рекомендуют рутинно; только при МР. См. A23.
- how_to.ru:
  - `CW струи МР: сегмент 1–3 м/с, dP/dt = 4×(v2² − v1²)/Δt; только при МР, не рутинный индекс сократимости.`
- how_to.en:
  - `CW MR jet: 1–3 m/s segment, dP/dt = 4×(v2² − v1²)/Δt; only with MR, not a routine contractility index.`

#### `svi` — RU: Ударный индекс (SVi) / EN: SVi
- Раздел: `left_ventricle / lv_systolic` · unit: мл/м² / mL/m²
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **расхождение (D4)** — уровень диаметра ВТЛЖ: ASE кольцо/3–10 мм субвальвулярно vs BSE hinge points.
- how_to.ru:
  - `PW в ВТЛЖ (под АК): УО = площадь ВТЛЖ × VTI систолической огибающей; SVi = УО / BSA.`
  - `Диаметр ВТЛЖ: ASE — на уровне кольца или 3–10 мм субвальвулярно (совпадая с PW-окном); BSE — на вставке створок / hinge points (zoomed PLAX, середина систолы, I–I).`
- how_to.en:
  - `PW in the LVOT (below the AV): SV = LVOT area × systolic envelope VTI; SVi = SV / BSA.`
  - `LVOT diameter: ASE — at the annulus or 3–10 mm subvalvular (matching the PW window); BSE — at cusp insertion / hinge points (zoomed PLAX, mid-systole, I–I).`

#### `fac` — RU: Фракция укорочения (FAC) / EN: FAC
- Раздел: `left_ventricle / lv_systolic` · unit: % / %
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** с `fac_rv` (алиас, см. A1) — это ПЖ, не ЛЖ.
- how_to.ru:
  - `Алиас fac_rv (ПЖ, не ЛЖ): RV-focused А4С, площади ПЖ в конце диастоли/систолы; FAC = (EDA − ESA)/EDA×100%; см. fac_rv.`
- how_to.en:
  - `Alias of fac_rv (RV, not LV): RV-focused A4C, RV areas at end-diastole/end-systole; FAC = (EDA − ESA)/EDA×100%; see fac_rv.`

#### `e_e_prime_avg` — RU: Среднее E/e' / EN: Mean E/e'
- Раздел: `left_ventricle / lv_diastolic` · unit: — / —
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **совпадает** — E (кончики МК) / среднее e′ (септальный+латеральный)/2.
- how_to.ru:
  - `E — митральный PW на кончиках створок (SV 1–3 мм), e′ — TDI 5–10 мм SV (септальный+латеральный)/2; E/e′ = E / среднее e′.`
- how_to.en:
  - `E — mitral PW at leaflet tips (1–3 mm sample), e′ — TDI 5–10 mm sample (septal+lateral)/2; E/e′ = E / mean e′.`

#### `e_prime_sept` — RU: e' септальная / EN: Septal e'
- Раздел: `left_ventricle / lv_diastolic` · unit: см/с / cm/s
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **совпадает** — TDI септального кольца, 5–10 мм SV (пороги возрастные/половые — в `gradations`).
- how_to.ru:
  - `TDI PW у септального кольца МК (SV 5–10 мм), раннедиастолический пик e′, угол <20°; усреднение за 3–5 циклов.`
- how_to.en:
  - `TDI PW at the septal mitral annulus (5–10 mm sample), early-diastolic e′ peak, angle <20°; average 3–5 beats.`

#### `e_prime_lat` — RU: e' латеральная / EN: Lateral e'
- Раздел: `left_ventricle / lv_diastolic` · unit: см/с / cm/s
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **совпадает** — TDI латерального кольца, 5–10 мм SV.
- how_to.ru:
  - `TDI PW у латерального кольца МК (SV 5–10 мм), раннедиастолический пик e′, угол <20°; усреднение за 3–5 циклов.`
- how_to.en:
  - `TDI PW at the lateral mitral annulus (5–10 mm sample), early-diastolic e′ peak, angle <20°; average 3–5 beats.`

#### `la_vol_index` — RU: Объём ЛП (LAVi) / EN: LAVi
- Раздел: `left_ventricle / lv_diastolic` · unit: мл/м² / mL/m²
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **расхождение (D3)** — ASE: Simpson или area-length; BSE: только Simpson MOD.
- how_to.ru:
  - `А4С+А2С без форшортинга (длины в пределах 5 мм), конец систолы (максимальный объём); LAVi = объём / BSA.`
  - `ASE — биплайн Simpson (MOD) или area-length; BSE — только биплайн Simpson MOD (area-length завышает на 10–15%).`
- how_to.en:
  - `A4C+A2C without foreshortening (lengths within 5 mm), end-systole (maximal volume); LAVi = volume / BSA.`
  - `ASE — biplane Simpson (MOD) or area-length; BSE — biplane Simpson MOD only (area-length overestimates by 10–15%).`

#### `tr_vmax` — RU: Максимальная скорость ТР / EN: TR Vmax
- Раздел: `left_ventricle / lv_diastolic` · unit: м/с / m/s
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **совпадает** — CW в RV-focused A4C. Дубликат-контекст `tr_vmax_ph` (ЛГ), см. A20.
- how_to.ru:
  - `CW струи ТР в RV-focused А4С (при необходимости — несколько окон), выравнивание струи, пиковая скорость; усреднение за 3–5 циклов; см. также tr_vmax_ph.`
- how_to.en:
  - `CW TR jet in RV-focused A4C (additional windows if needed), jet alignment, peak velocity; average 3–5 beats; see also tr_vmax_ph.`

#### `ivrt` — RU: Время изоволюмической релаксации (IVRT) / EN: IVRT
- Раздел: `left_ventricle / lv_diastolic` · unit: мс / ms
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **расхождение (D7)** — ASE описывает; BSE — не рутинно.
- how_to.ru:
  - `PW в А4С: от конца систолического потока в ВТЛЖ до начала митрального E.`
  - `ASE — в алгоритме диастолики 2025; BSE — не рутинно.`
- how_to.en:
  - `PW in A4C: from the end of LVOT systolic flow to the onset of mitral E.`
  - `ASE — in the 2025 diastolic algorithm; BSE — not routine.`

#### `pv_systolic_ff` — RU: Систолическая фракция наполнения ЛВ / EN: Systolic filling fraction
- Раздел: `left_ventricle / lv_diastolic` · unit: % / %
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **совпадает** — RUPV PW, S/D.
- how_to.ru:
  - `RUPV PW в 1–2 см от устья вены: волны S и D; SFF = длительность S / общая длительность потока.`
- how_to.en:
  - `RUPV PW 1–2 cm into the vein: S and D waves; SFF = S duration / total flow duration.`

#### `pv_ar_duration` — RU: Разница длительности Ar и A (Ar-A) / EN: Ar-A duration difference
- Раздел: `left_ventricle / lv_diastolic` · unit: мс / ms
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **расхождение (D8)** — окно для A: ASE митральный PW vs BSE аннулярный PW.
- how_to.ru:
  - `Ar — RUPV PW (реверс после A), A — митральный PW (ASE) или аннулярный PW (BSE); Ar−A = длительность Ar − длительность A.`
- how_to.en:
  - `Ar — RUPV PW (reversal after A), A — mitral PW (ASE) or annular PW (BSE); Ar−A = Ar duration − A duration.`

#### `pv_ar_velocity` — RU: Скорость волны Ar (лёгочные вены) / EN: Ar wave velocity (pulmonary veins)
- Раздел: `left_ventricle / lv_diastolic` · unit: см/с / cm/s
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **совпадает** — RUPV PW, пик Ar.
- how_to.ru:
  - `RUPV PW в 1–2 см от устья: пиковая скорость волны Ar (реверс после A).`
- how_to.en:
  - `RUPV PW 1–2 cm into the vein: peak Ar wave velocity (reversal after A).`

#### `evp_ratio` — RU: Соотношение E/Vp / EN: E/Vp ratio
- Раздел: `left_ventricle / lv_diastolic` · unit: — / —
- Full: — · Source сейчас: `2025, ASE, Recommendations for the Evaluation of Left Ventricular Diastolic Function by Echocardiography`
- ASE vs BSE: **расхождение (D9)** — ASE описывает; BSE — не рутинно.
- how_to.ru:
  - `E — митральный PW, Vp — цветной M-mode в А4С (от кончиков МК к верхушке, сдвиг ≥50 см/с); E/Vp = E / Vp.`
  - `ASE — описан в алгоритме 2025; BSE — не рутинно.`
- how_to.en:
  - `E — mitral PW, Vp — color M-mode in A4C (from mitral tips to apex, shift ≥50 cm/s); E/Vp = E / Vp.`
  - `ASE — described in the 2025 algorithm; BSE — not routine.`

#### `lars` — RU: Индекс растяжимости ЛП (LARS) / EN: LARS
- Раздел: `left_ventricle / lv_diastolic` · unit: % / %
- Full: — · Source сейчас: `2023, ASE, Left Atrial Strain: A Clinical Review`
- ASE vs BSE: **совпадает** по технике (резервуарный стрейн); дубликат-контекст `la_strain_reservoir`, см. A7/A20.
- how_to.ru:
  - `Резервуарный стрейн ЛП (LASr) в А4С/А2С, ноль — R–R (ASE) или QRS; см. также la_strain_reservoir.`
- how_to.en:
  - `LA reservoir strain (LASr) in A4C/A2C, zero-reference R–R (ASE) or QRS; see also la_strain_reservoir.`

### 4.2 Левое предсердие (`left_atrium`)

#### `lav` — RU: Объём левого предсердия (LAV) / EN: LAV
- Раздел: `left_atrium / la_dimensions` · unit: мл / mL
- Full: — · Source сейчас: `2014, EACVI/NORRE, Normal Values for Echocardiography (Kou et al.)`
- ASE vs BSE: **расхождение (D3)** — как у `la_vol_index` (Simpson или area-length vs только Simpson MOD).
- how_to.ru:
  - `А4С+А2С без форшортинга (длины в пределах 5 мм), конец систолы (максимальный объём), эндокардиальная граница.`
  - `ASE — биплайн Simpson (MOD) или area-length; BSE — только биплайн Simpson MOD (area-length завышает на 10–15%).`
- how_to.en:
  - `A4C+A2C without foreshortening (lengths within 5 mm), end-systole (maximal volume), endocardial border.`
  - `ASE — biplane Simpson (MOD) or area-length; BSE — biplane Simpson MOD only (area-length overestimates by 10–15%).`

#### `lavi` — RU: Индексированый объём ЛП (LAVi) / EN: LAVi
- Раздел: `left_atrium / la_dimensions` · unit: мл/м² / mL/m²
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **расхождение (D3)** — дубликат-контекст `la_vol_index` (ЛП vs диастолика), см. A20.
- how_to.ru:
  - `Как у LAV (А4С+А2С, конец систолы, без форшортинга); LAVi = объём / BSA; см. также la_vol_index.`
  - `ASE — Simpson или area-length; BSE — только Simpson MOD.`
- how_to.en:
  - `As for LAV (A4C+A2C, end-systole, no foreshortening); LAVi = volume / BSA; see also la_vol_index.`
  - `ASE — Simpson or area-length; BSE — Simpson MOD only.`

#### `la_area` — RU: Площадь левого предсердия / EN: LA Area
- Раздел: `left_atrium / la_dimensions` · unit: см² / cm²
- Full: — · Source сейчас: `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults (площадь ЛП в 4-кам. виде)`
- ASE vs BSE: **совпадает** (обе — вспомогательно к объёму; BSE предпочитает объём).
- how_to.ru:
  - `А4С, планиметрия ЛП в конце систолы (максимальная площадь); вспомогательно к объёму.`
- how_to.en:
  - `A4C LA planimetry at end-systole (maximal area); adjunct to volume.`

#### `la_antpost` — RU: Передне-задний размер (PLAX) / EN: Anteroposterior dimension (PLAX)
- Раздел: `left_atrium / la_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2014, EACVI/NORRE, Normal Values for Echocardiography (Kou et al.)`
- ASE vs BSE: **расхождение (D6)** — ASE допускает; BSE не рекомендует рутинно.
- how_to.ru:
  - `PLAX, I–I, конец систолы: передне-задний размер ЛП.`
  - `ASE — допустим как вспомогательный; BSE — не рекомендуется рутинно (плохая воспроизводимость).`
- how_to.en:
  - `PLAX, I–I, end-systole: LA anteroposterior dimension.`
  - `ASE — acceptable as an adjunct; BSE — not recommended routinely (poor reproducibility).`

#### `la_strain_reservoir` — RU: Стрейн ЛП — резервуар (LASr) / EN: LA Strain — Reservoir (LASr)
- Раздел: `left_atrium / la_dimensions` · unit: % / %
- Full: — · Source сейчас: `2018, EACVI/ASE, Standardization of Left Atrial Strain (Sugimoto et al.)`
- ASE vs BSE: **совпадает** по технике (BSE — zoomed). Source — см. A9.
- how_to.ru:
  - `Спекл-трекинг ЛП в А4С/А2С (zoom при возможности), резервуарная фаза; ноль — R–R (ASE) или QRS.`
- how_to.en:
  - `LA speckle-tracking in A4C/A2C (zoomed if possible), reservoir phase; zero-reference R–R (ASE) or QRS.`

#### `la_strain_conduit` — RU: Стрейн ЛП — конduit (LAS-passive) / EN: LA Strain — Conduit (LAS-passive)
- Раздел: `left_atrium / la_dimensions` · unit: % / %
- Full: — · Source сейчас: `2018, EACVI/ASE, Standardization of Left Atrial Strain (Sugimoto et al.)`
- ASE vs BSE: **совпадает** по технике (BSE — zoomed). Source — см. A9.
- how_to.ru:
  - `Спекл-трекинг ЛП в А4С/А2С (zoom при возможности), конduit-фаза (пассивное наполнение); ноль — R–R (ASE) или QRS.`
- how_to.en:
  - `LA speckle-tracking in A4C/A2C (zoomed if possible), conduit phase (passive filling); zero-reference R–R (ASE) or QRS.`

#### `la_strain_contractile` — RU: Стрейн ЛП — контрактильная (LAS-active) / EN: LA Strain — Contractile (LAS-active)
- Раздел: `left_atrium / la_dimensions` · unit: % / %
- Full: — · Source сейчас: `2018, EACVI/ASE, Standardization of Left Atrial Strain (Sugimoto et al.)`
- ASE vs BSE: **совпадает** по технике (BSE — zoomed). Source — см. A9.
- how_to.ru:
  - `Спекл-трекинг ЛП в А4С/А2С (zoom при возможности), контрактильная фаза (сокращение ЛП); ноль — R–R (ASE) или QRS.`
- how_to.en:
  - `LA speckle-tracking in A4C/A2C (zoomed if possible), contractile phase (atrial contraction); zero-reference R–R (ASE) or QRS.`

### 4.3 Правый желудочек (`right_ventricle`)

#### `rvd1` — RU: Базальный диаметр ПЖ (RVD1) / EN: RV Basal Diameter (RVD1)
- Раздел: `right_ventricle / rv_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе RV-focused A4C, конец диастоли.
- how_to.ru:
  - `RV-focused А4С, конец диастоли: базальный диаметр ПЖ (от латеральной стенки до септальной, на уровне трикуспидального кольца).`
- how_to.en:
  - `RV-focused A4C, end-diastole: RV basal diameter (lateral wall to septum at tricuspid annular level).`

#### `rvd2` — RU: Средний диаметр ПЖ (RVD2) / EN: RV Mid Diameter (RVD2)
- Раздел: `right_ventricle / rv_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе RV-focused A4C, конец диастоли.
- how_to.ru:
  - `RV-focused А4С, конец диастоли: средний диаметр ПЖ (на уровне кончиков трикуспидальных створок).`
- how_to.en:
  - `RV-focused A4C, end-diastole: RV mid diameter (at tricuspid leaflet tips level).`

#### `rvd3` — RU: Длина ПЖ (RVD3) / EN: RV Length (RVD3)
- Раздел: `right_ventricle / rv_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе RV-focused A4C, конец диастоли.
- how_to.ru:
  - `RV-focused А4С, конец диастоли: продольная длина ПЖ (от трикуспидального кольца до верхушки ПЖ).`
- how_to.en:
  - `RV-focused A4C, end-diastole: RV longitudinal length (tricuspid annulus to RV apex).`

#### `rv_wall` — RU: Толщина стенки ПЖ / EN: RV Wall Thickness
- Раздел: `right_ventricle / rv_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — субкостально, конец диастоли.
- how_to.ru:
  - `Субкостально, конец диастоли: толщина свободной стенки ПЖ, без трабекул и модераторного пучка.`
- how_to.en:
  - `Subcostal, end-diastole: RV free-wall thickness, excluding trabeculae and moderator band.`

#### `rvedv` — RU: Конечно-диастолический объём ПЖ (RVEDV) / EN: RVEDV
- Раздел: `right_ventricle / rv_dimensions` · unit: мл / mL
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — 3D предпочтительно; 2D — только ориентир.
- how_to.ru:
  - `3D full-volume ПЖ, конец диастоли (предпочтительно); 2D-объём — только ориентир (сложная геометрия ПЖ).`
- how_to.en:
  - `3D full-volume RV, end-diastole (preferred); 2D volume is only approximate (complex RV geometry).`

#### `rvesv` — RU: Конечно-систолический объём ПЖ (RVESV) / EN: RVESV
- Раздел: `right_ventricle / rv_dimensions` · unit: мл / mL
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — 3D предпочтительно; 2D — только ориентир.
- how_to.ru:
  - `3D full-volume ПЖ, конец систолы (предпочтительно); 2D-объём — только ориентир (сложная геометрия ПЖ).`
- how_to.en:
  - `3D full-volume RV, end-systole (preferred); 2D volume is only approximate (complex RV geometry).`

#### `rv_area` — RU: Площадь ПЖ в 4-камерной позиции / EN: RV Area (4-chamber)
- Раздел: `right_ventricle / rv_dimensions` · unit: см² / cm²
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — RV-focused A4C, конец диастоли.
- how_to.ru:
  - `RV-focused А4С, конец диастоли: планиметрия площади ПЖ (эндокардиальная граница).`
- how_to.en:
  - `RV-focused A4C, end-diastole: RV area planimetry (endocardial border).`

#### `tapss` — RU: TAPSE / EN: TAPSE
- Раздел: `right_ventricle / rv_systolic` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — M-mode в RV-focused A4C.
- how_to.ru:
  - `M-mode в RV-focused А4С: экскурсия латерального трикуспидального кольца от конца диастоли до пика систолы.`
- how_to.en:
  - `M-mode in RV-focused A4C: lateral tricuspid annular excursion from end-diastole to peak systole.`

#### `fac_rv` — RU: FAC / EN: FAC
- Раздел: `right_ventricle / rv_systolic` · unit: % / %
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе RV-focused A4C. Канонический FAC (алиас `fac` — см. A1).
- how_to.ru:
  - `RV-focused А4С: площади ПЖ в конце диастоли (EDA) и конце систолы (ESA); FAC = (EDA − ESA)/EDA×100%.`
- how_to.en:
  - `RV-focused A4C: RV areas at end-diastole (EDA) and end-systole (ESA); FAC = (EDA − ESA)/EDA×100%.`

#### `s_prime_rv` — RU: S' (TDI) / EN: S' (TDI)
- Раздел: `right_ventricle / rv_systolic` · unit: см/с / cm/s
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — TDI латерального трикуспидального кольца.
- how_to.ru:
  - `TDI PW у латерального трикуспидального кольца в RV-focused А4С: систолический пик S′.`
- how_to.en:
  - `TDI PW at the lateral tricuspid annulus in RV-focused A4C: systolic S′ peak.`

#### `rv_dpdt` — RU: dP/dt ПЖ (TR) / EN: RV dP/dt (TR)
- Раздел: `right_ventricle / rv_systolic` · unit: мм рт. ст./с / mmHg/s
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе не рекомендуют рутинно; только при ТР.
- how_to.ru:
  - `CW струи ТР: сегмент 1–3 м/с, dP/dt = 4×(v2² − v1²)/Δt; только при ТР, не рутинный индекс.`
- how_to.en:
  - `CW TR jet: 1–3 m/s segment, dP/dt = 4×(v2² − v1²)/Δt; only with TR, not routine.`

#### `rv_gls` — RU: RV GLS (6 сегментов) / EN: RV GLS (6 segments)
- Раздел: `right_ventricle / rv_systolic` · unit: % / %
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** по технике (6 сегментов RV-focused A4C). Source — см. A24.
- how_to.ru:
  - `Спекл-трекинг в RV-focused А4С, 6 сегментов (3 свободной стенки + 3 септальных), энд-систолический пик; знак минус сохраняется.`
- how_to.en:
  - `Speckle-tracking in RV-focused A4C, 6 segments (3 free-wall + 3 septal), end-systolic peak; negative sign retained.`

#### `rvfwls` — RU: RV свободная стенка (RVFWLS, 3 сегмента) / EN: RV Free Wall (RVFWLS, 3 segments)
- Раздел: `right_ventricle / rv_systolic` · unit: % / %
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — только свободная стенка (3 сегмента), RV-focused A4C.
- how_to.ru:
  - `Спекл-трекинг в RV-focused А4С, только 3 сегмента свободной стенки ПЖ, энд-систолический пик; знак минус сохраняется.`
- how_to.en:
  - `Speckle-tracking in RV-focused A4C, 3 free-wall segments only, end-systolic peak; negative sign retained.`

#### `rvef3d` — RU: ФВ ПЖ (3D) / EN: RVEF 3D
- Раздел: `right_ventricle / rv_systolic` · unit: % / %
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — 3D full-volume.
- how_to.ru:
  - `3D full-volume ПЖ: КДО/КСО без геометрических допущений; ФВ ПЖ = (КДО − КСО)/КДО×100%.`
- how_to.en:
  - `3D full-volume RV: EDV/ESV without geometric assumptions; RVEF = (EDV − ESV)/EDV×100%.`

#### `rimp` — RU: RIMP / Tei / EN: RIMP / Tei
- Раздел: `right_ventricle / rv_systolic` · unit: — / —
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе: ограниченно, зависит от ЧСС/ритма. См. A25.
- how_to.ru:
  - `TDI: RIMP = (ICT + IRT)/ET (время изоволюмического сокращения + релаксации / время выброса); не рутинно, зависит от ЧСС/ритма.`
- how_to.en:
  - `TDI: RIMP = (ICT + IRT)/ET (isovolumic contraction + relaxation time / ejection time); not routine, heart-rate/rhythm dependent.`

#### `e_a_rv` — RU: E/A ПЖ / EN: RV E/A
- Раздел: `right_ventricle / rv_diastolic` · unit: — / —
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — PW трикуспидального притока, RV-focused A4C.
- how_to.ru:
  - `PW трикуспидального притока в RV-focused А4С: раннедиастолическая E и предсердная A; E/A = E / A.`
- how_to.en:
  - `PW tricuspid inflow in RV-focused A4C: early-diastolic E and atrial A; E/A = E / A.`

#### `e_e_prime_rv` — RU: E/e' ПЖ / EN: RV E/e'
- Раздел: `right_ventricle / rv_diastolic` · unit: — / —
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — E (трикуспидальный PW) / e′ (TDI латерального кольца).
- how_to.ru:
  - `E — PW трикуспидального притока, e′ — TDI латерального трикуспидального кольца (RV-focused А4С); E/e′ = E / e′.`
- how_to.en:
  - `E — tricuspid inflow PW, e′ — TDI at the lateral tricuspid annulus (RV-focused A4C); E/e′ = E / e′.`

#### `spap` — RU: Систолическое давление в ЛА (sPAP) / EN: sPAP
- Раздел: `right_ventricle / pulmonary_pressure` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — Бернулли по ТР + RAP (RAP — см. `rap`/`ivc_diameter`).
- how_to.ru:
  - `sPAP = 4×TRVmax² + RAP (TRVmax — CW ТР в RV-focused А4С, RAP — по НПВ); усреднение за 3–5 циклов.`
- how_to.en:
  - `sPAP = 4×TRVmax² + RAP (TRVmax — CW TR in RV-focused A4C, RAP — from IVC); average 3–5 beats.`

#### `mpap` — RU: Среднее давление в ЛА (mPAP) / EN: mPAP
- Раздел: `right_ventricle / pulmonary_pressure` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** по формуле (ASE 2025: mPAP = ⅓PASP+⅔PAEDP). Source — см. A14.
- how_to.ru:
  - `mPAP = 1/3×sPAP + 2/3×PAEDP (PAEDP — по CW ЛР, см. dpap); оценка, не замена катетеризации.`
- how_to.en:
  - `mPAP = 1/3×sPAP + 2/3×PAEDP (PAEDP — from CW PR, see dpap); estimate, not a substitute for catheterization.`

#### `dpap` — RU: Конечно-диастолическое давление в ЛА (dPAP) / EN: dPAP
- Раздел: `right_ventricle / pulmonary_pressure` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — PAEDP по раннедиастолической ЛР + RAP. Source — см. A14.
- how_to.ru:
  - `PAEDP = 4×PRV² + RAP (PRV — раннедиастолическая скорость ЛР по CW, RAP — по НПВ).`
- how_to.en:
  - `PAEDP = 4×PRV² + RAP (PRV — early-diastolic PR velocity by CW, RAP — from IVC).`

#### `pvr` — RU: Лёгочное сосудистое сопротивление (PVR) / EN: PVR
- Раздел: `right_ventricle / pulmonary_pressure` · unit: ед. Вуда / Wood units
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — обе: только ориентир. См. A25.
- how_to.ru:
  - `PVR = (mPAP − PAWP)/CO (PAWP — оценка по E/e′, CO — по ВТЛЖ); только ориентир, референс — катетеризация.`
- how_to.en:
  - `PVR = (mPAP − PAWP)/CO (PAWP — estimated from E/e′, CO — from LVOT); approximate only, catheterization is the reference.`

#### `tr_vmax_ph` — RU: Максимальная скорость ТР / EN: TR Vmax
- Раздел: `right_ventricle / pulmonary_hypertension_prob` · unit: м/с / m/s
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** по технике (CW ТР); алгоритмы вероятности — см. D11. Дубликат `tr_vmax`, см. A20.
- how_to.ru:
  - `Как у TR Vmax (CW ТР в RV-focused А4С, выравнивание струи); см. также tr_vmax.`
- how_to.en:
  - `As for TR Vmax (CW TR in RV-focused A4C, jet alignment); see also tr_vmax.`

#### `paat` — RU: Время ускорения ПА (PAAT) / EN: PAAT
- Раздел: `right_ventricle / pulmonary_hypertension_prob` · unit: мс / ms
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** по технике (PW в ПЖОТ, PSAX). Source — см. A14.
- how_to.ru:
  - `PW в ПЖОТ (PSAX): время от начала систолического потока до пика (AccT/PAAT).`
- how_to.en:
  - `PW in the RVOT (PSAX): time from systolic flow onset to peak (AccT/PAAT).`

#### `pa_ao_ratio` — RU: Отношение ПА/Ао / EN: PA/Ao ratio
- Раздел: `right_ventricle / pulmonary_hypertension_prob` · unit: — / —
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — PSAX, I–I, конец диастоли. Source — см. A14.
- how_to.ru:
  - `PSAX, I–I, конец диастоли: диаметр лёгочного ствола / диаметр аорты (PA/Ao).`
- how_to.en:
  - `PSAX, I–I, end-diastole: pulmonary trunk diameter / aortic diameter (PA/Ao).`

#### `rv_lv_ratio` — RU: Отношение ПЖ/ЛЖ (базальное) / EN: RV/LV ratio (basal)
- Раздел: `right_ventricle / pulmonary_hypertension_prob` · unit: — / —
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — RV-focused A4C, конец диастоли. Source — см. A14.
- how_to.ru:
  - `RV-focused А4С, конец диастоли: базальный диаметр ПЖ / базальный диаметр ЛЖ.`
- how_to.en:
  - `RV-focused A4C, end-diastole: RV basal diameter / LV basal diameter.`

#### `pr_early_velocity` — RU: Раннедиастолическая скорость ЛР / EN: PR early velocity
- Раздел: `right_ventricle / pulmonary_hypertension_prob` · unit: м/с / m/s
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — CW ЛР, ранняя диастола (для PAEDP). Source — см. A14.
- how_to.ru:
  - `CW ЛР: раннедиастолическая скорость (для PAEDP = 4×PRV² + RAP, см. dpap).`
- how_to.en:
  - `CW PR: early-diastolic velocity (for PAEDP = 4×PRV² + RAP, see dpap).`

### 4.4 Правое предсердие (`right_atrium`)

#### `ra_area` — RU: Площадь правого предсердия / EN: RA Area
- Раздел: `right_atrium / ra_dimensions` · unit: см² / cm²
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **расхождение (D5)** — ASE абсолютная площадь vs BSE индексированная RAAi.
- how_to.ru:
  - `А4С, конец диастоли: планиметрия площади ПП.`
  - `ASE — абсолютная площадь; BSE — индексированная RAAi = площадь / BSA.`
- how_to.en:
  - `A4C, end-diastole: RA area planimetry.`
  - `ASE — absolute area; BSE — indexed RAAi = area / BSA.`

#### `ra_volume` — RU: Объём правого предсердия (RAV) / EN: RAV
- Раздел: `right_atrium / ra_dimensions` · unit: мл / mL
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **расхождение (D5)** — ASE single-plane MOD; BSE — RAAi (не RAV).
- how_to.ru:
  - `А4С, single-plane MOD (диски), конец диастоли: объём ПП.`
  - `ASE — RAV/RAVi (single-plane MOD); BSE — не RAV, а RAAi (см. ra_area).`
- how_to.en:
  - `A4C single-plane MOD (discs), end-diastole: RA volume.`
  - `ASE — RAV/RAVi (single-plane MOD); BSE — not RAV but RAAi (see ra_area).`

#### `ra_vol_index` — RU: Индекс объёма правого предсердия (RAVi) / EN: RAVi
- Раздел: `right_atrium / ra_dimensions` · unit: мл/м² / mL/m²
- Full: RU — · EN `Right Atrial Volume Index` · Source сейчас: `Референсные пределы RAVi по данным эхоКГ-оценки лёгочной гипертензии (СОП BJCardio; RAVi >34 муж. / >27 жен. — патология). Альтернативы — Lang 2015 (25±7/21±6), ASE 2025 (<30, метод дисков)`
- ASE vs BSE: **расхождение (D5)** — ASE RAVi single-plane MOD vs BSE RAAi. Source — см. A10.
- how_to.ru:
  - `Как у RAV (А4С, single-plane MOD, конец диастоли); RAVi = объём / BSA.`
  - `ASE — RAVi (single-plane MOD); BSE — RAAi (индексированная площадь, см. ra_area).`
- how_to.en:
  - `As for RAV (A4C single-plane MOD, end-diastole); RAVi = volume / BSA.`
  - `ASE — RAVi (single-plane MOD); BSE — RAAi (indexed area, see ra_area).`

#### `ra_lax` — RU: Длина ПП (ПЗК) / EN: RA Length (SAG)
- Раздел: `right_atrium / ra_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** (обе — вспомогательно к площади/объёму). Full — см. A21.
- how_to.ru:
  - `Конец диастоли: продольная длина ПП (сагиттальная плоскость); вспомогательно к площади/объёму.`
- how_to.en:
  - `End-diastole: RA longitudinal length (sagittal plane); adjunct to area/volume.`

#### `ra_sax` — RU: Ширина ПП (КЖК) / EN: RA Width (CLS)
- Раздел: `right_atrium / ra_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** (обе — вспомогательно к площади/объёму). Full — см. A21.
- how_to.ru:
  - `Конец диастоли: поперечная ширина ПП (коронарная плоскость); вспомогательно к площади/объёму.`
- how_to.en:
  - `End-diastole: RA transverse width (coronal plane); adjunct to area/volume.`

#### `rap` — RU: Давление в правом предсердии (RAP) / EN: RAP
- Раздел: `right_atrium / ra_pressure` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — по НПВ (диаметр + коллапс на вдохе).
- how_to.ru:
  - `По НПВ (см. ivc_diameter): диаметр + коллапс на вдохе (sniff) → категория RAP (3/8/15/20 мм рт. ст.).`
- how_to.en:
  - `From IVC (see ivc_diameter): diameter + sniff collapsibility → RAP category (3/8/15/20 mmHg).`

#### `ivc_diameter` — RU: Диаметр НПВ / EN: IVC Diameter
- Раздел: `right_atrium / ra_pressure` · unit: мм / mm
- Full: — · Source сейчас: `2025, ASE, Guidelines for the Echocardiographic Assessment of the Right Heart in Adults and Special Considerations in Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — субкостально, 1–2 см от ПП.
- how_to.ru:
  - `Субкостально, 1–2 см от ПП, конец выдоха: диаметр НПВ + коллапс на вдохе (sniff) для RAP.`
- how_to.en:
  - `Subcostal, 1–2 cm from the RA, end-expiration: IVC diameter + sniff collapsibility for RAP.`

### 4.5 Митральный клапан (`mitral_valve`)

#### `mr_eroa_primary` — RU: EROA / EN: EROA
- Раздел: `mitral_valve / primary_mr` · unit: см² / cm²
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PISA (ASE 2017 vs BSE MV 2021, техника одна).
- how_to.ru:
  - `PISA: CW МР (Vmax) + цветной PISA (радиус r, Va); EROA = 2πr²×Va/Vmax.`
- how_to.en:
  - `PISA: CW MR (Vmax) + color PISA (radius r, Va); EROA = 2πr²×Va/Vmax.`

#### `mr_rvol_primary` — RU: RVol / EN: RVol
- Раздел: `mitral_valve / primary_mr` · unit: мл / mL
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PISA-объём или объёмный метод.
- how_to.ru:
  - `RVol = EROA × VTI струи МР (PISA) или объёмно (УО ЛЖ − УО аорты).`
- how_to.en:
  - `RVol = EROA × MR jet VTI (PISA) or volumetric (LV SV − aortic SV).`

#### `mr_vc_primary` — RU: VC / EN: VC
- Раздел: `mitral_valve / primary_mr` · unit: мм / mm
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PLAX/A4C zoom, узкая шейка.
- how_to.ru:
  - `PLAX/A4C, zoom: минимальная ширина струи (vena contracta) у клапана, перпендикулярно потоку.`
- how_to.en:
  - `PLAX/A4C zoom: narrowest jet width (vena contracta) at the valve, perpendicular to flow.`

#### `mr_rf_primary` — RU: RF / EN: RF
- Раздел: `mitral_valve / primary_mr` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — RVol / общий УО ЛЖ.
- how_to.ru:
  - `RF = RVol / общий УО ЛЖ ×100% (общий УО — по ВТЛЖ + RVol).`
- how_to.en:
  - `RF = RVol / total LV SV ×100% (total SV — from LVOT + RVol).`

#### `mr_eroa_secondary` — RU: EROA / EN: EROA
- Раздел: `mitral_valve / secondary_mr` · unit: см² / cm²
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** по технике (PISA); пороги вторичной МР ниже — в `gradations`. Source — см. A11.
- how_to.ru:
  - `Как у первичной МР (PISA: CW МР + цветной PISA; EROA = 2πr²×Va/Vmax); техника та же, пороги — см. gradations.`
- how_to.en:
  - `As for primary MR (PISA: CW MR + color PISA; EROA = 2πr²×Va/Vmax); same technique, thresholds — see gradations.`

#### `mr_rvol_secondary` — RU: RVol / EN: RVol
- Раздел: `mitral_valve / secondary_mr` · unit: мл / mL
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — как у первичной.
- how_to.ru:
  - `Как у первичной МР (RVol = EROA × VTI или объёмно УО ЛЖ − УО аорты).`
- how_to.en:
  - `As for primary MR (RVol = EROA × VTI or volumetric LV SV − aortic SV).`

#### `mr_rf_secondary` — RU: RF / EN: RF
- Раздел: `mitral_valve / secondary_mr` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — как у первичной.
- how_to.ru:
  - `Как у первичной МР (RF = RVol / общий УО ЛЖ ×100%).`
- how_to.en:
  - `As for primary MR (RF = RVol / total LV SV ×100%).`

#### `ms_area` — RU: Площадь МК / EN: MV Area
- Раздел: `mitral_valve / mitral_stenosis` · unit: см² / cm²
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — 2D-планиметрия на кончиках створок (ASE 2009/Rheumatic 2023 vs BSE MV 2021). Source — см. A13.
- how_to.ru:
  - `2D-планиметрия в PSAX на уровне кончиков створок (zoom, максимальное открытие, конец диастоли); 3D MPR — при возможности.`
- how_to.en:
  - `2D planimetry in PSAX at leaflet tips (zoom, maximal opening, end-diastole); 3D MPR if available.`

#### `ms_mg` — RU: Средний градиент / EN: Mean Gradient
- Раздел: `mitral_valve / mitral_stenosis` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — CW, трассировка огибающей. Source — см. A13.
- how_to.ru:
  - `CW митрального стеноза: трассировка огибающей, средний градиент; усреднение за 3–5 циклов (при ФП — больше).`
- how_to.en:
  - `CW mitral stenosis: envelope tracing, mean gradient; average 3–5 beats (more in AF).`

#### `ms_pht` — RU: Полураспад PHT / EN: PHT Half-time
- Раздел: `mitral_valve / mitral_stenosis` · unit: мс / ms
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — PHT из CW; площадь = 220/PHT (дополнительно). Source — см. A13.
- how_to.ru:
  - `CW митрального стеноза: PHT по наклону огибающей; площадь = 220/PHT (дополнительно к планиметрии).`
- how_to.en:
  - `CW mitral stenosis: PHT from envelope slope; area = 220/PHT (adjunct to planimetry).`

### 4.6 Аортальный клапан (`aortic_valve`)

#### `as_vmax` — RU: Vmax / EN: Vmax
- Раздел: `aortic_valve / aortic_stenosis` · unit: м/с / m/s
- Full: — · Source сейчас: `Bonita Anderson, Echo Reference Values, March 2017`
- ASE vs BSE: **совпадает** — мультиоконный CW (ASE 2017 vs BSE AS 2021). Source — см. A4.
- how_to.ru:
  - `CW в нескольких окнах (верхушечное, супрастернальное, правое парастернальное), выравнивание струи, пиковая скорость Vmax.`
- how_to.en:
  - `CW in multiple windows (apical, suprasternal, right parasternal), jet alignment, peak velocity Vmax.`

#### `as_mg_aha` — RU: Средний градиент (AHA/ACC) / EN: Mean Gradient (AHA/ACC)
- Раздел: `aortic_valve / aortic_stenosis` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `Bonita Anderson, Echo Reference Values, March 2017`
- ASE vs BSE: **совпадает** по технике; пороги AHA (20/40) vs ESC (30/50) — в `gradations`, см. A4.
- how_to.ru:
  - `CW аортального стеноза: трассировка огибающей, средний градиент; усреднение за 3–5 циклов; см. также as_mg_esc.`
- how_to.en:
  - `CW aortic stenosis: envelope tracing, mean gradient; average 3–5 beats; see also as_mg_esc.`

#### `as_mg_esc` — RU: Средний градиент (ESC) / EN: Mean Gradient (ESC)
- Раздел: `aortic_valve / aortic_stenosis` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `Bonita Anderson, Echo Reference Values, March 2017`
- ASE vs BSE: **совпадает** по технике; пороги ESC — в `gradations`, см. A4.
- how_to.ru:
  - `Как у as_mg_aha (CW, трассировка огибающей, средний градиент); техника та же, пороги — см. gradations.`
- how_to.en:
  - `As for as_mg_aha (CW, envelope tracing, mean gradient); same technique, thresholds — see gradations.`

#### `as_ava` — RU: AVA / EN: AVA
- Раздел: `aortic_valve / aortic_stenosis` · unit: см² / cm²
- Full: — · Source сейчас: `Bonita Anderson, Echo Reference Values, March 2017`
- ASE vs BSE: **расхождение (D4)** — уровень диаметра ВТЛЖ. Source — см. A4.
- how_to.ru:
  - `Continuity: AVA = (площадь ВТЛЖ × VTI ВТЛЖ) / VTI АК (PW ВТЛЖ + CW АК).`
  - `Диаметр ВТЛЖ: ASE — кольцо или 3–10 мм субвальвулярно; BSE — вставка створок / hinge points (zoomed PLAX, середина систолы, I–I).`
- how_to.en:
  - `Continuity: AVA = (LVOT area × LVOT VTI) / AV VTI (PW LVOT + CW AV).`
  - `LVOT diameter: ASE — annulus or 3–10 mm subvalvular; BSE — cusp insertion / hinge points (zoomed PLAX, mid-systole, I–I).`

#### `as_ava_indexed` — RU: AVA Indexed / EN: AVA Indexed
- Раздел: `aortic_valve / aortic_stenosis` · unit: см²/м² / cm²/m²
- Full: — · Source сейчас: `Bonita Anderson, Echo Reference Values, March 2017`
- ASE vs BSE: **расхождение (D4)** — как у `as_ava` (уровень ВТЛЖ). Source — см. A4.
- how_to.ru:
  - `Как у AVA (continuity); AVAi = AVA / BSA; см. также as_ava.`
  - `Диаметр ВТЛЖ: ASE — кольцо/3–10 мм субвальвулярно; BSE — hinge points (zoomed PLAX, I–I).`
- how_to.en:
  - `As for AVA (continuity); AVAi = AVA / BSA; see also as_ava.`
  - `LVOT diameter: ASE — annulus/3–10 mm subvalvular; BSE — hinge points (zoomed PLAX, I–I).`

#### `as_dsi` — RU: DSI / EN: DSI
- Раздел: `aortic_valve / aortic_stenosis` · unit: — / —
- Full: — · Source сейчас: `Bonita Anderson, Echo Reference Values, March 2017`
- ASE vs BSE: **расхождение (D4)** — как у `as_ava` (уровень ВТЛЖ). Source — см. A4.
- how_to.ru:
  - `Безразмерный: DSI = AVA / площадь ВТЛЖ (= VTI ВТЛЖ / VTI АК); см. также as_ava.`
  - `Диаметр ВТЛЖ: ASE — кольцо/3–10 мм субвальвулярно; BSE — hinge points (zoomed PLAX, I–I).`
- how_to.en:
  - `Dimensionless: DSI = AVA / LVOT area (= LVOT VTI / AV VTI); see also as_ava.`
  - `LVOT diameter: ASE — annulus/3–10 mm subvalvular; BSE — hinge points (zoomed PLAX, I–I).`

#### `ar_eroa` — RU: EROA / EN: EROA
- Раздел: `aortic_valve / aortic_regurgitation` · unit: см² / cm²
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PISA (ASE 2017 vs BSE AR 2025).
- how_to.ru:
  - `PISA: CW АР (Vmax) + цветной PISA (PLAX/PSAX, радиус r, Va); EROA = 2πr²×Va/Vmax.`
- how_to.en:
  - `PISA: CW AR (Vmax) + color PISA (PLAX/PSAX, radius r, Va); EROA = 2πr²×Va/Vmax.`

#### `ar_rvol` — RU: RVol / EN: RVol
- Раздел: `aortic_valve / aortic_regurgitation` · unit: мл / mL
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PISA-объём или объёмный метод.
- how_to.ru:
  - `RVol = EROA × VTI струи АР (PISA) или объёмно (УО ЛЖ − УО аорты).`
- how_to.en:
  - `RVol = EROA × AR jet VTI (PISA) or volumetric (LV SV − aortic SV).`

#### `ar_vc` — RU: VC / EN: VC
- Раздел: `aortic_valve / aortic_regurgitation` · unit: мм / mm
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PLAX zoom. Дубликат `ar_vena_contracta_width`, см. A20.
- how_to.ru:
  - `PLAX, zoom: минимальная ширина струи (vena contracta) у АК, перпендикулярно потоку; см. также ar_vena_contracta_width.`
- how_to.en:
  - `PLAX zoom: narrowest jet width (vena contracta) at the AV, perpendicular to flow; see also ar_vena_contracta_width.`

#### `ar_rf` — RU: RF / EN: RF
- Раздел: `aortic_valve / aortic_regurgitation` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — RVol / общий УО ЛЖ.
- how_to.ru:
  - `RF = RVol / общий УО ЛЖ ×100% (общий УО — по ВТЛЖ + RVol).`
- how_to.en:
  - `RF = RVol / total LV SV ×100% (total SV — from LVOT + RVol).`

#### `ar_vena_contracta_width` — RU: Ширина vena contracta / EN: Vena Contracta Width
- Раздел: `aortic_valve / aortic_regurgitation` · unit: мм / mm
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PLAX zoom. Дубликат `ar_vc`, см. A20.
- how_to.ru:
  - `Как у VC (PLAX zoom, минимальная ширина струи у АК); см. также ar_vc.`
- how_to.en:
  - `As for VC (PLAX zoom, narrowest jet width at the AV); see also ar_vc.`

#### `ar_jet_csa_lvot` — RU: Площадь струи / площадь ЛЖОТ (%) / EN: Jet area / LVOT area (%)
- Раздел: `aortic_valve / aortic_regurgitation` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — цветной допплер, вспомогательно.
- how_to.ru:
  - `PLAX, цветной допплер: площадь струи АР / площадь ВТЛЖ ×100% (вспомогательно).`
- how_to.en:
  - `PLAX color Doppler: AR jet area / LVOT area ×100% (adjunct).`

#### `ar_jet_width_lvot` — RU: Ширина струи / ширина ЛЖОТ (%) / EN: Jet width / LVOT width (%)
- Раздел: `aortic_valve / aortic_regurgitation` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — цветной допплер, вспомогательно.
- how_to.ru:
  - `PLAX, цветной допплер: ширина струи АР / ширина ВТЛЖ ×100% (вспомогательно).`
- how_to.en:
  - `PLAX color Doppler: AR jet width / LVOT width ×100% (adjunct).`

#### `ar_pht` — RU: Полураспад давления (PHT) / EN: PHT
- Раздел: `aortic_valve / aortic_regurgitation` · unit: мс / ms
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PHT из CW (с оговоркой КДД/комплаенс).
- how_to.ru:
  - `CW АР: PHT по наклону огибающей; интерпретация с учётом КДД и комплаенса ЛЖ.`
- how_to.en:
  - `CW AR: PHT from envelope slope; interpret with LVEDP and compliance in mind.`

#### `ar_edv_reversal` — RU: Скорость диастолического обратного потока (нисходящая аорта) / EN: Diastolic flow reversal velocity (descending aorta)
- Раздел: `aortic_valve / aortic_regurgitation` · unit: см/с / cm/s
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — PW в нисходящей аорте. Source — см. A12.
- how_to.ru:
  - `PW в нисходящей аорте (супрастернально): голодиастолический реверс, пиковая скорость.`
- how_to.en:
  - `PW in the descending aorta (suprasternal): holodiastolic reversal, peak velocity.`

### 4.7 Трикуспидальный клапан (`tricuspid_valve`)

#### `tr_eroa` — RU: EROA / EN: EROA
- Раздел: `tricuspid_valve / tricuspid_regurgitation` · unit: см² / cm²
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PISA в RV-focused A4C (ASE 2017 vs BSE TV 2020).
- how_to.ru:
  - `PISA в RV-focused А4С: CW ТР (Vmax) + цветной PISA (радиус r, Va); EROA = 2πr²×Va/Vmax.`
- how_to.en:
  - `PISA in RV-focused A4C: CW TR (Vmax) + color PISA (radius r, Va); EROA = 2πr²×Va/Vmax.`

#### `tr_rvol` — RU: RVol / EN: RVol
- Раздел: `tricuspid_valve / tricuspid_regurgitation` · unit: мл / mL
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PISA-объём или объёмный метод.
- how_to.ru:
  - `RVol = EROA × VTI струи ТР (PISA) или объёмно (УО ПЖ − УО аорты).`
- how_to.en:
  - `RVol = EROA × TR jet VTI (PISA) or volumetric (RV SV − aortic SV).`

#### `tr_vc` — RU: VC / EN: VC
- Раздел: `tricuspid_valve / tricuspid_regurgitation` · unit: мм / mm
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — RV-focused A4C zoom.
- how_to.ru:
  - `RV-focused А4С, zoom: минимальная ширина струи (vena contracta) у ТК, перпендикулярно потоку.`
- how_to.en:
  - `RV-focused A4C zoom: narrowest jet width (vena contracta) at the TV, perpendicular to flow.`

#### `ts_area` — RU: Площадь ТК / EN: TV Area
- Раздел: `tricuspid_valve / tricuspid_stenosis` · unit: см² / cm²
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — 2D-планиметрия ТК. Source — см. A13.
- how_to.ru:
  - `2D-планиметрия ТК в А4С (zoom, максимальное открытие, конец диастоли); дополнительно — CW средний градиент и PHT.`
- how_to.en:
  - `2D TV planimetry in A4C (zoom, maximal opening, end-diastole); plus CW mean gradient and PHT.`

#### `ts_mg` — RU: Средний градиент / EN: Mean Gradient
- Раздел: `tricuspid_valve / tricuspid_stenosis` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — CW, трассировка огибающей. Source — см. A13.
- how_to.ru:
  - `CW трикуспидального стеноза: трассировка огибающей, средний градиент; усреднение за 3–5 циклов.`
- how_to.en:
  - `CW tricuspid stenosis: envelope tracing, mean gradient; average 3–5 beats.`

#### `ts_pht` — RU: Полураспад PHT / EN: PHT Half-time
- Раздел: `tricuspid_valve / tricuspid_stenosis` · unit: мс / ms
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — PHT из CW. Source — см. A13.
- how_to.ru:
  - `CW трикуспидального стеноза: PHT по наклону огибающей (дополнительно к планиметрии и градиенту).`
- how_to.en:
  - `CW tricuspid stenosis: PHT from envelope slope (adjunct to planimetry and gradient).`

### 4.8 Лёгочный клапан (`pulmonary_valve`)

#### `pr_jet_width` — RU: Ширина струи (% кольца ЛА) / EN: Jet width (% of PA annulus)
- Раздел: `pulmonary_valve / pulmonary_regurgitation` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PSAX, цветной допплер (ASE 2017 vs BSE TV & PV 2020).
- how_to.ru:
  - `PSAX, цветной допплер: ширина струи ЛР / ширина кольца ЛА ×100%.`
- how_to.en:
  - `PSAX color Doppler: PR jet width / PA annulus width ×100%.`

#### `pr_rf` — RU: Регургитационная фракция (RF) / EN: RF
- Раздел: `pulmonary_valve / pulmonary_regurgitation` · unit: % / %
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — RVol / общий УО ПЖ (объёмно).
- how_to.ru:
  - `RF = RVol / общий УО ПЖ ×100% (объёмно: УО ПЖОТ − УО ВТЛЖ).`
- how_to.en:
  - `RF = RVol / total RV SV ×100% (volumetric: RVOT SV − LVOT SV).`

#### `pr_pht` — RU: Полураспад (PHT) / EN: PHT
- Раздел: `pulmonary_valve / pulmonary_regurgitation` · unit: мс / ms
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — PHT из CW ЛР.
- how_to.ru:
  - `CW ЛР: PHT по наклону огибающей.`
- how_to.en:
  - `CW PR: PHT from envelope slope.`

#### `pr_index` — RU: PR-индекс / EN: PR Index
- Раздел: `pulmonary_valve / pulmonary_regurgitation` · unit: — / —
- Full: — · Source сейчас: `2017, ASE/SCMR, Recommendations for the Noninvasive Evaluation of Native Valvular Regurgitation`
- ASE vs BSE: **совпадает** — производный CW-индекс ЛР (формула — см. ASE 2017; требует подтверждения рецензента, REF-1).
- how_to.ru:
  - `CW ЛР: производный PR-индекс (раннедиастолическая скорость и PHT; формула — ASE 2017).`
- how_to.en:
  - `CW PR: derived PR index (early-diastolic velocity and PHT; formula — ASE 2017).`

#### `ps_vmax` — RU: Vmax / EN: Vmax
- Раздел: `pulmonary_valve / pulmonary_stenosis` · unit: м/с / m/s
- Full: — · Source сейчас: `2021, ESC/EACTS, 2021 ESC/EACTS Guidelines for the Management of Valvular Heart Disease`
- ASE vs BSE: **совпадает** — CW в PSAX. Source — см. A13.
- how_to.ru:
  - `CW лёгочного стеноза в PSAX: выравнивание струи, пиковая скорость Vmax.`
- how_to.en:
  - `CW pulmonary stenosis in PSAX: jet alignment, peak velocity Vmax.`

#### `pa_diameter` — RU: Диаметр лёгочного ствола / EN: Pulmonary Trunk Diameter
- Раздел: `pulmonary_valve / pulmonary_trunk` · unit: мм / mm
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — PSAX, I–I, конец диастоли (BSE подчёркивает PSAX). Source — см. A14.
- how_to.ru:
  - `PSAX, I–I, конец диастоли: диаметр лёгочного ствола.`
- how_to.en:
  - `PSAX, I–I, end-diastole: pulmonary trunk diameter.`

#### `pa_rvot` — RU: Диаметр ПЖОТ / EN: RVOT Diameter
- Раздел: `pulmonary_valve / pulmonary_trunk` · unit: мм / mm
- Full: — · Source сейчас: `2022, ESC/ERS, 2022 ESC/ERS Guidelines for the Diagnosis and Treatment of Pulmonary Hypertension`
- ASE vs BSE: **совпадает** — PSAX (RVOT1) + PLAX (RVOT2), I–I, конец диастоли. Source — см. A14.
- how_to.ru:
  - `PSAX (RVOT1) и PLAX (RVOT2), I–I, конец диастоли: диаметр ПЖОТ.`
- how_to.en:
  - `PSAX (RVOT1) and PLAX (RVOT2), I–I, end-diastole: RVOT diameter.`

### 4.9 Аорта (`aorta`)

#### `asc_aorta` — RU: Синусы / EN: Sinuses
- Раздел: `aorta / aortic_dimensions` · unit: мм / mm
- Full: RU `Восходящая аорта (анулярный уровень)` · EN `Ascending Aorta (Annular Level)`
- Source сейчас: `2022, ACC/AHA, 2022 ACC/AHA Guideline for the Diagnosis and Management of Aortic Disease`
- ASE vs BSE: **расхождение (D1)** — ASE L–L/BSA vs BSE I–I/рост. Имена/full — см. A2.
- how_to.ru:
  - `PLAX, zoom, конец диастоли: корень аорты на уровне синусов Вальсальвы (SoV).`
  - `ASE — L–L (leading-to-leading), индекс к BSA; BSE — I–I (inner-to-inner), индекс к росту.`
- how_to.en:
  - `PLAX zoom, end-diastole: aortic root at the sinuses of Valsalva (SoV).`
  - `ASE — L–L (leading-to-leading), indexed to BSA; BSE — I–I (inner-to-inner), indexed to height.`

#### `sinotubular` — RU: Синотубулярное соединение / EN: Sinotubular Junction
- Раздел: `aorta / aortic_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2022, ACC/AHA, 2022 ACC/AHA Guideline for the Diagnosis and Management of Aortic Disease`
- ASE vs BSE: **расхождение (D1)** — ASE L–L/BSA vs BSE I–I/рост.
- how_to.ru:
  - `PLAX, zoom, конец диастоли: синотубулярное соединение (STJ).`
  - `ASE — L–L, индекс к BSA; BSE — I–I, индекс к росту.`
- how_to.en:
  - `PLAX zoom, end-diastole: sinotubular junction (STJ).`
  - `ASE — L–L, indexed to BSA; BSE — I–I, indexed to height.`

#### `ascending_aorta` — RU: Восходящая аорта / EN: Ascending Aorta
- Раздел: `aorta / aortic_dimensions` · unit: мм / mm
- Full: RU `Восходящая аорта (на уровне лёгочной артерии)` · EN `Ascending Aorta (Pulmonary Artery Level)`
- Source сейчас: `2022, ACC/AHA, 2022 ACC/AHA Guideline for the Diagnosis and Management of Aortic Disease`
- ASE vs BSE: **расхождение (D1)** — ASE L–L/BSA vs BSE I–I/рост. Full — см. A3.
- how_to.ru:
  - `PLAX, zoom, конец диастоли: тубулярная часть восходящей аорты (уровень ЛА).`
  - `ASE — L–L, индекс к BSA; BSE — I–I, индекс к росту.`
- how_to.en:
  - `PLAX zoom, end-diastole: tubular ascending aorta (PA level).`
  - `ASE — L–L, indexed to BSA; BSE — I–I, indexed to height.`

#### `aortic_arch` — RU: Дуга аорты / EN: Aortic Arch
- Раздел: `aorta / aortic_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2022, ACC/AHA, 2022 ACC/AHA Guideline for the Diagnosis and Management of Aortic Disease`
- ASE vs BSE: **совпадает** — супрастернально, I–I.
- how_to.ru:
  - `Супрастернально, продольная ось дуги, I–I, конец диастоли: диаметр дуги аорты.`
- how_to.en:
  - `Suprasternal long-axis arch view, I–I, end-diastole: aortic arch diameter.`

#### `descending_aorta` — RU: Нисходящая аорта / EN: Descending Aorta
- Раздел: `aorta / aortic_dimensions` · unit: мм / mm
- Full: RU `Нисходящая аорта (грудная)` · EN `Descending Aorta (Thoracic)`
- Source сейчас: `2022, ACC/AHA, 2022 ACC/AHA Guideline for the Diagnosis and Management of Aortic Disease`
- ASE vs BSE: **совпадает** — супрастернально/субкостально, I–I. Source — см. A22.
- how_to.ru:
  - `Супрастернально/субкостально, I–I, конец диастоли: диаметр грудной нисходящей аорты.`
- how_to.en:
  - `Suprasternal/subcostal, I–I, end-diastole: thoracic descending aortic diameter.`

#### `abdominal_aorta` — RU: Брюшная аорта / EN: Abdominal Aorta
- Раздел: `aorta / aortic_dimensions` · unit: мм / mm
- Full: — · Source сейчас: `2022, ACC/AHA, 2022 ACC/AHA Guideline for the Diagnosis and Management of Aortic Disease`
- ASE vs BSE: **совпадает** — субкостально, I–I. Source — см. A22.
- how_to.ru:
  - `Субкостально, I–I, конец диастоли: диаметр брюшной аорты.`
- how_to.en:
  - `Subcostal, I–I, end-diastole: abdominal aortic diameter.`

### 4.10 Протезы клапанов (`prosthetic_valves`)

#### `mv_prosth_gradient_mean` — RU: Средний градиент / EN: Mean Gradient
- Раздел: `prosthetic_valves / mitral_position` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2023, ASE, Guidelines for the Evaluation of Prosthetic Valve Function with Cardiovascular Imaging`
- ASE vs BSE: **совпадает** — CW протеза МК (ASE 2024 vs BSE Replacement 2019). Source — см. A15.
- how_to.ru:
  - `CW протеза МК: трассировка огибающей, средний градиент; усреднение за 3–5 циклов.`
- how_to.en:
  - `CW prosthetic MV: envelope tracing, mean gradient; average 3–5 beats.`

#### `mv_prosth_pht` — RU: Полураспад PHT / EN: PHT Half-time
- Раздел: `prosthetic_valves / mitral_position` · unit: мс / ms
- Full: — · Source сейчас: `2023, ASE, Guidelines for the Evaluation of Prosthetic Valve Function with Cardiovascular Imaging`
- ASE vs BSE: **совпадает** — PHT из CW протеза МК. Source — см. A15.
- how_to.ru:
  - `CW протеза МК: PHT по наклону огибающей (с учётом комплаенса ЛП/ЛЖ).`
- how_to.en:
  - `CW prosthetic MV: PHT from envelope slope (with LA/LV compliance in mind).`

#### `mv_prosth_regurg` — RU: Парапротезная регургитация / EN: Paravalvular Regurgitation
- Раздел: `prosthetic_valves / mitral_position` · unit: — / —
- Full: — · Source сейчас: `2023, ASE, Guidelines for the Evaluation of Prosthetic Valve Function with Cardiovascular Imaging`
- ASE vs BSE: **совпадает** — мультпараметрически (цвет + CW). Source — см. A15.
- how_to.ru:
  - `Мультпараметрически: цветной допплер (струя, vena contracta) + CW; степень парапротезной регургитации.`
- how_to.en:
  - `Multiparametric: color Doppler (jet, vena contracta) + CW; paravalvular regurgitation grade.`

#### `av_prosth_gradient_mean` — RU: Средний градиент / EN: Mean Gradient
- Раздел: `prosthetic_valves / aortic_position` · unit: мм рт. ст. / mmHg
- Full: — · Source сейчас: `2023, ASE, Guidelines for the Evaluation of Prosthetic Valve Function with Cardiovascular Imaging`
- ASE vs BSE: **совпадает** — CW протеза АК. Source — см. A15.
- how_to.ru:
  - `CW протеза АК в нескольких окнах: трассировка огибающей, средний градиент; усреднение за 3–5 циклов.`
- how_to.en:
  - `CW prosthetic AV in multiple windows: envelope tracing, mean gradient; average 3–5 beats.`

#### `av_prosth_dvi` — RU: Doppler Velocity Index (DVI) / EN: Doppler Velocity Index (DVI)
- Раздел: `prosthetic_valves / aortic_position` · unit: — / —
- Full: — · Source сейчас: `2023, ASE, Guidelines for the Evaluation of Prosthetic Valve Function with Cardiovascular Imaging`
- ASE vs BSE: **расхождение (D4)** — уровень диаметра ВТЛЖ (для VTI ВТЛЖ окно PW то же). Source — см. A15.
- how_to.ru:
  - `Безразмерный: DVI = VTI ВТЛЖ / VTI протеза АК (PW ВТЛЖ + CW протеза).`
  - `PW-окно ВТЛЖ: ASE — кольцо/3–10 мм субвальвулярно; BSE — hinge points (zoomed PLAX, I–I).`
- how_to.en:
  - `Dimensionless: DVI = LVOT VTI / prosthetic AV VTI (PW LVOT + CW prosthesis).`
  - `LVOT PW window: ASE — annulus/3–10 mm subvalvular; BSE — hinge points (zoomed PLAX, I–I).`

#### `av_prosth_regurg` — RU: Парапротезная регургитация / EN: Paravalvular Regurgitation
- Раздел: `prosthetic_valves / aortic_position` · unit: — / —
- Full: — · Source сейчас: `2023, ASE, Guidelines for the Evaluation of Prosthetic Valve Function with Cardiovascular Imaging`
- ASE vs BSE: **совпадает** — мультпараметрически (цвет + CW). Source — см. A15.
- how_to.ru:
  - `Мультпараметрически: цветной допплер (струя, vena contracta) + CW; степень парапротезной регургитации.`
- how_to.en:
  - `Multiparametric: color Doppler (jet, vena contracta) + CW; paravalvular regurgitation grade.`

### 4.11 Прочее (`other`)

#### `nc_c_ratio` — RU: Отношение некомпактного/компактного слоя (NC/C) / EN: NC/C ratio
- Раздел: `other / lv_noncompaction` · unit: — / —
- Full: — · Source сейчас: `2001, Jenni et al., Echocardiographic and Pathoanatomical Characteristics of Isolated Left Ventricular Non-Compaction`
- ASE vs BSE: **совпадает** — критерии Jenni (BSE HCM 2021 сохраняет их в контексте ГКМП).
- how_to.ru:
  - `PSAX, конец диастоли: NC/C = некомпактный / компактный слой (исключая папиллярные мышцы); >2 — по Jenni.`
- how_to.en:
  - `PSAX, end-diastole: NC/C = non-compacted / compacted layer (excluding papillary muscles); >2 by Jenni.`

#### `nc_trabeculations` — RU: Число трабекул / EN: Number of Trabeculations
- Раздел: `other / lv_noncompaction` · unit: — / —
- Full: — · Source сейчас: `2001, Jenni et al., Echocardiographic and Pathoanatomical Characteristics of Isolated Left Ventricular Non-Compaction`
- ASE vs BSE: **совпадает** — подсчёт трабекул (Stöllberger: >3 в одной плоскости).
- how_to.ru:
  - `Число трабекул в одной плоскости (PSAX/A4C); >3 — патология (Stöllberger).`
- how_to.en:
  - `Trabeculation count in one plane (PSAX/A4C); >3 is pathological (Stöllberger).`

#### `qp_qs` — RU: Qp:Qs / EN: Qp:Qs
- Раздел: `other / shunts` · unit: '' / —
- Full: RU `Отношение лёгочного и системного кровотока` · EN `Pulmonary-to-systemic flow ratio`
- Source сейчас: `2018, AHA/ACC, Guideline for the Management of Adults With Congenital Heart Disease`
- ASE vs BSE: **совпадает** по формуле (ASE ASD/PFO 2015 vs BSE ACHD 2022). Source — см. A16.
- how_to.ru:
  - `Допплер: Qp:Qs = (площадь ПЖОТ × VTI ПЖОТ) / (площадь ВТЛЖ × VTI ВТЛЖ) (PW ПЖОТ + PW ВТЛЖ, диаметры I–I).`
- how_to.en:
  - `Doppler: Qp:Qs = (RVOT area × RVOT VTI) / (LVOT area × LVOT VTI) (PW RVOT + PW LVOT, I–I diameters).`

#### `heart_rate` — RU: — (отсутствует в RU-YAML) / EN: Heart Rate
- Раздел: `other / general` (только EN-YAML) · unit: — / bpm
- Full: — · Source сейчас (EN): `2015, ASE/EACVI, Recommendations for Cardiac Chamber Quantification by Echocardiography in Adults`
- ASE vs BSE: **совпадает** — ЧСС по ЭКГ (не эхо-измерение). RU-запись и source — см. A17.
- how_to.ru:
  - `ЧСС — по ЭКГ (не эхо-измерение); эхо-параметры усредняются за 3–5 циклов (при ФП — больше).`
- how_to.en:
  - `Heart rate — from ECG (not an echo measurement); echo parameters are averaged over 3–5 beats (more in AF).`

## 5. Контроль полноты

- RU-YAML: **123/123** параметров из 11 ЭхоКГ-топиков покрыты выше (30 ЛЖ + 7 ЛП + 26 ПЖ + 7 ПП + 10 МК + 15 АК + 6 ТК + 7 ЛК + 6 аорта + 6 протезы + 3 прочее).
- EN-YAML: **124/124** (те же 123 + EN-only `heart_rate`).
- Каждый параметр: `id`, раздел, имена RU/EN (+ `full_name`/`unit` где есть), текущий `source`, строка `ASE vs BSE`, `how_to.ru` + `how_to.en`.
- Применено в обоих YAML и коде: **124/124** параметров в RU и EN (`how_to.ru` + `how_to.en` и правки A1–A25, валидация по `references_schema.json` пройдена) + §3.2 п. 3 (`measurement_results_formatter.py`: `rv.fac` → `param_id="fac_rv"` и unit-тест).

*Конец документа.*





