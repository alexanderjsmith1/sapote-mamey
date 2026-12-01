"""A saved receipt must not silently select among duplicate decoded JSON keys."""
import importlib.util
import json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('receipt_field_helpers', ROOT / 'tests/test_467_thesis_gene_counts.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
CORE = 'TEST / NODE_1_length_9000_cov_20 / region001 / BGC007'
OTHER = 'TEST / NODE_2_length_8000_cov_30 / region002 / BGC008'


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location('unique_receipt_reader', ROOT / 'tools/thesis_gene_counts.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('raw', [
    '{"core":' + json.dumps(CORE) + ',"core":' + json.dumps(OTHER) + '}',
    '{"core":' + json.dumps(CORE) + ',"core":' + json.dumps(CORE) + '}',
    '{"core":' + json.dumps(CORE) + ',"co\\u0072e":' + json.dumps(OTHER) + '}',
    '{"core":' + json.dumps(CORE) + ',"reference":"first.gbk","reference":"second.gbk"}',
    '{"core":' + json.dumps(CORE) + ',"metadata":{"stage":"saved","stage":"other"}}',
])
def test_duplicate_fields_refuse_instead_of_selecting_last_value(tool, tmp_path, raw):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / 'gap_rescue_receipt.json'
    path.write_text(raw)
    before = path.read_bytes()
    with pytest.raises(ValueError, match='duplicate receipt field'):
        tool.read_run(folder)
    assert path.read_bytes() == before


def test_unique_nested_objects_can_reuse_field_names_in_separate_objects(tool, tmp_path):
    folder = fixture.make_run(tmp_path / 'run')
    value = {'core': CORE, 'reference': 'reference.gbk',
             'metadata': {'inputs': [{'path': 'first'}, {'path': 'second'}]}}
    (folder / 'gap_rescue_receipt.json').write_text(json.dumps(value))
    result = tool.read_run(folder)
    assert result['identity'] == CORE and result['reference'] == 'reference.gbk'
    assert result['counts']['reference_genes'] == 3


def test_duplicate_receipt_does_not_create_output_or_modify_inputs(tool, tmp_path, capsys):
    folder = fixture.make_run(tmp_path / 'run')
    (folder / 'gap_rescue_receipt.json').write_text('{"core":' + json.dumps(CORE) + ',"core":' + json.dumps(OTHER) + '}')
    before = {name: (folder / name).read_bytes() for name in tool.FILES}
    out = tmp_path / 'counts.json'
    assert tool.main(['--run', str(folder), '--out', str(out)]) == 2
    assert not out.exists()
    assert 'duplicate receipt field' in capsys.readouterr().err
    assert all((folder / name).read_bytes() == data for name, data in before.items())
