"""Position calculations for copies in a beam array, in millimetres."""

from __future__ import annotations

from math import isfinite

from .validation import CalculationError


def array_centres(source: float, width: float, count: int, *,
                  direction: int = 1, gap: float | None = None,
                  target: float | None = None, target_width: float | None = None) -> tuple[float, ...]:
    """Return *count* new centres, excluding the source and optional target.

    With a target, divide the centre-to-centre distance into count + 1
    intervals. The target may have a different width, but neither end may
    overlap its neighbour.
    """
    if (not isfinite(source) or not isfinite(width) or width <= 0
            or isinstance(count, bool) or not isinstance(count, int) or count < 1
            or direction not in (-1, 1)):
        raise CalculationError("Некорректные параметры массива брусьев.")
    if (gap is None) == (target is None):
        raise CalculationError("Выберите зазор или конечный брус.")
    if target is not None:
        if target_width is None:
            target_width = width
        if (not isfinite(target) or not isfinite(target_width) or target_width <= 0
                or (target - source) * direction <= 0):
            raise CalculationError("Конечный брус находится в неверном направлении.")
        step = abs(target - source) / (count + 1)
        if step + 1e-7 < max(width, (width + target_width) / 2):
            raise CalculationError("Брусья массива не помещаются между выбранными брусьями.")
    else:
        if gap is None or not isfinite(gap) or gap < 0:
            raise CalculationError("Зазор должен быть неотрицательным числом.")
        step = width + gap
    return tuple(source + direction * step * index for index in range(1, count + 1))
