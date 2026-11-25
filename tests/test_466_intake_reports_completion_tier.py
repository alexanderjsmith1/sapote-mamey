"""intake_harness prints the RG-GMCI reference-guided completion tier when it is not FULL.

A run without the MIBiG protein database (or without an aligner) still scores every RG-GMCI pair, but the completion
columns stay empty, and the reason was only in a package column. The batch summary now names the tier and the fix.
Engine stubbed; synthetic packages only.
"""
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load():
    spec = importlib.util.spec_from_file_location('intake_completion', ROOT / 'tools/intake_harness.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_batch(tmp_path, monkeypatch, tier, canonical='json'):
    m = load()
    source = tmp_path / 'SYNTH_SAMPLE.zip'
    with zipfile.ZipFile(source, 'w') as z:
        z.writestr('one/region001.gbk', 'synthetic marker')
    out = tmp_path / 'out'
    monkeypatch.setattr(m, '_engine_binding', lambda: {'root': 'synthetic', 'version': m._BUNDLE_ENGINE_VERSION,
                                                       'code_sha256': 'code-A'})

    def fake_engine(cmd, **kw):
        name = cmd[cmd.index('--strain') + 1]
        pkg = Path(cmd[cmd.index('--outdir') + 1]) / name / 'package'
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / 'manifest_short.json').write_text(json.dumps({'mamey_version': m._BUNDLE_ENGINE_VERSION}))
        path = pkg / f'{name}_4A_RGGMCI_canonical.json'
        if canonical == 'json':
            path.write_text(json.dumps({'reference_completion': {'completion_tier': tier, 'aligner': ''}}))
        elif canonical == 'broken':
            path.write_text('{not json')
        return 0, .01, 1., '{"assembly_tier":"SYNTHETIC","raw_bgcs":1,"corrected_bgcs":1}'

    monkeypatch.setattr(m, 'run_monitored', fake_engine)
    monkeypatch.setattr(m, 'rescue_summary', lambda *a: {k: 0 for k in
                                                         ['rescue_leads', 'rescue_HIGH', 'rescue_MODERATE', 'IDC_split_HIGH']})
    monkeypatch.setattr(m, 'cores_present', lambda *a: '')
    monkeypatch.setattr(sys, 'argv', ['intake_harness.py', '--inputs', str(source), '--outdir', str(out),
                                      '--registry', str(out / 'registry.csv'), '--metrics', str(out / 'metrics.csv')])
    return m.main()


@pytest.mark.parametrize('tier, fix', [
    ('NO_MIBIG_PROTEINS', 'set RGGMCI_MIBIG_DB to the database folder that holds mibig_proteins.faa'),
    ('NO_ALIGNER', 'put DIAMOND on PATH or set RGGMCI_DIAMOND'),
    ('NO_WHOLE_GENOME_GENBANK', 'use the full antiSMASH result'),
])
def test_run_without_completion_says_so_and_names_the_fix(tmp_path, monkeypatch, capsys, tier, fix):
    assert run_batch(tmp_path, monkeypatch, tier) == 0, 'a scored run without completion is not a failure'
    out = capsys.readouterr().out
    assert f'completion {tier}: ' in out and fix in out
    assert f'reference-guided completion not FULL for 1 input(s): SYNTH_SAMPLE ({tier})' in out


def test_full_completion_prints_nothing_extra(tmp_path, monkeypatch, capsys):
    assert run_batch(tmp_path, monkeypatch, 'FULL') == 0
    out = capsys.readouterr().out
    assert 'completion FULL' not in out and 'not FULL' not in out


@pytest.mark.parametrize('canonical', ['absent', 'broken'])
def test_no_readable_record_prints_nothing_and_does_not_fail(tmp_path, monkeypatch, capsys, canonical):
    assert run_batch(tmp_path, monkeypatch, 'NO_ALIGNER', canonical=canonical) == 0
    assert 'not FULL' not in capsys.readouterr().out


def test_completion_tier_reads_the_package_record(tmp_path):
    m = load()
    pkg = tmp_path / 'package'
    pkg.mkdir()
    assert m.completion_tier(str(pkg), 'S1') is None
    (pkg / 'S1_4A_RGGMCI_canonical.json').write_text(json.dumps({'reference_completion': {'completion_tier': 'FULL'}}))
    assert m.completion_tier(str(pkg), 'S1') == 'FULL'


@pytest.mark.parametrize("tier", [["FULL"], {"value": "FULL"}, 5, True])
def test_invalid_tier_type_is_not_reported_as_completion(tmp_path, monkeypatch, capsys, tier):
    assert run_batch(tmp_path, monkeypatch, tier) == 0
    assert "not FULL" not in capsys.readouterr().out
