"""Isolated STEP import entry point, used by the desktop UI's QProcess."""

from __future__ import annotations

import os
import logging
import sys
import json
from pathlib import Path

from palletlab.importers.step_import_protocol import encode_message
from palletlab.step_performance import StepPerformanceTrace, geometry_footprint


def _emit(kind: str, **payload) -> None:
    # QProcess may inherit a legacy Windows code page.  ASCII JSON keeps the
    # progress protocol unambiguous; json.loads restores Russian text in UI.
    print(encode_message(kind, **payload), end="", flush=True)


def _import_error_message(exc: Exception, path: str) -> str:
    hresult = getattr(exc, "hresult", None)
    if Path(path).suffix.lower() in {".sldprt", ".sldasm"} and isinstance(hresult, int):
        if hresult & 0xFFFFFFFF in {0x800706BE, 0x800706BA, 0x80010108}:
            return ("Связь с SolidWorks прервалась во время импорта. "
                    "Проверьте, что SolidWorks работает и загрузка модели завершена, затем повторите импорт. "
                    "Если ошибка повторяется, сохраните открытые документы и перезапустите SolidWorks.")
    return str(exc)


def main(path: str) -> int:
    from palletlab.logging_setup import configure_logging, install_exception_hooks

    configure_logging("step")
    install_exception_hooks()
    logger = logging.getLogger("palletlab.step.worker")
    operation = os.environ.get("PALLETLAB_LOG_OPERATION", "unknown")
    logger.info("step.worker.start operation=%s", operation)
    trace = StepPerformanceTrace()
    def checkpoint(stage: str, **details: object) -> None:
        trace.checkpoint(stage, **details)
        logger.info("step.worker.stage operation=%s data=%s", operation,
                    json.dumps(trace.report()["points"][-1], ensure_ascii=False))

    try:
        from palletlab.importers.step_model import load_cached_step_model, load_step_model, missing_faces_warning

        checkpoint("worker-start", sourceBytes=Path(path).stat().st_size)
        _emit("stage", name="start")

        def progress(value: int, label: str) -> None:
            _emit("progress", value=value, label=label)

        last_progress = -1
        native_cache_hit = False
        def diagnostics(stage: str, **details: object) -> None:
            nonlocal last_progress, native_cache_hit
            if stage in {"solidworks-cache-hit", "kompas-cache-hit"}:
                native_cache_hit = True
            if stage == "face-conversion-progress":
                processed, total = int(details["processed"]), int(details["total"])
                _emit("stage", name="faces", progress=round(100 * processed / max(1, total)))
                milestone = min(4, 4 * processed // max(1, total))
                if milestone > last_progress:
                    last_progress = milestone
                    checkpoint(stage, processed=processed, total=total)
                return
            checkpoint(stage, **details)
            if stage == "face-conversion-complete":
                _emit("stage", name="indeterminate")

        if Path(path).suffix.lower() in {".sldprt", ".sldasm"}:
            from palletlab.importers.solidworks_model import load_solidworks_model
            model = load_solidworks_model(path, progress, diagnostics=diagnostics)
            missing = [name for name, size, modified in model.dependencies if (size, modified) == (-1, -1)]
            if missing:
                _emit("warning", message=(
                    f"Не найдены исходные файлы 3D Interconnect ({len(missing)}). "
                    "Используется геометрия, загруженная SolidWorks; она может быть неактуальной. "
                    f"Восстановите ссылки перед обновлением сборки. Например: {missing[0]}"
                ))
            if model.visual_only_components:
                _emit("warning", message=(
                    f"Некоторые компоненты ({len(model.visual_only_components)}) показаны по упрощённой сетке SolidWorks. "
                    "Их грани недоступны для выбора опоры. "
                    f"Например: {model.visual_only_components[0]}"
                ))
        elif Path(path).suffix.lower() in {".a3d", ".m3d"}:
            from palletlab.importers.kompas_model import load_kompas_model
            model = load_kompas_model(path, progress, diagnostics=diagnostics)
            if model.visual_only_components:
                _emit("warning", message=(
                    f"КОМПАС-3D не предоставил полную сетку или нормали для некоторых граней "
                    f"({len(model.visual_only_components)} компонентов). Часть геометрии может отсутствовать "
                    "или быть недоступна для выбора опоры. "
                    f"Например: {model.visual_only_components[0]}"
                ))
        else:
            model = load_step_model(path, progress, diagnostics=diagnostics)
            if model.missing_face_count or model.omitted_face_definitions:
                _emit("warning", message=missing_faces_warning(model.missing_face_count, model.omitted_face_definitions))
        checkpoint("tessellation-and-cache", faceCount=len(model.faces), bounds=list(model.mesh.bounds),
                   **geometry_footprint(model.mesh, model.edges))
        _emit("stage", name="cache-ready")
        if not native_cache_hit:
            cached = load_cached_step_model(path)
            if cached is None:
                raise RuntimeError("Не удалось сохранить кэш импортированной модели.")
            checkpoint("cache-readback", faceCount=len(cached.faces), **geometry_footprint(cached.mesh, cached.edges))
            del cached
        if os.environ.get("PALLETLAB_STEP_WEB_ASSET") == "1":
            from palletlab.application.step_import_service import _cached_web_asset, _write_model_asset

            existing_asset = _cached_web_asset(Path(path)) if native_cache_hit else None
            if existing_asset is not None:
                checkpoint("web-asset-cache-hit", assetBytes=existing_asset.stat().st_size)
            else:
                asset = _write_model_asset(model)
                checkpoint("web-asset-written", **asset["metrics"])
    except Exception as exc:
        logger.exception("step.worker.failed operation=%s", operation)
        _emit("error", message=_import_error_message(exc, path))
        return 1
    _emit("metrics", trace=trace.report())
    _emit("done")
    logger.info("step.worker.completed operation=%s", operation)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Expected one STEP file path.")
    raise SystemExit(main(sys.argv[1]))
