"""Convert native CAD equipment to STEP for export to the other CAD system."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import logging

LOGGER = logging.getLogger(__name__)


class CadConversionError(RuntimeError):
    """The source CAD application could not safely export the model."""


def remove_converted_step(output: Path, project_folder: str | None, source: Path) -> None:
    """Remove only the intermediate copies created for a cross-CAD export."""
    package = output if project_folder is None else output.parent / 'УЧ-Поддон'
    directory = package / 'Модель_экспорта'
    for name in {source.name, 'palletlab-compatible.step', 'palletlab-compatible-copy.step'}:
        try:
            (directory / name).unlink(missing_ok=True)
        except OSError:
            LOGGER.warning('Could not remove temporary converted STEP', exc_info=True)


@contextmanager
def cross_cad_source(source: Path | None, target: str):
    """Supply a temporary STEP only when source and target CAD differ."""
    suffix = source.suffix.lower() if source is not None else ''
    cross = (target == 'kompas' and suffix in {'.sldprt', '.sldasm'}) or (
        target == 'solidworks' and suffix in {'.a3d', '.m3d'})
    if not cross:
        yield source
        return
    from palletlab.importers.step_model import native_cache_configuration

    configuration = native_cache_configuration(source)
    if not configuration:
        raise CadConversionError('Исходная модель или её компоненты изменились. Загрузите модель заново.')
    with TemporaryDirectory(prefix='palletlab-cad-') as directory:
        destination = Path(directory) / (source.stem + '.step')
        if target == 'kompas':
            _solidworks_to_step(source, destination, configuration)
        else:
            _kompas_to_step(source, destination, configuration)
        if not destination.is_file() or destination.stat().st_size == 0:
            raise CadConversionError('Исходная CAD-система не создала STEP-файл модели.')
        if native_cache_configuration(source) != configuration:
            raise CadConversionError('Исходная модель или её компоненты изменились во время экспорта.')
        yield destination


def _kompas_to_step(source: Path, destination: Path, configuration: str) -> None:
    import pythoncom
    from win32com.client import Dispatch, gencache
    from palletlab.importers.kompas_model import load_kompas_model

    # Confirm the current assembly tree and execution match the imported one.
    try:
        if load_kompas_model(source).configuration != configuration:
            raise CadConversionError('Состояние модели КОМПАС изменилось. Загрузите модель заново.')
    except CadConversionError:
        raise
    except Exception as exc:
        raise CadConversionError(f'Не удалось проверить модель КОМПАС перед экспортом: {exc}') from exc

    pythoncom.CoInitialize()
    doc = None
    opened_here = False
    try:
        api7 = gencache.EnsureModule('{69AC2981-37C0-4379-84FD-5DD2F3C0A520}', 0, 1, 0)
        app7 = api7.IApplication(Dispatch('Kompas.Application.7'))
        app5 = Dispatch('Kompas.Application.5')
        documents = app7.Documents
        existing_docs = []
        for index in range(documents.Count):
            item = documents.Item(index)
            if item is None:
                continue
            opened = api7.IKompasDocument(item)
            if opened.Changed:
                raise CadConversionError('Сохраните или закройте изменённые документы КОМПАС перед экспортом.')
            existing_docs.append(opened)
            if str(opened.PathName).casefold() == str(source).casefold():
                doc = opened
        if doc is None:
            doc = documents.Open(str(source), False, True)
            if doc is None:
                raise CadConversionError('КОМПАС не открыл исходную модель.')
            opened_here = True
        model = app5.ksGet3dDocumentFromRef(doc.Reference)
        if model is None:
            raise CadConversionError('КОМПАС не предоставил документ для экспорта STEP.')
        params = model.AdditionFormatParam()
        if params is None or not params.Init():
            raise CadConversionError('КОМПАС не предоставил параметры экспорта STEP.')
        params.format = 3  # format_STEP
        if not model.SaveAsToAdditionFormat(str(destination), params):
            raise CadConversionError('КОМПАС не смог сохранить модель в STEP.')
        if doc.Changed or any(item.Changed for item in existing_docs):
            raise CadConversionError('Документ КОМПАС изменился во время экспорта. Повторите операцию.')
    except CadConversionError:
        raise
    except Exception as exc:
        raise CadConversionError(f'Не удалось преобразовать модель КОМПАС в STEP: {exc}') from exc
    finally:
        try:
            if doc is not None and opened_here and not doc.Changed:
                doc.Close(0)
        finally:
            pythoncom.CoUninitialize()


def _solidworks_to_step(source: Path, destination: Path, configuration: str) -> None:
    import pythoncom
    import win32com.client as client
    from palletlab.importers.solidworks_model import _flag
    from palletlab.importers.step_model import missing_native_dependencies

    if missing_native_dependencies(source):
        raise CadConversionError('В модели SolidWorks отсутствуют связанные файлы. Восстановите ссылки перед экспортом.')
    pythoncom.CoInitialize()
    app = doc = previous = None
    opened_here = False
    try:
        app = client.Dispatch('SldWorks.Application')
        _flag(app, 'GetDocuments', 'GetOpenDocumentByName', 'OpenDoc6', 'ActivateDoc3', 'CloseDoc')
        previous = app.ActiveDoc
        for opened in app.GetDocuments() or ():
            _flag(opened, 'GetSaveFlag')
            if opened.GetSaveFlag():
                raise CadConversionError('Сохраните или закройте изменённые документы SolidWorks перед экспортом.')
        doc = app.GetOpenDocumentByName(str(source))
        if doc is None:
            byref = pythoncom.VT_BYREF | pythoncom.VT_I4
            errors, warnings = client.VARIANT(byref, 0), client.VARIANT(byref, 0)
            doc = app.OpenDoc6(str(source), 1 if source.suffix.lower() == '.sldprt' else 2,
                               3, '', errors, warnings)
            if doc is None or errors.value:
                raise CadConversionError(f'SolidWorks не открыл исходную модель (код {errors.value}).')
            opened_here = True
        _flag(doc, 'GetTitle', 'GetSaveFlag')
        if str(doc.ConfigurationManager.ActiveConfiguration.Name) != configuration:
            raise CadConversionError('Активная конфигурация SolidWorks изменилась. Загрузите модель заново.')
        # STEP exports only the current selection when one exists. Never clear
        # a user's selection in an already-open document.
        if not opened_here and doc.SelectionManager.GetSelectedObjectCount2(-1):
            raise CadConversionError('Снимите выделение в исходной модели SolidWorks перед экспортом.')
        byref = pythoncom.VT_BYREF | pythoncom.VT_I4
        activate_error = client.VARIANT(byref, 0)
        activated = app.ActivateDoc3(doc.GetTitle(), False, 0, activate_error)
        if activated is None or activate_error.value:
            raise CadConversionError(f'SolidWorks не активировал исходную модель (код {activate_error.value}).')
        errors, warnings = client.VARIANT(byref, 0), client.VARIANT(byref, 0)
        extension = doc.Extension
        _flag(extension, 'SaveAs')
        export_data = client.VARIANT(pythoncom.VT_DISPATCH, None)
        if not extension.SaveAs(str(destination), 0, 1, export_data, errors, warnings) or errors.value:
            raise CadConversionError(f'SolidWorks не сохранил модель в STEP (код {errors.value}).')
        if not opened_here and doc.GetSaveFlag():
            raise CadConversionError('Модель SolidWorks изменилась во время экспорта. Повторите операцию.')
    except CadConversionError:
        raise
    except Exception as exc:
        raise CadConversionError(f'Не удалось преобразовать модель SolidWorks в STEP: {exc}') from exc
    finally:
        try:
            if app is not None and doc is not None and opened_here:
                app.CloseDoc(doc.GetTitle())
            if app is not None and previous is not None:
                try:
                    error = client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
                    app.ActivateDoc3(previous.GetTitle(), False, 0, error)
                except Exception:
                    LOGGER.debug('Unable to restore the previous SolidWorks document', exc_info=True)
        finally:
            pythoncom.CoUninitialize()
