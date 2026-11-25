import csv
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
sys.path.insert(0, str(ROOT / 'tests'))
import cohort_enzyme_catalog as cec
from test_465_cohort_enzyme_catalog import cds, package, read


def make_case(tmp_path, case):
    root = tmp_path / 'ws'
    root.mkdir()
    first = cds('shared', '', ['Condensation'])
    first.update(contig='NODE_A', start=1, end=900, strand=1)
    second = dict(first)
    inventory = [('BGC001', 'NODE_A', 'region001')]
    records = {'BGC001': [first]}
    if case in ('different_contigs', 'different_coordinates', 'different_lengths', 'missing_coordinates', 'same_cds'):
        if case == 'different_contigs':
            second.update(contig='NODE_B')
            contig = 'NODE_B'
        else:
            contig = 'NODE_A'
            if case == 'different_coordinates':
                second.update(start=1001, end=1900)
            elif case == 'different_lengths':
                second.update(aa_length=299)
            elif case == 'missing_coordinates':
                second.pop('start')
        records['BGC002'] = [second]
        inventory.append(('BGC002', contig, 'region002'))
    elif case == 'missing_inventory_contig':
        inventory = [('BGC001', '', 'region001')]
    elif case == 'conflicting_cds_contig':
        first['contig'] = 'NODE_B'
    gc = package(root, 'STRAIN_X', records)
    inv = root / 'STRAIN_X/package/STRAIN_X_2_inventory.csv'
    with inv.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['BGC_ID', 'Contig', 'antiSMASH_Region', 'Products'])
        for bgc, contig, region in inventory:
            w.writerow([bgc, contig, region, 'NRPS'])
    genomes = root / 'genomes.tsv'
    genomes.write_text(f'strain\tgene_context\nSTRAIN_X\t{gc}\n')
    moves = root / 'moves.tsv'
    moves.write_text('strain\tlocus_tag\ttarget_category\nSTRAIN_X\tshared\tother\n')
    return root, genomes, moves


@pytest.mark.parametrize('case', ['different_contigs', 'different_coordinates',
                                  'missing_inventory_contig', 'conflicting_cds_contig',
                                  'different_lengths', 'missing_coordinates'])
def test_ambiguous_or_unbound_gene_move_is_held(tmp_path, case):
    root, genomes, moves = make_case(tmp_path, case)
    with pytest.raises(cec.CatalogError, match='identity'):
        cec.build(genomes, root, root / 'out', read_top_hits=False, gene_moves=moves)
    assert not (root / 'out/ENZYME_GENES.tsv').exists()


def test_same_physical_cds_in_two_regions_is_moved_twice(tmp_path):
    root, genomes, moves = make_case(tmp_path, 'same_cds')
    info = cec.build(genomes, root, root / 'out', read_top_hits=False, gene_moves=moves)
    rows = read(root / 'out/ENZYME_GENES.tsv')
    assert len(rows) == 2 and all(r['category'] == 'other' for r in rows)
    assert info['genes_moved_by_override']['move_gene'] == 2


@pytest.mark.parametrize('case', ['different_contigs', 'different_coordinates'])
def test_full_identity_selects_only_the_bound_cds(tmp_path, case):
    root, genomes, moves = make_case(tmp_path, case)
    moves.write_text('gene_identity\tstrain\tlocus_tag\ttarget_category\n'
                     'STRAIN_X / NODE_A / region001 / BGC001 / shared\tSTRAIN_X\tshared\tother\n')
    info = cec.build(genomes, root, root / 'out', read_top_hits=False, gene_moves=moves)
    rows = read(root / 'out/ENZYME_GENES.tsv')
    assert {r['region_identity']: r['category'] for r in rows} == {
        'STRAIN_X / NODE_A / region001 / BGC001': 'other',
        ('STRAIN_X / NODE_B / region002 / BGC002' if case == 'different_contigs'
         else 'STRAIN_X / NODE_A / region002 / BGC002'): 'NRPS-core'}
    assert info['genes_moved_by_override']['move_gene'] == 1


def test_full_identity_selects_same_cds_across_overlapping_regions(tmp_path):
    root, genomes, moves = make_case(tmp_path, 'same_cds')
    moves.write_text('gene_identity\tstrain\tlocus_tag\ttarget_category\n'
                     'STRAIN_X / NODE_A / region001 / BGC001 / shared\tSTRAIN_X\tshared\tother\n')
    info = cec.build(genomes, root, root / 'out', read_top_hits=False, gene_moves=moves)
    assert all(r['category'] == 'other' for r in read(root / 'out/ENZYME_GENES.tsv'))
    assert info['genes_moved_by_override']['move_gene'] == 2


def test_supplied_identity_must_match_a_source_row(tmp_path):
    root, genomes, moves = make_case(tmp_path, 'same_cds')
    moves.write_text('gene_identity\tstrain\tlocus_tag\ttarget_category\n'
                     'STRAIN_X / NODE_A / region999 / BGC999 / shared\tSTRAIN_X\tshared\tother\n')
    with pytest.raises(cec.CatalogError, match='identity'):
        cec.build(genomes, root, root / 'out', read_top_hits=False, gene_moves=moves)
    assert not (root / 'out/ENZYME_GENES.tsv').exists()
