"""Read the local PDM view and allocate serial numbers for SolidWorks files."""

from __future__ import annotations

from pathlib import Path
import re

PDM_INTEROP = Path(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS PDM\EPDM.Interop.epdm.dll")


def _vault():
    import clr
    from System import Activator

    clr.AddReference(str(PDM_INTEROP))
    from EPDM.Interop.epdm import EdmVault5Class, IEdmVault5

    return IEdmVault5(Activator.CreateInstance(clr.GetClrType(EdmVault5Class)))


def vault_for_path(path: str | Path) -> str | None:
    """Return the PDM view's vault name, or None for a non-vault path."""
    if not PDM_INTEROP.is_file():
        return None
    import pythoncom

    pythoncom.CoInitialize()
    try:
        vault = _vault()
        try:
            return str(vault.GetVaultNameFromPath(str(Path(path).resolve()))) or None
        except Exception as exc:
            # E_EDM_KEY_NOT_FOUND is returned for paths outside a local view.
            if getattr(exc, "HResult", None) == -2147220949:  # 0x8004022B
                return None
            raise
    finally:
        pythoncom.CoUninitialize()


class SerialNumbers:
    """A PDM session, used on the same COM-initialized thread as the export."""

    def __init__(self, vault_name: str):
        from EPDM.Interop.epdm import EdmUtility, IEdmSerNoGen7, IEdmVault7

        self.vault = _vault()
        self.vault.LoginAuto(vault_name, 0)
        self.generator = IEdmSerNoGen7(IEdmVault7(self.vault).CreateUtility(EdmUtility.EdmUtil_SerNoGen))
        names = set(self.generator.GetSerialNumberNames())
        if not {"PartSerial", "AsmSerial"}.issubset(names):
            raise RuntimeError("В PDM не найдены генераторы PartSerial и AsmSerial.")

    def allocate(self, kind: str) -> str:
        generator = "PartSerial" if kind == "part" else "AsmSerial"
        value = self.generator.AllocSerNoValue(generator, 0, "", 0, 0, 0, 0)
        name = str(value.Value) if value is not None and value.Value is not None else ""
        invalid = (
            not name
            or not re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]+", name)
            or name.endswith((".", " "))
            or name in {".", ".."}
            or bool(re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", name))
        )
        if invalid:
            if value is not None:
                value.Rollback()
            raise ValueError("PDM вернула недопустимое имя файла.")
        return name
