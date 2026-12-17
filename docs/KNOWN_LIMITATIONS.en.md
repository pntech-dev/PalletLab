# Known limitations

**English** | [Русский](KNOWN_LIMITATIONS.ru.md)

These are unresolved issues observed with specific test models. A successful test does not guarantee compatibility with every model or CAD version. Check geometry, links, dimensions and drawings in the target CAD system.

## Large assemblies and cross-CAD transfer

- SolidWorks rejected direct import of one large STEP model. Importing an AP214 export completed, but some component files were missing. The exporter checks component paths and file existence and reports errors; complete support for this model and faster large-assembly export remain unconfirmed.
- During STEP import, PalletLab temporarily changes the SolidWorks working directory and component search setting and restores them afterwards. Isolation was verified with a small assembly, but not for every combination of open documents and search settings. Use a separate output directory and copies of models when testing.
- Large assemblies may take significant time and resources to import. An unchanged source can reuse the cache after its validity is checked.
- Some STEP files lack parametric curves on surfaces. Reconstructing them for complex B-spline surfaces in OpenCascade can take tens of minutes even for relatively small files. Retrying mesh generation recovers some missing faces but does not guarantee that every face is displayed; the import log records the number of missing faces. Models with missing face meshes are cached with the missing face count, and a warning is shown on every import.
- For STEP files of at least 100 MB, accelerated import may omit especially complex faces without surface curves. Affected solids may be shown as open shells; check the appearance and supports. The number of omitted face definitions is cached and included in the warning. The source STEP file remains unchanged.
- In one tested STEP AP203 file, a point on a source edge was approximately 0.000064 mm from its source surface despite a declared tolerance of 0.00001 mm. Such a source gap can require a larger edge tolerance; fast reconstruction of all curves while preserving the original geometry of this assembly remains unverified.

## KOMPAS-3D geometry

- For the tested `Kinco 7_.m3d` component, two of 1,366 visible faces returned no triangles through the KOMPAS API. A safe way to recover them without conversion has not been found. A visible model is not proof of complete geometry.
- When geometry is incomplete, numerical dimensions are marked as approximate only if component bounds can be verified. Otherwise, the drawing asks the user to confirm the dimensions on the model. Check dimensions directly in CAD.
- When a native KOMPAS model is included in a KOMPAS packaging assembly, the assembly references the original file and its components. Keep the files and references accessible when moving the output.

## Distribution acceptance

Local automated and isolated tests do not replace testing the standard installer and update on a clean Windows machine, downloading from GitHub, and reopening projects and CAD files after the update. See the [testing guide](TESTING.en.md) and [CAD checks](CAD_CHECKS.en.md).

Historical test results and experiments remain available in Git in the `docs/migration` files before their removal.
