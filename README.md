# PalletLab

**English** | [Русский](README.ru.md)

**Design wooden pallets for equipment, from calculation to CAD documentation.**

[![Latest release](https://img.shields.io/github/v/release/pntech-dev/PalletLab?include_prereleases&label=release)](https://github.com/pntech-dev/PalletLab/releases)
![Platform](https://img.shields.io/badge/platform-Windows-0078D4)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Frontend](https://img.shields.io/badge/React-TypeScript-149ECA?logo=react&logoColor=white)
[![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue.svg)](LICENSE)

PalletLab is a Windows application for calculating multilayer wooden pallets, editing them in 3D, and creating models and drawings in SolidWorks or KOMPAS-3D. Design a pallet manually or build it around the supports of an imported equipment model.

![PalletLab workspace with a 3D pallet and layer editor](frontend/src/assets/screenshots/workspace.jpg)

> The application interface is currently available in Russian. See [Releases](https://github.com/pntech-dev/PalletLab/releases) for available downloads.

## Contents

- [What's new in 0.5.1-beta](#whats-new-in-051-beta)
- [Previously in 0.5.0-beta](#previously-in-050-beta)
- [Features](#features)
- [Installation and updates](#installation-and-updates)
- [Getting started](#getting-started)
- [CAD import and export](#cad-import-and-export)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Development](#development)

## What's new in 0.5.1-beta

Compared with `0.5.0-beta`:

- **Faster large STEP imports:** the importer can skip exceptionally complex faces without surface curves in STEP files of 100 MB or larger, avoiding prolonged geometry processing.
- **Clearer incomplete-model warnings:** omitted face definitions and faces without a display mesh are reported when the model is loaded, including from the cache. Some supports may be unavailable, so check the model before building a pallet.
- **More reliable caching:** incomplete display models retain their warning information. If the source file changes during import, the result is rejected instead of cached. The original STEP file is left unchanged for CAD export.
- **Distribution licensing:** the application is distributed under GPL-3.0-only, with license and third-party notices included in the distribution.

In a test with a 269 MB (256.8 MiB) STEP assembly, the previous import did not finish within 20–30 minutes. The accelerated import completed in approximately **4 minutes 10 seconds**, and reloading the cache took about **2 seconds**. The resulting display mesh contained **5,378,891 triangles** across 165,091 displayed faces; eight complex face definitions were skipped and 20 additional faces could not be meshed. Results depend on the model and computer. Skipped faces can leave gaps or open shells, so check the equipment model, supports and exported CAD files; see [known limitations](docs/KNOWN_LIMITATIONS.en.md).

## Previously in 0.5.0-beta

Compared with `0.4.1-beta`:

- **Redesigned workspace:** a React, TypeScript and Three.js interface hosted in a pywebview desktop application, with updated settings and dialogs.
- **More editing tools:** reorder, duplicate, hide and lock layers; create beam arrays; edit beam sections and distances in 3D; use undo, redo and configurable shortcuts.
- **Native CAD import:** open SolidWorks and KOMPAS-3D parts and assemblies directly, reuse cached geometry and build a pallet from a selected support. STEP import remains available.
- **CAD export and drawings:** choose which parts, assemblies and drawings to create, and configure specifications and technical requirements. Cross-CAD equipment transfer uses a temporary STEP file.
- **Application experience:** a startup screen, guided help, storage and logging settings, improved notifications, an installer and SHA-256-verified updates.
- **Project cleanup:** the legacy desktop interface and its unused files have been removed while the calculation core and CAD integrations remain in use.

## Features

### Calculation and editing

- Calculate pallet dimensions and beam placement using support positions, margins, layer direction and rounding rules.
- Choose standard or custom beam sections, specified as **height × width**, and change the section of selected beams.
- Add, remove and arrange beams in arrays, including extra beams placed beneath selected equipment supports.
- Add, duplicate, reorder, hide and lock layers.
- Undo and redo changes, and save or open `.palletlab.json` projects.

<details>
<summary>View layer editing and beam placement</summary>

![Pallet layer editor](frontend/src/assets/screenshots/layers.jpg)
![Adding a beam with a 3D preview](frontend/src/assets/screenshots/beam-editing.jpg)

</details>

### 3D and model-based design

- Inspect the pallet and equipment in an interactive 3D view with camera presets, fit-to-view, dimensions and visibility controls.
- Build a pallet from a selected flat support face, including an inclined face, and adjust the resulting design.
- Select another support face without choosing the file again.
- Reuse locally cached geometry when the source model is unchanged; source files are checked before the cache is reused.

![Equipment model positioned on a pallet](frontend/src/assets/screenshots/equipment-model.jpg)

### CAD and documentation

- Create pallet parts and assemblies, packaging assemblies containing the equipment, and drawings in SolidWorks or KOMPAS-3D.
- Configure export contents, output folders, CAD templates, drawing specifications and technical requirements.
- Use guided help and tooltips to get started with the editor and model-based design.

<details>
<summary>View the CAD export dialog</summary>

![CAD export options](frontend/src/assets/screenshots/cad-export.jpg)

</details>

## Installation and updates

1. Open [Releases](https://github.com/pntech-dev/PalletLab/releases) and choose an available version.
2. Download `PalletLab-Setup-<version>.exe` and run the installer.
3. Launch PalletLab from the Start menu. The installed application checks for updates and verifies the package checksum before installation.

For a portable installation, extract `PalletLab-<version>-Portable.zip` and run the application. Update the portable version manually by downloading a new archive.

PalletLab runs on **Windows**. Direct import of native CAD files and export to a CAD system require the corresponding SolidWorks or KOMPAS-3D installation and its API. Transferring an equipment model between the two systems for a packaging assembly requires both CAD systems.

## Getting started

The current interface labels are in Russian; their original names are included below to help you find the controls.

### Manual design

1. Create a project and set the beam section, support spacing, margins and layer direction.
2. Review the calculated pallet in 3D. Add layers and beams or change distances and sections as needed.
3. Save the project and choose the desired models and drawings in the export dialog (**«Экспорт»**).

### Design from an equipment model

1. Select **«Построить по модели»** and choose a STEP file or a supported CAD part or assembly.
2. Once the model is loaded, select a flat bottom support face. PalletLab identifies supports in the same plane and builds the pallet.
3. Check the result, adjust the settings or add beams beneath individual supports, then save and export the project.

The cache and logs are stored under `%LOCALAPPDATA%\PalletLab`; storage controls are available in settings. To validate a KOMPAS-3D assembly cache, PalletLab connects to CAD and checks visible components. Save the source documents and fully load their components first.

## CAD import and export

| Source model | Import | Packaging assembly export |
| --- | --- | --- |
| STEP `.step`, `.stp` | Read STEP model | To the selected CAD system |
| SolidWorks `.sldprt`, `.sldasm` | Direct import through SolidWorks | To SolidWorks; via temporary STEP for KOMPAS-3D |
| KOMPAS-3D `.m3d`, `.a3d` | Direct import through KOMPAS-3D | To KOMPAS-3D; via temporary STEP for SolidWorks |

Choose an output folder and the desired files in the export dialog. Part models are required for the pallet assembly. A packaging assembly and its drawing are available when the pallet was built from an equipment model. When a native KOMPAS-3D model is exported to KOMPAS-3D, the packaging assembly references the original file and its components; keep those files and links accessible when moving the result.

Large or complex models can take considerable time to process. Some models may have incomplete geometry, and large STEP assemblies transferred to SolidWorks can have missing components. Check the resulting assemblies and drawings in CAD; see [known limitations](docs/KNOWN_LIMITATIONS.en.md) for details.

## Keyboard shortcuts

Shortcuts are configurable in settings. Defaults include:

| Action | Keys |
| --- | --- |
| Open / save project | `Ctrl+O` / `Ctrl+S` |
| Save as | `Ctrl+Shift+S` |
| Import / export | `Ctrl+I` / `Ctrl+E` |
| Undo / redo | `Ctrl+Z` / `Ctrl+Y` |
| Add beam / beam array | `A` / `M` |
| Delete beam / change section | `D` / `C` |
| Edit distance / add layer | `R` / `L` |
| Fit model / expand viewport | `Q` / `F` |
| Isometric / top / front / side view | `1` / `2` / `3` / `4` |

## Development

### Run from source

Requirements: Windows, Python 3.11 and Node.js 22. In PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

Push-Location frontend
npm ci
npm run build
Pop-Location

$env:PYTHONPATH = "src"
python src\web_main.py
```

If the PowerShell execution policy prevents activation, run `.\.venv\Scripts\python.exe` directly.

### Checks

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q
python -m ruff check src tests
python -m mypy

Push-Location frontend
npm run check
npm test
npm run build
Pop-Location
```

### Project structure

```text
frontend/                  React, TypeScript and 3D interface
src/web_main.py            desktop application entry point
src/palletlab/core/        calculations, data models and project persistence
src/palletlab/controllers/ editor logic and geometry
src/palletlab/importers/   model import and cache
src/palletlab/exporters/   SolidWorks and KOMPAS-3D export
src/updater_main.py        standalone update process
tests/                     automated checks
installer/                 Inno Setup installer
docs/                      known limitations and testing instructions
```

The version is defined in [`VERSION`](VERSION). Pushes to `dev` run automated checks; the workflow on `main` builds the distribution and creates a GitHub Release if the version tag has not already been released. The `-beta` suffix marks a prerelease. See the [testing guide](docs/TESTING.en.md) and [CAD checks](docs/CAD_CHECKS.en.md).

## License

Copyright © 2026 Pavel Pashkovich (pntech).

PalletLab is licensed under the [GNU General Public License, version 3](LICENSE) (GPL-3.0-only). Third-party dependencies are subject to their own licenses.
