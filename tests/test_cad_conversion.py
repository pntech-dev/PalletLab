import pytest

from palletlab.application.cad_conversion import CadConversionError, cross_cad_source


@pytest.mark.parametrize(('extension', 'target', 'converter'), [
    ('.a3d', 'solidworks', '_kompas_to_step'),
    ('.m3d', 'solidworks', '_kompas_to_step'),
    ('.sldasm', 'kompas', '_solidworks_to_step'),
    ('.sldprt', 'kompas', '_solidworks_to_step'),
])
def test_cross_cad_uses_temporary_step_and_cleans_up(tmp_path, monkeypatch, extension, target, converter):
    import palletlab.application.cad_conversion as conversion

    source = tmp_path / ('equipment' + extension)
    source.write_bytes(b'source')
    monkeypatch.setattr('palletlab.importers.step_model.native_cache_configuration', lambda _source: 'current')
    calls = []
    def convert(actual, destination, configuration):
        calls.append((actual, configuration))
        destination.write_bytes(b'ISO-10303-21;')
    monkeypatch.setattr(conversion, converter, convert)
    with cross_cad_source(source, target) as step:
        assert step.suffix == '.step'
        assert step.read_bytes() == b'ISO-10303-21;'
        assert calls == [(source, 'current')]
    assert not step.exists()
    assert source.read_bytes() == b'source'


def test_native_and_step_sources_do_not_convert(tmp_path):
    for extension, target in [('.step', 'kompas'), ('.m3d', 'kompas'), ('.sldasm', 'solidworks')]:
        source = tmp_path / ('equipment' + extension)
        with cross_cad_source(source, target) as result:
            assert result == source


def test_cross_cad_does_not_export_changed_source(tmp_path, monkeypatch):
    source = tmp_path / 'equipment.a3d'
    source.touch()
    monkeypatch.setattr('palletlab.importers.step_model.native_cache_configuration', lambda _source: None)
    with pytest.raises(CadConversionError, match='изменились'):
        with cross_cad_source(source, 'solidworks'):
            pytest.fail('must not export a stale source')


def test_cross_cad_rejects_source_changed_during_conversion(tmp_path, monkeypatch):
    import palletlab.application.cad_conversion as conversion

    source = tmp_path / 'equipment.m3d'
    source.touch()
    configurations = iter(('original', None))
    monkeypatch.setattr('palletlab.importers.step_model.native_cache_configuration', lambda _: next(configurations))
    monkeypatch.setattr(conversion, '_kompas_to_step', lambda _source, dest, _config: dest.write_bytes(b'STEP'))
    with pytest.raises(CadConversionError, match='изменились'):
        with cross_cad_source(source, 'solidworks'):
            pytest.fail('must not export a stale source')
