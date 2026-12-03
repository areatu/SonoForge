# Model goes to data: validating SonoForge inside your hospital

> **Data intake is deliberately not built yet.** SonoForge does not accept clinical datasets from outside. This
> "model goes to data" route (variant B) is what we are interested in now. You run SonoForge on your own workstation,
> the clips never leave your hospital, and you send back a few small files with **aggregate numbers only**.
>
> If you want to take part, open a Discussion titled **"Variant B: <institution type, vendor>"**. We'll agree on the
> details before you start.

## What can be validated this way

| Tool | What you need besides the DICOMs | Status |
|---|---|---|
| **Auto-EF** (biplane Simpson from A4C + A2C) | Your echocardiographer's EF for each study: one number per study | ready |
| **Auto-view** (A4C / A2C / A3C / PLAX / PSAX) | A view label for each clip: one word per clip, filled into a prepared table | ready |
| Auto-segmentation of LA / RV contours | Expert contours drawn on chosen frames. This is a lot of work per clip | later (#418, #691) |

**Not covered.** This route is validation only. Your clips are **not used for training**. Training on local data and
publishing only the weights is a separate future step (#699). The same holds for donated clips: raw clips stay private
and only model weights are published.

## Why this route

- **Your data stays with you.** Echo clips are personal data. Hospitals usually can't hand them out, and the project
  doesn't want to hold other people's patient data. So the model goes to the data instead.
- **What the project learns.** How auto-EF and auto-view behave on scanners, populations and acquisition protocols it
  doesn't have.
- **What you get.** An independent research comparison of SonoForge against your own echocardiographers, on your own
  data, with an exact record of which software and models produced it.

This is **research only**. A good result is not clinical validation, and every report says so (`research_only: true`).

## What you need

| | |
|---|---|
| Computer | Windows 10/11, Linux or macOS, inside your hospital network. A CPU is enough; no GPU needed. 8 GB RAM, ~5 GB free disk. |
| Software | Git, Python 3.11 and [`uv`](https://docs.astral.sh/uv/). The research commands live in the source tree and are deliberately not in the release builds. |
| Data | Echo studies exported as DICOM, **one folder per study**. 30+ studies give useful numbers; below 3 pairs the tools refuse to report. |
| Permission | Whatever your institution requires for a **local, retrospective, non-interventional** computation that leaves the building only as aggregates. Usually this is a data-protection officer or an ethics-committee sign-off. |

Nothing needs to be de-identified for this route, because no clip leaves your machine.

## Step by step

### 1. Install

```bash
git clone https://github.com/areatu/SonoForge.git
cd SonoForge
uv sync --extra dev
```

### 2. Arrange the studies

Put each study in its own folder and name the folder with **your own pseudonymous key**. Never use a name, a patient
ID or a date:

```text
D:\echo_export\
    study_001\   (any files and sub-folders the scanner wrote)
    study_002\
    study_003\
```

Keep the key ↔ patient list inside the hospital. Nobody else ever needs it.

### 3. Run SonoForge over the folder

```bash
uv run python -m echo_personal_tool.application.model_to_data run --dicom-dir D:\echo_export --output-dir D:\sonoforge_run --download-models
```

`--download-models` downloads the pinned model archive (~300 MB, checked by SHA-256) and is needed only the first time.
The run writes four files:

| File | Contents | Send? |
|---|---|---|
| `measured.json` | `{"study_001": 58.4, "study_002": null, …}`: auto-EF per study; `null` = the quality gate rejected the study | no, it stays with you as input to step 5 |
| `views.json` | the predicted view and confidence for every 2D clip, keyed `study_001/1`, `study_001/2`, … | no, input to step 6 |
| `run_summary.json` | counts only: studies, clips, rejections and their reasons, skipped files, predicted-view distribution, model ids and hashes, SonoForge version | **yes** |
| `clip_index.local.csv` | which clip number is which file, plus an empty `view` column for step 6 | **never**: it contains file names |

### 4. Fill in the reference table (auto-EF)

`reference.csv` holds your echocardiographers' EF, one row per study. The keys must match the folder names:

```csv
File,EF
study_001,62
study_002,35
study_003,48
```

### 5. Compute the auto-EF agreement

```bash
uv run python -m echo_personal_tool.application.ef_validation --reference reference.csv --measured D:\sonoforge_run\measured.json --source-label "Echo lab, biplane Simpson, 2 readers" --output auto_ef_manifest.json --shareable-copy auto_ef_manifest.shareable.json
```

The manifest contains:

- `n` paired studies and the number of `rejected` studies;
- MAE, bias, Bland–Altman limits of agreement, Pearson r;
- sensitivity/specificity for "EF < 40 %" (change it with `--threshold`).

The `.shareable` copy replaces local file paths with `"redacted"` and keeps their SHA-256, so the result can still be
checked against exactly the same input files later.

### 6. (Optional) Compute the auto-view agreement

Open `clip_index.local.csv` in Excel or LibreOffice. Look at each clip in your viewer and type its view (`A4C`, `A2C`,
`A3C`, `PLAX`, `PSAX`; other views as you name them) into the `view` column. Leave a row empty to skip that clip.
Save the file as `view_labels.csv`, then run:

```bash
uv run python -m echo_personal_tool.application.model_to_data evaluate-views --predicted D:\sonoforge_run\views.json --reference view_labels.csv --output view_manifest.json
```

`view_manifest.json` contains:

- top-1 accuracy;
- precision/recall per view;
- the confusion matrix;
- how many clips the classifier refused to name (`UNKNOWN`).

It contains no clip keys.

### 7. Check, then send

Open every file you are about to send in a text editor and read it. It must contain only numbers, view names and
model names. Send:

- `run_summary.json`
- `auto_ef_manifest.shareable.json`
- `view_manifest.json` (if you did step 6)

Add a few sentences about what the files can't say:

- vendor and model, and the software version if known;
- which views were acquired;
- how the reference EF was measured (method, number of readers);
- the inclusion criteria;
- how many studies you left out before running, and why.

**Where to send.** You can attach the files to your "Variant B" Discussion, because they contain only aggregates. If
your institution prefers to stay anonymous, write in the Discussion first and we'll agree on a private channel; the
result can then be published as "a hospital in <country>, <vendor>".

With your consent, the aggregates are added to the research section of the docs with the attribution you choose.
They are never presented as a clinical claim. The protocol they feed into is tracked in #418.

## What this route is not

- **Not data intake.** No clip, frame or contour leaves your hospital. SonoForge has no upload feature.
- **Not clinical validation.** It is single-site, retrospective and small. Every report is stamped research-only.
- **Not training.** Nothing learns from your clips.
