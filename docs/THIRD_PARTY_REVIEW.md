# Third-party distribution review

This document records unresolved distribution questions. A package inventory or
the presence of a GPL license file is not proof of legal compliance.

- The release workflow packages SolidWorks interop DLLs from the NuGet
  packages `SolidWorks.Interop.sldworks` and `SolidWorks.Interop.swconst`
  version 32.1.0. Local builds may instead use installed vendor interops.
  SOLIDWORKS documents an `api/redist` directory, but redistribution rights
  for the exact NuGet binaries and their compatibility with the chosen
  distribution terms have not been established. Review the vendor agreements
  and the exact binary provenance before distributing them.
- PyQt5 and Qt are shipped in the updater. Check the precise versions,
  notices, corresponding-source availability and applicable GPL/LGPL terms
  for the distributed wheels. PyQt5 itself is offered under GPLv3 or a
  commercial license, while Qt has separate terms.
- The generated `THIRD_PARTY_NOTICES.txt` copies notice files found in the
  Python and npm build environment and identifies packages without a notice
  file. It includes development packages, does not prove which packages are
  in the final executable, and does not scan all bundled native binaries,
  .NET runtime components or NuGet packages. Review missing files, relevant
  package sources and bundled binary licenses for each release build.
- The local environment inspected on 16 December 2026 lacked installed
  notice files for `PyQt5`, `cadquery-ocp-proxy`, `proxy_tools`,
  `@mediapipe/tasks-vision`, `@react-three/fiber`,
  `@rolldown/binding-win32-x64-msvc`, `draco3d`, `maath` and `stats-gl`.
  Inclusion in this inventory does not by itself establish that a component
  is shipped; verify the actual build, retrieve applicable notices from the
  exact upstream version, and include them where required.
- Check OpenCascade and its exception, PyVista/VTK, bundled fonts, .NET
  runtime files and any binary dependencies for notices, source obligations,
  modifications and license compatibility. Preserve upstream copyright and
  license texts; do not assume all third-party code is GPL-3.0-only.
- `PalletLab-<version>-source.zip` records the exact PalletLab commit and its
  build scripts. Verify that sources and build/install information required
  for the particular shipped dependency versions are also available under
  their applicable licenses; the project archive alone does not establish
  that all third-party corresponding-source obligations are met.

Useful primary references:

- https://help.solidworks.com/2023/english/api/sldworksapiprogguide/Welcome.htm
- https://www.riverbankcomputing.com/software/pyqt/
- https://www.nuget.org/packages/SolidWorks.Interop.sldworks/32.1.0
- https://www.nuget.org/packages/SolidWorks.Interop.swconst/32.1.0
