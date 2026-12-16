# CAD import and export checks

**English** | [Русский](CAD_CHECKS.ru.md)

Use this guide to check import, export and drawings on a specific build. See [known limitations](KNOWN_LIMITATIONS.en.md) for unresolved issues.

## Preparation

Record the date, commit, Windows version, and SolidWorks and KOMPAS-3D versions. Use a separate empty output folder and save a test project. For distribution acceptance, repeat the scenarios in installed and portable builds. SolidWorks requires part (`.prtdot`), assembly (`.asmdot`) and drawing (`.drwdot`) templates, plus an attached material library (`.sldmat`). For KOMPAS-3D, use the standard template or select a `.cdt` explicitly.

## Checks in each CAD system

1. Create a multilayer pallet with different beam sections and save the project.
2. Export the model to the prepared folder. Check the success message, then repeat the export and verify that the first output folder is not overwritten.
3. Open the parts and assembly. Check the number of parts, dimensions, orientation, placement, material and mass properties. SolidWorks outputs `.SLDPRT` and `.SLDASM`; KOMPAS-3D outputs `.m3d` and `.a3d`.
4. Create an assembly drawing alone, then create part and assembly drawings. Open the `.SLDDRW` or `.cdw` files in CAD and check associative views, scale, overall dimensions, the bill of materials, part quantities and technical requirements. In SolidWorks, also compare sheet size, border and fonts with the selected `.drwdot` and its embedded or linked `.slddrt` sheet format, and check that the table fits inside the sheet. If the sheet format is missing, the application should report it rather than save a drawing without a border.
5. Change the PalletLab project without exporting it again. Create drawings again from the earlier export folder: dimensions and the bill of materials must reflect the saved CAD models, not the changed project.
6. Check cancelling folder selection, an absent CAD installation, invalid or missing templates, and, for SolidWorks, an unattached material library. Errors should explain what needs to be corrected.

Record each result, template, test material path, log and screenshot. Verify the drawings before using them for production.

## Error handling

Use a saved test project copy and a separate empty output folder. Record the original CAD settings; do not delete or rename actual templates, libraries, CAD files or installations. Restore original paths after the checks. Test missing CAD software on a separate test or virtual Windows machine where that CAD system is not installed.

- Cancel folder selection for export and drawing creation. Verify that the operation stops, no unwanted files appear and the application continues to work.
- In test settings, set a nonexistent SolidWorks template path and keep other valid paths if needed. Start an export and record whether PalletLab reports the issue or falls back to a valid default template configured in SolidWorks. Record the template actually used; the fallback is intentional.
- Select a nonexistent or deliberately invalid copy of an `.sldmat` file and check that selection or reading produces a clear error. If possible, also choose an existing test library that is not attached in SolidWorks and check the export error. Do not change SolidWorks settings solely for this test.
- On a separate machine without the target CAD system, try exporting and creating drawings. Record whether the message identifies the missing system or component and confirm that PalletLab remains usable.
- For each case, record the application and CAD versions, steps, message and result. Save logs and screenshots for failures. An absence of errors does not establish correctness until the output file and template path have been checked.

## Building the helper

.NET SDK 10 is required. On a machine with SolidWorks, the build uses its redistributable interop DLLs by default. Without SolidWorks, it uses two third-party NuGet interop packages pinned to version 32.1.0; compatibility with the installed CAD version must be verified by a real export.

```powershell
dotnet publish tools/SolidWorksDrawingHelper/SolidWorksDrawingHelper.csproj -c Release -r win-x64 --self-contained true -o build/SolidWorksDrawingHelper
cd frontend
npm ci
npm run build
cd ..
.venv/Scripts/python.exe -m PyInstaller --noconfirm palletlab.spec
```

CI explicitly uses the NuGet variant and packages the self-contained helper. PyInstaller intentionally fails if the helper has not been built. To check a packaged build, run `dist/PalletLab/PalletLab.exe --smoke-test`; it imports STEP dependencies, performs a calculation and checks for the helper.
