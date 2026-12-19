<div align="center">

# SonoForge

### Open-Source Desktop Echocardiography Analysis Platform

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License GPL-3.0](https://img.shields.io/badge/License-GPL%203.0-green?style=for-the-badge)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/areatu/SonoForge/ci.yml?style=for-the-badge&label=CI)](https://github.com/areatu/SonoForge/actions)
[![Release](https://img.shields.io/github/v/release/areatu/SonoForge?style=for-the-badge&color=blue)](https://github.com/areatu/SonoForge/releases)
[![Coverage Status](https://img.shields.io/badge/Coverage-Coveralls-yellow?style=for-the-badge&logo=coveralls&logoColor=white)](https://coveralls.io/github/areatu/SonoForge?branch=main)
[![DOI](https://zenodo.org/badge/1262306651.svg)](https://doi.org/10.5281/zenodo.21463212)

---

**SonoForge** is a free, open-source desktop application for **echocardiography analysis**, **DICOM viewing**, **cardiac measurements**, and **clinical reporting**. Built for cardiologists, sonographers, and researchers who need a powerful, offline-capable tool with reference material based on **ASE (American Society of Echocardiography) guidelines**.

For demonstrations away from the workstation, a lightweight portable edition —
**[SonoForge Presenter](build/presenter/README.md)** — runs directly from a USB stick:
a single file, no installation, all measurement tools and PACS connectivity on board.

[Русская версия](README_RU.md)

[English user help](docs/HELP_EN.md) · [Technical help (EN)](docs/TECHNICAL_HELP_EN.md) · [Техническая справка (RU)](docs/TECHNICAL_HELP_RU.md)

[Feature tour](https://areatu.github.io/SonoForge/tour.html) — workspace, contours and measurements

</div>

---

## What's new in 0.4.3

- Compact start page: choose a source (folder or server, drag-and-drop kept), recent folders one click away; workspace panels stay hidden until a study is opened. Waiting indicators cover decode, study loading and heavy dialogs (the splash screen remains a proposal, not shipped).
- Load from Server searches your local study comments as well as patient names (full or partial words, refetched by Study UID), and comments save only on explicit Save. The misleading server-side "completed" label is gone — the right-hand mark still means measurements exist.
- Frame export can optionally burn calipers, contours and overlay text into DICOM/MP4 frames (off by default; the de-identification mask goes on after), and a PS3.15 "for dataset transfer" export profile is available.
- Manual carotid IMT calipers (right/left CCA) stay in the Precerebral tools; the semi-automatic on-frame IMT editor is not on the 0.4.3 release surface (see below).
- Abdomen profile gains spleen length/width with AIUM 2021 references; the study reads "Abdominal ultrasound", not kidney. Doppler tools are grouped by parameter (MV/AV, TV/PV); the RU «Расчёты» tab is now «Калькуляторы».
- Saved measurements are encrypted at rest by default (AES-256-GCM); ONNX integrity now covers external weights, and quality reports show boundary error in mm next to Dice. SAX is merged into PSAX and TEE retired from Auto-view.
- Experimental research surfaces stay hidden on the 0.4.3 release surface, as in 0.4.2: myocardial deformation tracking (with myocardial work and stress echo), the semi-automatic on-frame IMT editor, and the paediatric/fetal echo profiles with Z-scores are not shown in the interface — the deformation section no longer appears behind its Settings toggle either. The CT/MR stack viewer remains available unless `SONOFORGE_ENABLE_CTMR=0`. Visibility is not clinical validation.
- Release checksums are GPG-signed (required): verify `SHA256SUMS.asc` against the fingerprint published in [`KEYS`](KEYS) and [docs/security/code-signing.md](docs/security/code-signing.md).

## Highlights in 0.4.0

- Study profiles for echocardiography, vascular, abdominal/kidney and thyroid ultrasound, with profile-specific tools and reports.
- Configurable report templates, report formats, hidden values and conclusion phrases; export to PDF, CSV and JSON.
- Customizable classic, mirrored and filmstrip layouts, tool panels, favorites and guided protocols; multiple studies in tabs.
- Freehand or landmark LV and atrial contours, paired ED/ES workflows, Doppler tracing and vascular stenosis tools.
- English, classic layout and freehand LV/atrial tracing are defaults for new settings. Frame masking is enabled by default, but is not guaranteed to remove all identifying information: inspect images before sharing.

## Main application

![SonoForge main window](docs/images/release-0.4/lv-simpson.png)

> Screenshots show the current workspace; see the [feature tour](https://areatu.github.io/SonoForge/tour.html) for details.

---

## SonoForge Presenter — DICOM as a presentation

![SonoForge Presenter](assets/presenter.png)


A portable SonoForge edition for lectures and case review: **the audience sees a clean
full-screen echo while you keep the full measuring workstation on your laptop** — like a
PowerPoint slide show, but with live DICOM.

1. **Your workstation, their clean screen.** The audience display shows only the image,
   full screen — you keep every tool.
2. **Everything mirrors live** — point-by-point and freehand contours, node edits, calipers,
   Doppler/VTI, vessel PSV/EDV, the results overlay. Every change appears instantly.
3. **Presenter extras** — audience-display picker, laser pointer, and a projector visual
   preset (thick lines, large labels).
4. **Runs from a USB stick** — one file, no installation, no admin rights, no AI models;
   Windows and Linux.

Press `F10` → present. Download `SonoForgePresenter-<version>.exe` (Windows) or
`SonoForge-Presenter-<version>-x86_64.AppImage` (Linux) from
[Releases](https://github.com/areatu/SonoForge/releases); details in
[build/presenter/README.md](build/presenter/README.md).

---

Release notes: [0.4.3](docs/release/0.4.3-release-notes.md).

## Installation

<details open>
<summary><strong>Linux (.deb) — Recommended</strong></summary>

1. Open [Releases](https://github.com/areatu/SonoForge/releases) and download the versioned package `sonoforge_<version>_amd64.deb`.
2. In the directory containing the downloaded file, install and run it:

```bash
sudo apt install ./sonoforge_*.deb
sonoforge
```

The first launch creates a per-user virtual environment and installs the Python dependencies. The launcher offers to download the AI segmentation models; if you decline there, the application may also show its setup dialog, where you can skip the download and continue with the non-AI tools. Automatic segmentation remains unavailable until the models are installed. The data directory follows `XDG_DATA_HOME` (by default `~/.local/share/sonoforge`).

</details>

<details>
<summary><strong>Windows (installer; portable .exe also available)</strong></summary>

1. From [Releases](https://github.com/areatu/SonoForge/releases/latest), download **`SonoForge-Setup-<version>-x64.exe`** and run it.
2. Choose **for me** (the default; no elevation/UAC required) or **for all users** (requires administrator privileges). Setup creates Start Menu and Desktop shortcuts; you can launch SonoForge from either.
3. On first launch, SonoForge offers to download the AI segmentation models. You can skip the download and continue without automatic AI segmentation.

To uninstall, open Windows **Settings → Apps → Installed apps** (called **Apps & features** on Windows 10) and select SonoForge, or use Control Panel's **Programs and Features**. The uninstaller removes the application and shortcuts but keeps `%LOCALAPPDATA%\SonoForge` by default. Select **Also remove SonoForge user data** in the uninstaller only if you also want to delete that account's models, cache, logs, and settings.

> **Requires:** Windows 10/11 (64-bit). Setup and portable builds are not Authenticode-signed, so Windows SmartScreen may show *"Windows protected your PC"* / **Unknown publisher** on first run — choose **More info → Run anyway**. Full-profile binaries carry build-provenance attestations and are listed in `SHA256SUMS`; Presenter binaries use `SHA256SUMS-presenter.txt`; see [Verifying a download](docs/security/code-signing.md#3-verifying-a-download) for both checks.

The application dependencies are bundled; Python and a virtual environment are not installed. Prefer a no-install run? Download **`SonoForge-<version>-portable.exe`** from the same release page. It creates no shortcuts; application data still uses the current Windows account's application-data directory.

</details>

<details>
<summary><strong>macOS (.dmg, Apple Silicon)</strong></summary>

1. Download **`SonoForge-<version>-macos-arm64.dmg`** from [Releases](https://github.com/areatu/SonoForge/releases/latest). All release binaries carry the version in their names; [`latest.json`](https://github.com/areatu/SonoForge/releases/latest/download/latest.json) is the permanent link to the newest build set — a small manifest with versioned download URLs, sizes and SHA-256 checksums.
2. Open the disk image and drag `SonoForge.app` to Applications.
3. Launch `SonoForge.app` from Applications.

> **Requires:** macOS 12.0+ on Apple Silicon (arm64). An Intel build is not currently published.
>
> **Not signed with an Apple Developer ID and not notarized** — signing requires a paid Apple Developer Program membership. Gatekeeper will report that *"Apple cannot check it for malicious software"*. Open it via **System Settings → Privacy & Security → Open Anyway**, or clear the quarantine attribute once:
>
> ```bash
> xattr -dr com.apple.quarantine /Applications/SonoForge.app
> ```
>
> The `.dmg` is attested and listed in `SHA256SUMS`; see [Verifying a download](docs/security/code-signing.md#3-verifying-a-download).

Application dependencies are bundled; Python and a virtual environment are not installed. On first launch, SonoForge offers to download the AI segmentation models. You can skip the download and continue without automatic AI segmentation.

</details>

<details>
<summary><strong>Portable USB Stick — SonoForge Presenter</strong></summary>

A lightweight edition for demonstrations on other people's computers: a **single file**
run directly from the USB stick — no installation and no admin rights required. It is
not a zero-footprint mode: one-file extraction uses OS temporary storage, while settings,
secrets, cache, fonts, and application logs are stored on the stick. See
[SECURITY.md](SECURITY.md) for the data inventory.

1. Download `SonoForgePresenter-<version>.exe` (Windows) or `SonoForge-Presenter-<version>-x86_64.AppImage` (Linux) from [Releases](https://github.com/areatu/SonoForge/releases). The Presenter builds are attached to the main release and listed in the same [`latest.json`](https://github.com/areatu/SonoForge/releases/latest/download/latest.json) manifest
2. Copy the file to the USB stick
3. Double-click to run

Settings, PACS profiles, encrypted password tokens, the DICOM cache, and application
logs live next to the executable (on the stick). One-file extraction also uses the OS
temporary directory. The cache may contain PHI and is not encrypted: new writes are
capped at 20 GiB per running app process. It is cleared on normal exit by default and
pruned at startup when sessions are older than 7 days. The user can retain it between
runs in Settings. All measurement tools and PACS connectivity are included; AI (ONNX)
segmentation and the Reference Constructor UI are not part of this edition. Details:
[build/presenter/README.md](build/presenter/README.md).

</details>

<details>
<summary><strong>From Source (Development)</strong></summary>

```bash
git clone https://github.com/areatu/SonoForge.git
cd SonoForge

# With uv (recommended)
uv sync --extra dev
uv run sonoforge

# Or pip
pip install -e ".[dev]"
python -m echo_personal_tool
```

</details>

---

## Features

SonoForge provides a comprehensive set of tools for **echocardiographic assessment**, from basic measurements to advanced AI-powered analysis.

### Cardiac Measurements

- **LV contour input** — Choose three landmarks (septal annulus, lateral annulus, apex) or a freehand trace in Settings → Measurement → Manual LV contour. Freehand strokes skip magnetic snap and optical correction. See the [feature tour](https://areatu.github.io/SonoForge/tour.html)

| Category | Measurements | Description |
|----------|--------------|-------------|
| **Linear (M-Mode/B-Mode)** | LVEDD, LVESD, IVSd, IVSs, LVPWd, LVPWs, TAPSE, RVOT, LA diameter | Standard ASE linear measurements with real-time caliper labels |
| **Volumetric (Simpson Biplane)** | EDV, ESV, LVEF, LAVi, RAVi | Biplane Simpson's method with open-arc mitral annulus tracking |
| **M-Mode** | Posterior wall thickness, LV dimensions, fractional shortening | Time-depth measurements with scan line overlay |
| **RV Function** | FAC (Fractional Area Change), TAPSE, RV S' | Right ventricular assessment |
| **LV Mass** | LVM, LVMI (indexed to BSA), RWT (Relative Wall Thickness) | Geometric and anatomical LV mass calculations |
| **Body Surface Area** | DuBois formula, indexed measurements | Automatic BSA indexing for all volume measurements |
| **ECG-Based HR** | Heart rate from ECG waveform | Automatic ED/ES detection from ECG R-peaks |

### Doppler and Vascular Measurements

- **PSV/EDV Peak Measurement** — Manual peaks on spectral Doppler with automatic RI and S/D indices
- **Doppler-Zone Caliper** — Inside the calibrated Doppler ROI the generic caliper measures Δt (ms) and the velocity amplitude (cm/s or m/s) instead of a distance (e.g. AcT RVOT); outside the ROI it measures distance again
- **Continuous Caliper** — While armed, every click pair commits one measurement (Dist1, Dist2, …) and starts the next one, like on a scanner; results stay scoped to the file they were taken on
- **Vessel Stenosis** — By diameter (%D) and by area (%S) with guided multi-step workflows
- **Cycle Averaging Without ECG** — PSV/EDV averaged over automatically detected cardiac cycles, with manual cycle selection
- **Auto VTI** — Two-click region selection with direction detection, velocity spike filtering, and VTI trace extraction
- **Study-Wide Measurements** — Cross-file persistence within a study (E peak on one file + e' peaks on TDI file -> mean E/e' in the overlay)
- **Tools Grouped by Parameter** — MV/AV and TV/PV tools are ordered by parameter (manual VTI, auto VTI traces, Vmax, others)
- **IMT Calipers** — Right/left common-carotid IMT is measured with the manual distance calipers in the Precerebral section, and the results go to the vascular report section as ordinary measurements. The semi-automatic on-frame IMT editor (rotatable ROI, explicit Accept with clip/frame provenance) is research code that stays hidden on the 0.4.3 release surface

### Doppler Auto-Calibration

- **Velocity Scale Detection** — Automatic calibration from ruler ticks with grid-line fallback
- **Sweep Speed Calibration** — Samsung RS85 tick detector for time-axis calibration (linear tick-spacing model)
- **Evidence-Fusion Baseline** — Multi-method baseline detection (visual line, DICOM tag, intensity) for Samsung and GE systems
- **Manual 2-Click Wizard** — Calibration wizard with snapping to detected ticks; auto-detection never overrides manual calibration

### AI-Powered Segmentation

SonoForge integrates **ONNX Runtime** for real-time cardiac structure segmentation:

- **LV Auto Segmentation** — Automatic left ventricle contouring in A4C view using EchoNet-Dynamic deep learning model (press `I`)
- **LA Segmentation** — Left atrium cavity segmentation in end-systolic frames
- **LA AI Assist** — AI-assisted LA contour refinement with optical flow boundary detection
- **Mitral Annulus Detection** — AI-assisted landmark detection for mitral valve annulus
- **Temporal Fusion** — Multi-frame temporal consistency using N+/-2 neighbor voting for stable contour propagation
- **Active Contour Refinement** — Edge-snapping and gradient-based contour refinement (press `R`)
- **Open-Arc Simpson** — Manual contour initialization with mitral annulus points and apex
- **Model Integrity and Honest Quality** — SHA-256 verification covers the ONNX graph and its external weights file (`.onnx.data`), and the input/output contract is checked against the model manifest. Benchmark reports show Dice next to boundary error in mm, expert-contour EF agreement, and an explicit limitations list derived from the data itself
- **Confirmed Contours, Three Sinks** — One confirmation can write separately to the Training archive, Auto-view and the Gold dataset (opt-in per sink). View classes: SAX is merged into PSAX, TEE is retired from Auto-view. A headless "model to data" run validates auto-EF/auto-view on site and exports aggregates only

> Part of the full profile; not included in the portable **SonoForge Presenter** build.

### DICOM Integration and PACS Connectivity

Full DICOM connectivity for seamless integration with hospital information systems:

| Protocol | Operations | Description |
|----------|------------|-------------|
| **DICOMweb (WADO-RS)** | QIDO-RS, WADO-RS, STOW-RS | HTTP-based DICOM access (default) |
| **DIMSE (C-FIND)** | Study/Series/Instance search | Query PACS for patient studies |
| **DIMSE (C-GET)** | Single instance retrieval | Download DICOM objects via DIMSE |
| **DIMSE (C-MOVE)** | Bulk series retrieval | Move DICOM objects to embedded Storage SCP |
| **DIMSE (C-STORE)** | DICOM upload | Send local DICOM files to PACS |
| **TLS** | Encrypted associations | Secure DIMSE communication with certificate validation |

**Supported PACS:** Orthanc, DCM4CHEE, Conquest, and any DICOMweb/DIMSE compliant server.

- **Search by Local Comments** — The server loader matches full or partial words against patient names and your local study comments, refetching comment matches by Study UID. Comments are saved by an explicit Save button only
- **Frame Export Options** — Optionally burn calipers, contours and overlay text into DICOM/MP4 exported frames (off by default; the de-identification mask is applied after), choose measurements/overlay per saved frame, or use the PS3.15 de-identified "for dataset transfer" profile

### Clinical Reporting and Export

- **Study Summary** — Comprehensive report with all measurements, calculations, and indexed values
- **PDF Export** — Clinical-grade PDF reports with patient information, measurements, and reference ranges
- **ASE Reference Norms** — Built-in reference tables for adult echocardiography (age/sex-specific)
- **Structured Reports** — planned; DICOM SR export is not implemented in this release
- **De-identified DICOM Export** — Save to a folder after a confirmation on a real frame; MP4 export masks burned-in patient data the same way the viewer does
- **Constructor** — Custom reference browser editor with Excel import, PDF/HTML export

### Reference Constructor

SonoForge includes a **built-in Reference Constructor** that lets you build and maintain your own library of clinical reference materials directly within the application.

**What you can add:**
- ASE guideline tables (normal values by age, sex, BSA)
- Your own measurement nomograms and scoring systems
- Protocol checklists and reporting templates
- PDF documents, images, and structured data

**How it works:**
- **Import** — Add references from Excel (.xlsx), YAML, or built-in ASE tables
- **Edit** — Modify values, add new parameters, customize ranges inline
- **Organize** — Group references by category (LV, RV, Valves, Pediatrics, etc.)
- **Export** — Share your reference library as PDF or HTML for colleagues

**Web-Based Reference Viewer:**
The structured reference browser opens as a fast web view (QWebEngine) with automatic fallback to a native Qt widget:
- **Instant Search** — Search across all topics, pathologies, and parameters, plus age-based filtering
- **Inline Editing** — Edit values directly in tables; changes are saved back to YAML
- **Image Lightbox** — Full-size image viewing with keyboard navigation
- **Full-Name Tooltips** — Hover any parameter to see its complete descriptive name
- **Theme Sync** — Four CSS themes synchronized with the application dark/light theme

**Expanded Reference Library:**
Beyond adult echocardiography, the built-in handbook now covers vascular ultrasound, thyroid, kidney, abdominal aorta, and lymph node parameters — including regurgitant fraction for MR/AR, pulmonary hypertension echo signs, 3D LVEF/SVi norms, and severity gradations (AS/AR/TR/PR).

> Part of the full profile; not included in the portable **SonoForge Presenter** build.

### User Interface and Experience

- **VS Code Dark Theme** — Default clinical-friendly color scheme optimized for long reading sessions; light and system themes also available
- **Dual Viewer** — Side-by-side comparison of different phases or modalities
- **Gallery** — Thumbnail-based study/series navigation
- **Cine Playback** — Smooth DICOM cine loop with variable speed control
- **Window/Level** — Interactive image contrast/brightness adjustment
- **Crosshair** — Spatial reference across synchronized views
- **Keyboard Shortcuts** — Full keyboard navigation for efficient workflow
- **Internationalization (i18n)** — English and Russian language support with live switching; English is the default language
- **Micro-Animations** — Accordion chevrons, panel slides, tab crossfades, button feedback, and skeleton placeholders
- **Smart Result Overlays** — Re-measuring the same parameter updates the existing value instead of duplicating it
- **Configurable Layout** — Gallery position (left/right), status bar visibility, activity bar mode, dual viewer
- **Study Tabs** — Each study opens in its own tab (click or `Ctrl+Tab`); switching keeps the session's measurements. Tabs are on by default and can be turned off in Settings → Interface
- **Compact Start Page** — A source picker before the first study: open a folder or load from a server (drag-and-drop kept), recent folders one click away; workspace panels stay hidden until a study is opened, without changing saved preferences
- **Recent Folders and Places** — The Open Folder dialog remembers recent folders and lists known system locations
- **Tool Panel Customization** — Settings → Tools: add your own sections, reorder sections with ↑/↓, show or hide tools
- **Interface Scale** — 100–250 % in 25 % steps, or Auto (follow the OS at start-up); returning to Auto no longer sticks for one restart, and a manual `QT_SCALE_FACTOR` is never touched
- **Calculators Tab** — The side-panel Calculators tab computes stroke volume and aortic valve area (continuity), MR/AR by PISA, mitral valve area, pulmonary pressures and Qp:Qs, Teichholz volumes/EF and dP/dt; results land in the report Calculations group, always for verification (RUO)
- **Waiting Indicators** — Decode, study loading and heavy-dialog preparation show honest busy feedback with no fake percentages; the optional splash screen remains a proposal and is not part of the launch
- **Study Profiles and Research Tools** — Echo, vascular, abdomen (with spleen length/width and AIUM references), kidney and thyroid profiles. The paediatric/fetal echo profiles and the myocardial deformation-tracking section are not shown on the 0.4.3 release surface. Experimental surfaces are research tools, not clinical validation

### Performance and Reliability

- **Smooth Playback** — Forward-arc frame cache eviction eliminates frame skips on large RGB cines; short cines are fully preloaded for seamless looping
- **Non-Blocking PACS** — Asynchronous study/series queries with retries and exponential backoff; cancellable download timeouts (60 s)
- **Server Browser Filters** — Filter studies by date (1/3/30 days) with correct chronological sorting
- **Window/Level Cache** — Cached LUT transforms skip redundant frame re-uploads for responsive contrast adjustment
- **Shared DICOM Sessions** — One warm DICOM session per file across workers reduces memory overhead

### SonoForge Presenter (Portable Edition)

A **lite build profile** of the same codebase for USB-stick demonstrations — not a
fork: feature flags plus PyInstaller excludes, the main profile is untouched.

| | Full SonoForge | SonoForge Presenter |
|---|---|---|
| Distribution | Linux `.deb`; Windows installer `SonoForge-Setup-<version>-x64.exe` (plus portable `SonoForge-<version>-portable.exe`); macOS Apple Silicon `SonoForge-<version>-macos-arm64.dmg` | single portable file (`SonoForgePresenter-<version>.exe` / `SonoForge-Presenter-<version>-x86_64.AppImage`) |
| Measurements, Doppler, auto-calibration | yes | yes |
| PACS: DICOMweb + DIMSE (C-FIND/C-GET/C-MOVE/C-STORE, TLS) | yes | yes |
| PDF reports with ASE normative values | yes | yes |
| Recent folders/studies and last-session resume | yes (paths in Full preferences) | **not read, shown, or persisted** |
| Saved measurement store | on by default | same feature, **opt-in**; portable-root only |
| Study tabs | yes | yes |
| Calculator panel | yes | yes |
| Server dialog and load/send actions | yes | yes |
| Second-display Presenter audience view | no | yes |
| AI (ONNX) segmentation | yes | excluded from the build |
| Reference Constructor / web handbook | yes | excluded from the build |
| Settings and secrets | native QSettings + OS keychain by default; `SONOFORGE_PORTABLE=1` moves QSettings and encrypted PACS secrets (`secrets.ini` + `device.key`) to the portable root | portable by default: QSettings INIs and Fernet-encrypted `secrets.ini` on the stick |
| Data written outside the app bundle | per-user platform data directory by default; in portable mode, app settings and managed data stay under the portable root | onefile extraction in OS temp; settings, secrets, DICOM cache, fonts, logs, and opt-in measurements stay on the stick |

Full-profile models, DICOM cache, fonts, and logs use the OS data directory by default: `%LOCALAPPDATA%\SonoForge` on Windows, `$XDG_DATA_HOME/sonoforge` on Linux (default `~/.local/share/sonoforge`), or `~/Library/Application Support/SonoForge` on macOS. Older model/cache/log folders are migrated on first launch when possible. When `SONOFORGE_PORTABLE=1` is set, all application-managed QSettings and data paths—including the optional measurement store—use the portable root; a read-only portable medium never falls back to the host profile.

- **Fast start** — no first-run setup, no model downloads, straight into the viewer
- **Reduced size** — PySide6-Essentials (no QtWebEngine), no onnxruntime/PyMuPDF/openpyxl
- **Adjustable composition** — the module set is a build configuration; AI and handbook
  can be re-added later (see [build/presenter/README.md](build/presenter/README.md))

---

## Quick Start

> Check the installed version anytime: `sonoforge --version` (this checkout: **v0.4.3**; see [Releases](https://github.com/areatu/SonoForge/releases) for published builds).

### 1. Open DICOM Data

- **Local Folder:** File -> Open Folder -> Select directory with DICOM/MP4/JPEG files
- **PACS Server:** File -> Load from Server -> Select Orthanc/DICOMweb server
- **No DICOM at hand?** Download the de-identified [sample files](https://github.com/areatu/SonoForge/releases/tag/sample-data-v1) (Samsung, Philips, GE: apical 4-chamber cines and Doppler; CC BY 4.0) into one folder and open it.

### 2. Navigate Studies

- **Gallery** -> Select series -> Frame opens in main viewer
- **Scroll** through cine frames using mouse wheel or keyboard arrows
- **Play/Pause** with `Space` for automated cine loop
- **Tabs** — Each study opens in its own tab; switch by clicking a tab or with `Ctrl+Tab`

### 3. Perform Measurements

| Tool | Key | Description |
|------|-----|-------------|
| Linear Caliper | `L` | Distance measurement; stays armed for consecutive measurements (Dist1, Dist2, …). Inside the Doppler ROI measures Δt (ms) + velocity (cm/s or m/s) |
| Simpson Biplane | `C` | LV volume measurement (open-arc contour) |
| M-Mode | `M` | M-Mode trace and measurements |

LV contour (`C`) uses the input mode chosen in Settings: landmarks or freehand.

### 4. View Results

- **Results Panel** — All measurements with indexed values (BSA, age/sex-corrected)
- **PDF Export** — Generate clinical report
- **DICOM SR** — planned; not implemented in this release

---

## Documentation

| Document | Description |
|----------|-------------|
| [SECURITY.md](SECURITY.md) | PHI handling, storage lifecycle, data security, model integrity |
| [docs/security/data-inventory.md](docs/security/data-inventory.md) | Data inventory and mapping to selected security expectations |
| [docs/security/code-signing.md](docs/security/code-signing.md) | Release verification (`SHA256SUMS`, `latest.json`, build-provenance attestations), signing status per platform, and the code signing policy |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution guidelines, code style, testing |
| [ROADMAP.md](ROADMAP.md) | Feature status and development roadmap |
| [CHANGELOG.md](CHANGELOG.md) | Changes by release, including the unreleased section |
| [Feature tour (GIFs)](https://areatu.github.io/SonoForge/tour.html) | Recorded interface clips: tabs, LV contours, tool panel, layout, calipers, calculators |
| [docs/superpowers/specs/](docs/superpowers/specs/) | Technical specifications (DICOMweb, M-Mode, etc.) |
| [build/presenter/README.md](build/presenter/README.md) | SonoForge Presenter: portable USB-stick edition — packaging, profile flags, portable storage |

---

## Architecture

SonoForge follows **Clean Architecture** principles with clear separation of concerns:

```
src/echo_personal_tool/
├── domain/              # Business logic (no Qt dependency)
│   ├── models/          # Data models: Contour, Doppler, MMode
│   ├── calculations/    # Cardiac calculations: Simpson, Bernoulli, Teichholz
│   └── services/        # Segmentation, tracking, reference data, gold annotations
├── infrastructure/      # External integrations
│   ├── dicom_*.py       # DICOM reading/writing (pydicom)
│   ├── orthanc_*.py     # DICOMweb client (httpx)
│   ├── dimse_*.py       # DIMSE client (pynetdicom)
│   ├── onnx_engine.py   # ONNX inference engine
│   ├── i18n.py          # Internationalization (ru/en)
│   ├── user_preferences.py  # Persistent user settings (QSettings)
│   ├── server_settings.py   # Server connection management
│   ├── profile.py       # Build profiles (full/presenter), portable storage locations
├── application/         # Orchestration layer
│   ├── app_controller.py # Main application controller
│   ├── frame_cache.py   # Adaptive frame cache with memory budget
│   ├── workers/         # Background workers (decode, load, download, ONNX, etc.)
│   └── services/        # Application services
├── presentation/        # GUI layer (PySide6/Qt)
│   ├── main_window.py   # Main application window with configurable layout
│   ├── viewer_widget.py # DICOM image viewer with overlays
│   ├── doppler_overlay.py # Spectral Doppler tools
│   ├── web_reference/   # Web-based reference viewer (QWebEngineView)
│   └── ...              # 30+ UI components
├── constructor/         # Reference browser editor
└── resources/           # Fonts, icons, ASE reference data
```

**Build profiles.** `infrastructure/profile.py` exposes the active profile
(`SONOFORGE_PROFILE=full|presenter`) as feature flags (`has_ai_segmentation()`,
`has_reference_ui()`, `portable_enabled()`). Presenter is a packaging configuration
of the same source — guarded optional imports plus PyInstaller `excludes` — so the
module composition can be adjusted without deleting code.

---

## Security and Privacy

DICOM data handling depends on how the application is used: local-folder source files are
not copied into the managed cache, but PACS downloads are written to a local DICOM cache
and user-requested exports are written to the selected destination. The app does not
silently upload studies to a vendor cloud or send analytics/telemetry. DICOM protocol
support and clinical measurement references do not by themselves establish a regulatory
status, security certification, or compliance for a particular deployment.

### Security Features and Limitations

- **DICOM File Validation** — Validates file integrity before parsing (magic bytes, size limits)
- **DICOM UID Validation** — Rejects pure-dot UIDs, strings >64 chars, and dot-prefixed/suffixed UIDs per PS3.5 section 6.1
- **Model Integrity** — SHA256 verification for ONNX AI models at load time (graph and external weights file), plus input/output contract checks against the manifest; corrupted or mismatched models are rejected instead of producing measurements
- **Saved measurements** — Local persistence for measurements and height/weight, **on by default in the full build**; opt-in in SonoForge Presenter. Records contain medical data and are **encrypted at rest by default** (AES-256-GCM; key in the OS keychain or, in portable mode, wrapped under the device secret; disabling the toggle decrypts back). They remain until explicitly deleted; DICOM-cache cleanup does not remove them, and the DICOM cache/exports themselves stay unencrypted — enable OS/volume encryption for those. See [SECURITY.md](SECURITY.md) (Z2-M) and [HELP](docs/HELP_EN.md) for recovery, export/import and limitations.
- **Managed PACS Cache** — 20 GiB write-admission limit per running app; an over-limit download is rejected rather than evicting existing sessions (concurrent app instances are not coordinated)
- **Cache Retention** — Cleared on normal exit by default, stale sessions older than 7 days are removed at startup, and Settings can manually clear non-active sessions
- **Cache Protection** — No app-level DICOM encryption; POSIX files use mode `0600` where supported, while Windows inherits folder ACLs. Enable OS/volume encryption for data at rest
- **Network Transport** — DICOMweb does not force HTTPS for remote endpoints; certificate verification defaults on for HTTPS. DIMSE TLS is optional and off by default
- **Diagnostics** — UID truncation and PHI-aware tag filtering are used, but logs are not a complete audit trail and should be reviewed before sharing
- **Portable Encrypted Secrets (Presenter and forced portable mode)** — PACS password tokens are encrypted under the portable root; this does not encrypt the DICOM cache or exports

See [SECURITY.md](SECURITY.md) and the [data inventory](docs/security/data-inventory.md) for detailed data flows, the storage model, and deployment responsibilities.

---

## Contributing

We welcome contributions from the medical imaging and cardiology community! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

### Development Setup

```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
python -m pytest tests/

# Lint
ruff check src tests

# Format
ruff format src tests

# Type-check (domain/application/infrastructure; runs in CI and fails on new errors)
mypy

# Reproduce one cell of the required 3.11-3.13 mypy matrix with uv.lock pins
# (run under the matching interpreter; CI sets it up with actions/setup-python)
bash scripts/typecheck_matrix.sh 3.11   # or 3.12 / 3.13

# Architecture gate: inventory of forbidden cross-layer import directions
python scripts/check_layer_directions.py --list

# Presenter (lite portable profile) — same codebase, reduced dependency set
pip install -e ".[presenter]"
SONOFORGE_PROFILE=presenter python -m echo_personal_tool.__main_presenter__
```

**Tests and coverage:** Automated tests span all layers. The [CI coverage gate](.github/workflows/ci.yml) requires at least 80% combined coverage and 88% for the domain layer.

### Areas for Contribution

- New measurement tools (3D echo, valve quantification, etc.)
- Additional AI models (RV segmentation, valve detection)
- Localization (i18n) for different languages
- Additional reference databases
- Tuning the Presenter profile composition (which optional modules ship in the portable build)
- Bug fixes and performance improvements

---

## Citation

If you use SonoForge in your research or clinical practice, please cite:

```bibtex
@software{areatu2026sonoforge,
  author       = {areatu},
  title        = {SonoForge: Open-Source Desktop Echocardiography Analysis Platform},
  year         = {2026},
  publisher    = {GitHub},
  url          = {https://github.com/areatu/SonoForge},
  license      = {GPL-3.0}
}
```

---

## License

[GPL-3.0](LICENSE) — Free software, open source. You are free to use, modify, and distribute this software.

---

## Disclaimer

This software is intended for research, education, and informational purposes only.
It is NOT intended for clinical diagnosis, treatment decisions, or patient care.
Always consult a qualified healthcare professional for medical decisions.
This software has not been reviewed or approved by the FDA, CE, or any regulatory body.

---

<div align="center">

**Built for cardiologists, sonographers, and researchers**

[Report Bug](https://github.com/areatu/SonoForge/issues) · [Request Feature](https://github.com/areatu/SonoForge/issues) · [Discussions](https://github.com/areatu/SonoForge/discussions)

</div>
