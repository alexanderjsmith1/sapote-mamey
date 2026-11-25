from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest


_PATH = Path(__file__).resolve().parents[1] / "tools" / "ani_caption_check.py"
_SPEC = importlib.util.spec_from_file_location("ani_caption_check", _PATH)
assert _SPEC and _SPEC.loader
ani = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ani)


def _receipt(path: Path, source: Path, metric: str, **extra) -> Path:
    payload = {"metric": metric, "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(), **extra}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.parametrize("value", [94.0, 95.0, 96.0])
def test_nucleotide_ani_boundary_is_inclusive(tmp_path: Path, value: float) -> None:
    caption = tmp_path / "caption.md"
    caption.write_text(f"Genome comparison: nucleotide ANI = {value:.1f}%.", encoding="utf-8")
    result = ani.check_caption_or_table(caption, _receipt(tmp_path / "receipt.json", caption, "nucleotide_ANI"))
    assert result["status"] == "BOUNDARY"
    assert result["boundary_values_pct"] == [value]


def test_core_scg_aai_table_is_not_relabelled_as_ani(tmp_path: Path) -> None:
    table = tmp_path / "identity.tsv"
    table.write_text("metric\tidentity_pct\ncore_SCG_AAI\t93.2\n", encoding="utf-8")
    result = ani.check_caption_or_table(table, _receipt(tmp_path / "receipt.json", table, "core_SCG_AAI"))
    assert result["metric"] == "core_SCG_AAI"
    assert result["display_label"] == "AAI"
    assert result["status"] == "NON_BOUNDARY"


def test_receipt_metric_conflict_and_stale_input_fail_closed(tmp_path: Path) -> None:
    caption = tmp_path / "caption.txt"
    caption.write_text("Core SCG AAI was 95.1%.", encoding="utf-8")
    receipt = _receipt(tmp_path / "receipt.json", caption, "nucleotide_ANI")
    with pytest.raises(ani.CaptionMetricError, match="ANI_AAI_LABEL_CONFLICT"):
        ani.check_caption_or_table(caption, receipt)
    caption.write_text("Nucleotide ANI was 95.1% after editing.", encoding="utf-8")
    with pytest.raises(ani.CaptionMetricError, match="ANI_INPUT_HASH_MISMATCH"):
        ani.check_caption_or_table(caption, receipt)


@pytest.mark.parametrize("receipt_for_replacement", [False, True])
def test_receipt_is_bound_to_the_only_input_snapshot(tmp_path, monkeypatch, receipt_for_replacement):
    caption = tmp_path / "caption.txt"
    original = b"ANI was 95%.\r\n"
    replacement = b"ANI was 91%.\r\n"
    caption.write_bytes(original)
    receipt_hash = hashlib.sha256(replacement if receipt_for_replacement else original).hexdigest()
    receipt = _receipt(tmp_path / "receipt.json", caption, "nucleotide_ANI", input_sha256=receipt_hash)
    read_bytes = Path.read_bytes
    read_text = Path.read_text
    reads = []

    def read_then_replace(path, read, *args, **kwargs):
        contents = read(path, *args, **kwargs)
        if path == caption:
            reads.append(path)
            if len(reads) == 1:
                caption.write_bytes(replacement)
        return contents

    monkeypatch.setattr(Path, "read_bytes", lambda path: read_then_replace(path, read_bytes))
    monkeypatch.setattr(Path, "read_text", lambda path, *a, **kw: read_then_replace(path, read_text, *a, **kw))
    if receipt_for_replacement:
        with pytest.raises(ani.CaptionMetricError, match="ANI_INPUT_HASH_MISMATCH"):
            ani.check_caption_or_table(caption, receipt)
        return
    result = ani.check_caption_or_table(caption, receipt)
    assert reads == [caption]
    assert result["boundary_values_pct"] == [95.0]
    assert result["input_sha256"] == hashlib.sha256(original).hexdigest()
    assert read_bytes(caption) == replacement


@pytest.mark.parametrize("token", ["-5%", "−5%", "1000%", "1e3%", "1,000%", "95,1%"])
def test_caption_rejects_out_of_range_percent_tokens(tmp_path, token):
    caption = tmp_path / "caption.txt"
    caption.write_text(f"ANI was {token}.", encoding="utf-8")
    receipt = _receipt(tmp_path / "receipt.json", caption, "nucleotide_ANI")
    with pytest.raises(ani.CaptionMetricError, match="ANI_VALUE_INVALID"):
        ani.check_caption_or_table(caption, receipt)


def test_caption_accepts_leading_decimal_percent_without_rescaling(tmp_path):
    caption = tmp_path / "caption.txt"
    caption.write_text("ANI was .95%.", encoding="utf-8")
    receipt = _receipt(tmp_path / "receipt.json", caption, "nucleotide_ANI")
    result = ani.check_caption_or_table(caption, receipt)
    assert result["values_pct"] == [0.95]
    assert result["status"] == "NON_BOUNDARY"


def test_table_requires_explicit_choice_when_percent_columns_are_ambiguous(tmp_path):
    table = tmp_path / "table.csv"
    table.write_text("metric,value,identity_pct\nnucleotide_ANI,0.95,95%\n", encoding="utf-8")
    path = tmp_path / "receipt.json"
    receipt = _receipt(path, table, "nucleotide_ANI")
    with pytest.raises(ani.CaptionMetricError, match="ANI_VALUE_COLUMN_AMBIGUOUS"):
        ani.check_caption_or_table(table, receipt)
    receipt = _receipt(path, table, "nucleotide_ANI", value_column="identity_pct")
    result = ani.check_caption_or_table(table, receipt)
    assert result["boundary_values_pct"] == [95.0]


def test_table_rejects_duplicate_selected_header(tmp_path):
    table = tmp_path / "table.tsv"
    table.write_text("metric\tidentity_pct\tidentity_pct\nnucleotide_ANI\t95%\t91%\n", encoding="utf-8")
    receipt = _receipt(tmp_path / "receipt.json", table, "nucleotide_ANI", value_column="identity_pct")
    with pytest.raises(ani.CaptionMetricError, match="ANI_VALUE_COLUMN_AMBIGUOUS"):
        ani.check_caption_or_table(table, receipt)


@pytest.mark.parametrize("line", ["nucleotide_ANI,95,97", "nucleotide_ANI"])
def test_table_rejects_rows_that_do_not_match_header(tmp_path, line):
    table = tmp_path / "table.csv"
    table.write_text(f"metric,value\n{line}\nnucleotide_ANI,92\n", encoding="utf-8")
    receipt = _receipt(tmp_path / "receipt.json", table, "nucleotide_ANI")
    with pytest.raises(ani.CaptionMetricError, match="ANI_TABLE_INVALID"):
        ani.check_caption_or_table(table, receipt)
