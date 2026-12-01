"""Stored-count admission distinguishes invalid structure from valid zeros and blanks."""
import csv
import hashlib
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('saved_count_schema_helpers',
    ROOT / 'tests/test_467_thesis_gene_counts.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location('schema_count_reader', ROOT / 'tools/thesis_gene_counts.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_rows(path):
    with path.open(newline='') as handle:
        return list(csv.reader(handle, delimiter='\t'))


def write_rows(path, rows):
    with path.open('w', newline='') as handle:
        csv.writer(handle, delimiter='\t', lineterminator='\n').writerows(rows)


@pytest.mark.parametrize('name', ['gene_table_counts.tsv', 'gene_table.tsv'])
def test_duplicate_headers_remain_held(tool, tmp_path, name):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / name
    rows = read_rows(path)
    rows[0][-1] = rows[0][0]
    write_rows(path, rows)
    with pytest.raises(ValueError, match='TABLE_HOLD'):
        tool.read_run(folder)


@pytest.mark.parametrize('name', ['gene_table_counts.tsv', 'gene_table.tsv'])
@pytest.mark.parametrize('extra', [False, True])
def test_ragged_rows_remain_held(tool, tmp_path, name, extra):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / name
    rows = read_rows(path)
    rows[1] = rows[1] + ['extra'] if extra else rows[1][:-1]
    write_rows(path, rows)
    with pytest.raises(ValueError, match='TABLE_HOLD'):
        tool.read_run(folder)


@pytest.mark.parametrize('header', ['Other', 'Reference gene', 'Location'])
def test_zero_count_cannot_bypass_required_gene_table_headers(tool, tmp_path, header):
    counts = {key: 0 for key in tool.REQUIRED}
    folder = fixture.make_run(tmp_path / 'run', counts=counts)
    (folder / 'gene_table.tsv').write_text(header + '\n')
    with pytest.raises(ValueError, match='TABLE_HOLD'):
        tool.read_run(folder)


@pytest.mark.parametrize('name,label', [
    ('gene_table_counts.tsv', ''), ('gene_table_counts.tsv', ' '), ('gene_table_counts.tsv', 'core '),
    ('gene_table.tsv', ''), ('gene_table.tsv', ' '), ('gene_table.tsv', 'Location '),
])
def test_blank_or_padded_extra_header_is_not_a_saved_schema(tool, tmp_path, name, label):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / name
    rows = read_rows(path)
    rows[0].append(label)
    for row in rows[1:]: row.append('0' if name == 'gene_table_counts.tsv' else 'metadata')
    write_rows(path, rows)
    with pytest.raises(ValueError, match='TABLE_HOLD'):
        tool.read_run(folder)


@pytest.mark.parametrize('name', ['gene_table_counts.tsv', 'gene_table.tsv'])
def test_unterminated_quoted_final_cell_is_not_repaired_silently(tool, tmp_path, name):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / name
    rows = read_rows(path)
    if name == 'gene_table.tsv':
        rows = [row[:2] for row in rows]
    text = '\n'.join('\t'.join(row) for row in rows[:-1]) + '\n'
    text += '\t'.join(rows[-1][:-1]) + '\t"' + rows[-1][-1]
    path.write_text(text)
    with pytest.raises(ValueError, match='TABLE_HOLD'):
        tool.read_run(folder)


def test_valid_zero_table_keeps_recorded_zero(tool, tmp_path):
    counts = {key: 0 for key in tool.REQUIRED}
    folder = fixture.make_run(tmp_path / 'run', counts=counts)
    (folder / 'gene_table.tsv').write_text('Reference gene\tLocation\tContig\n')
    result = tool.read_run(folder)
    assert result['counts'] == counts
    assert result['location_contig_label_count'] == 0 and result['location_hold_rows'] == []


def test_blank_annotation_cells_are_not_missing_columns(tool, tmp_path):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / 'gene_table.tsv'
    rows = read_rows(path)
    for row in rows[1:]: row[0] = row[2] = ''
    write_rows(path, rows)
    result = tool.read_run(folder)
    assert result['counts']['reference_genes'] == 3
    assert result['location_contig_label_count'] == 3


def test_valid_bom_and_quoted_multiline_metadata_keep_exact_byte_binding(tool, tmp_path):
    folder = fixture.make_run(tmp_path / 'run')
    path = folder / 'gene_table.tsv'
    rows = read_rows(path)
    rows[0].append('Annotation')
    for row in rows[1:]: row.append('line one\t"quoted"\nline two')
    write_rows(path, rows)
    path.write_bytes(b'\xef\xbb\xbf' + path.read_bytes())
    result = tool.read_run(folder)
    assert result['counts']['reference_genes'] == 3
    assert result['location_contig_label_count'] == 3
    assert result['sources']['gene_table.tsv']['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
