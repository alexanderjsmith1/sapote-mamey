"""Keep the operator literature-corpus guide aligned to the shipped helper's CLI."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "EXTERNAL_DATA.md"
HELPER = ROOT / "mamey" / "data" / "literature" / "_corpus" / "pubmed_ingest.py"


def test_literature_guide_uses_the_helper_positional_contract() -> None:
    doc = DOC.read_text(encoding="utf-8")
    helper = HELPER.read_text(encoding="utf-8")
    assert "Usage: python pubmed_ingest.py <pdf_dir> <out_dir>" in helper
    assert "pubmed_ingest.py --out" not in doc
    assert "/path/to/pubmed-search-result-pdfs" in doc
    assert '"$MAMEY_DATA_ROOT/literature_candidate_new"' in doc
    assert "MAMEY_LITERATURE_CORPUS" in doc


def test_literature_guide_discloses_local_pdf_and_optional_reader_contract() -> None:
    doc = DOC.read_text(encoding="utf-8")
    helper = HELPER.read_text(encoding="utf-8")
    assert "local `*.pdf` files" in doc
    assert "python3 -m pip install pypdf" in doc
    assert "from pypdf import PdfReader" in helper
    assert "not a\n  network client" in doc


def test_corpus_import_refuses_existing_directory_and_preserves_outputs(tmp_path):
    import subprocess
    import sys

    import pytest

    pytest.importorskip("pypdf")
    inputs, corpus = tmp_path / "inputs", tmp_path / "corpus"
    inputs.mkdir()
    corpus.mkdir()
    artifact = corpus / "literature_corpus.jsonl"
    artifact.write_text("existing corpus")
    result = subprocess.run([sys.executable, str(HELPER), str(inputs), str(corpus)],
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert "Corpus output already exists" in result.stderr
    assert artifact.read_text() == "existing corpus"
    assert sorted(corpus.iterdir()) == [artifact]


def test_corpus_refuses_changed_source_before_creating_output(tmp_path, monkeypatch):
    import pytest

    pytest.importorskip("pypdf")
    from mamey.data.literature._corpus import pubmed_ingest

    inputs = tmp_path / "inputs"
    inputs.mkdir()
    pdf = inputs / "example.pdf"
    pdf.write_bytes(b"synthetic input")
    output = tmp_path / "corpus"

    def change_during_read(path):
        path.write_bytes(b"changed synthetic input")
        return ""

    monkeypatch.setattr(pubmed_ingest, "_pdf_text", change_during_read)
    with pytest.raises(ValueError, match="PDF changed during import"):
        pubmed_ingest.ingest(str(inputs), str(output))
    assert not output.exists()
