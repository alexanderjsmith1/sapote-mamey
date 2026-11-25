from pathlib import Path
import importlib.util
import pytest

spec = importlib.util.spec_from_file_location('gtests', Path(__file__).with_name('test_466_blastp_class_figure_group_table.py'))
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
world = g.world
m = g._t451.bif

@pytest.mark.parametrize('contents', ['strain\tgene\tgroup\nS1\tctg1_1\n', 'strain\tgene\tgroup\tgroup\nS1\tctg1_1\tA\tB\n'])
def test_bad_table_is_cleanly_refused(world, contents):
    p=world['tmp']/'bad_groups.tsv';p.write_text(contents)
    with pytest.raises(ValueError):
        m.read_group_table(p, {'S1': {'ctg1_1'}})

@pytest.mark.parametrize('size', ['nan', 'inf'])
def test_nonfinite_point_size_is_refused(world, size):
    with pytest.raises(SystemExit) as e:
        g._run(world, world['tmp']/'out', '--figure', 'by-class', '--point-size', size)
    assert e.value.code == 2
