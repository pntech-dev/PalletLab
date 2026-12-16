# Application and distribution testing

**English** | [Русский](TESTING.ru.md)

For each manual run, record the date, version or commit, Windows build, DPI scaling, scenarios and results. For CAD tests, also record the CAD versions, templates and test models. Use project copies and separate output folders.

## Most recent checks

On 16 December 2026, on `dev` with uncommitted icon and documentation changes, 475 Python tests, frontend tests and type checking, Ruff and the configured mypy checks passed. In a previously built `0.5.0-beta` application with an isolated profile, startup, adding a fourth layer and undoing that action were checked; the window then closed normally. Redo, saving, CAD, the installer and updating were not checked in that run. No new build was made.

Also on 16 December 2026, local portable and update archives were made from the previously built version with new icons. Archive contents, SHA-256, portable startup and a test STEP import passed. The full update package was installed into a separate test directory using `InstallWorker`; the installation marker was preserved and the updated application passed its smoke test. The original directory contained a simulated older application, so this did not verify an actual update from `0.4.1-beta`, GitHub/HTTPS or the standard Setup. The archives were local and were not published.

## Automated checks

Run from the project root in a prepared environment:

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q
python -m ruff check src tests
python -m mypy
Push-Location frontend
npm run check
npm test
Pop-Location
```

For release acceptance, also build the frontend, application and updater as specified in the workflow, and check the resulting files. STEP worker test: `python tests/frozen_step_smoke.py <path-to-PalletLab.exe>`. Portable and update archive test: `python tests/package_smoke.py <portable.zip> <update.zip>`; the `.sha256` file must be next to the update ZIP.

## Editor, project and model

1. Create a project and change dimensions, margins, rounding and sections. Check recalculation, display and input errors.
2. Add, move, hide, lock and duplicate layers; change and delete beams and create an array. Check undo and redo.
3. Save and reopen the project; check settings, layer visibility and history. Open a project from an earlier version separately: older formats may not include history.
4. Check camera presets, rotation, zoom, fit-to-view, dimension labels and distance editing. If possible, repeat at 125% and 150% DPI scaling.
5. Import STEP and native models from available CAD systems, select a support face and check construction, orientation and margins. For an inclined support, check the pallet's position relative to the face.
6. Reopen an unchanged model and an altered test copy: the first should use the cache and the second should be imported again. Cancel an import and check that a new one can be started.

## Installation and updates

Use a separate test Windows installation and a test application installation; updating replaces its files. A local-server test does not verify the real GitHub and HTTPS path.

1. Run the standard Setup, launch the application, and check shortcuts and opening a saved project.
2. When a newer version is available, check the update prompt, postponing it and reopening the dialog. With an unsaved project, check the save options before installation.
3. Download and install the update. Launch the application and check its version, the project, model import and available CAD scenarios.
4. Check offline operation and a damaged archive: an unverified update must not be installed. Test recovery from an installation failure only on a copy of the installation.
5. Check that the portable application starts and does not offer a built-in update. Uninstall the test installation and check removal of its shortcuts.

The additional isolated test `python tests/run_update_e2e.py` uses a local server, a test hook and builds in `build/update-check`; it does not verify a public release or the standard Setup. See [CAD checks](CAD_CHECKS.en.md) and [known limitations](KNOWN_LIMITATIONS.en.md).
