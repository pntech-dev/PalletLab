"""Common types used by the native drawing exporters.

The template remains the authority for ESKD/GOST formatting: sheet format,
title block, fonts, dimension style, tolerances and other enterprise rules.
The generators below only create associative model views and annotations; they
never try to replace a certified company drawing template.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from palletlab.core.models import PalletResult


DEFAULT_PART_REQUIREMENTS = "1. *Размеры для справок.\n2. Острые кромки притупить.\n3. Общие допуски по ГОСТ 30893.1: Н14, h14, ±IТ14/2.\n4. Общие допуски формы и расположения — ГОСТ 30893.2—К.\n5. Остальные ТТ по СТБ 1014-95."
DEFAULT_ASSEMBLY_REQUIREMENTS = "1. *Размеры для справок.\n2. Сварные соединения по ГОСТ 14771-76.\n3. Острые кромки притупить.\n4. Общие допуски по ГОСТ 30893.1: Н14, h14, ±IТ14/2.\n5. Общие допуски формы и расположения — ГОСТ 30893.2—К.\n6. Остальные ТТ по СТБ 1022-96.\n7. Все сварные швы зачистить Rz40."


class DrawingScope(str, Enum):
    """Which documents receive drawings in one export run."""

    ASSEMBLY_ONLY = "assembly"
    PARTS_ONLY = "parts"
    PARTS_AND_ASSEMBLY = "parts_and_assembly"


class DrawingExportError(RuntimeError):
    """A user-facing failure while generating native drawings."""


class DrawingTemplateError(DrawingExportError):
    """A requested CAD system has neither a custom nor default template."""


@dataclass(frozen=True)
class DrawingRequest:
    """CAD-independent options collected by the drawing dialog."""

    scope: DrawingScope
    template: Path | None = None


@dataclass(frozen=True)
class SpecificationRow:
    """One grouped beam item in an assembly drawing specification."""

    position: int
    name: str
    dimensions: str
    quantity: int
    designation: str = ""


def assembly_specification_rows(result: PalletResult) -> tuple[SpecificationRow, ...]:
    """Group identical pallet beams into the rows shown on an assembly sheet."""
    groups: dict[tuple[float, float, float], int] = defaultdict(int)
    for beam in result.beams_3d:
        length, width = (beam.size_y, beam.size_x) if beam.orientation == "width" else (beam.size_x, beam.size_y)
        groups[(length, width, beam.size_z)] += 1

    def number(value: float) -> str:
        return str(int(value)) if float(value).is_integer() else f"{value:g}"

    return tuple(
        SpecificationRow(
            position=index,
            name="Брус",
            dimensions="×".join(number(value) for value in dimensions),
            quantity=quantity,
            designation=f"Beam_{index}_{'x'.join(number(value) for value in dimensions)}",
        )
        for index, (dimensions, quantity) in enumerate(sorted(groups.items()), start=1)
    )


def packaging_specification_rows(
    result: PalletResult,
    model_name: str,
    *,
    pallet_is_subassembly: bool = True,
    pallet_designation: str | None = None,
    equipment_designation: str | None = None,
) -> tuple[SpecificationRow, ...]:
    """Describe the pallet components and imported model in the export assembly."""
    def number(value: float) -> str:
        return str(int(value)) if float(value).is_integer() else f"{value:g}"

    if pallet_is_subassembly:
        pallet_dimensions = "×".join(number(value) for value in (
            result.pallet_length, result.pallet_width, result.pallet_height,
        ))
        pallet_rows = (SpecificationRow(1, "Поддон", pallet_dimensions, 1, pallet_designation or "Поддон"),)
    else:
        pallet_rows = assembly_specification_rows(result)

    model_designation = Path(model_name).stem
    return (
        *pallet_rows,
        SpecificationRow(len(pallet_rows) + 1, model_designation, "", 1, equipment_designation or model_designation),
    )

