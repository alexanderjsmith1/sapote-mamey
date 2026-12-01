import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile
import pytest


@pytest.fixture
def tool():
    p = Path(__file__).resolve().parents[1] / 'tools/figure_image_bindings.py'
    spec = importlib.util.spec_from_file_location('image_bindings', p)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def fixture(tmp_path, image=b'EXACT IMAGE', caption='Figure 3. Test caption', external=False):
    source = tmp_path / 'source.png'; source.write_bytes(b'EXACT IMAGE')
    reg = tmp_path / 'registry.json'
    reg.write_text(json.dumps([dict(figure_id='chapter2_fig3', image_path='source.png',
        sha256=hashlib.sha256(source.read_bytes()).hexdigest(), caption_label='Figure 3')]))
    doc = tmp_path / 'document.docx'
    with zipfile.ZipFile(doc, 'w') as z:
        z.writestr('word/document.xml', f'''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body><w:p><w:r><w:drawing><a:blip r:embed="rId1"/></w:drawing></w:r></w:p><w:p><w:r><w:t>{caption}</w:t></w:r></w:p></w:body></w:document>''')
        mode = ' TargetMode="External"' if external else ''
        target = 'https://example.invalid/image.png' if external else 'media/image1.png'
        z.writestr('word/_rels/document.xml.rels', f'''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="{target}"{mode}/></Relationships>''')
        z.writestr('word/media/image1.png', image)
    return doc, reg


def test_exact_match_binds_image_caption_and_sources(tool, tmp_path):
    doc, reg = fixture(tmp_path)
    registry, source = tool.load_registry(reg)
    result = tool.audit_docx(doc, registry)
    assert result['status'] == 'MATCHED_BODY_IMAGES'
    assert result['images'][0]['figure_ids'] == ['chapter2_fig3']
    assert result['images'][0]['caption_matches'] == ['chapter2_fig3']
    assert source['sha256'] == hashlib.sha256(reg.read_bytes()).hexdigest()


def test_wrong_image_under_same_caption_is_not_matched(tool, tmp_path):
    doc, reg = fixture(tmp_path, image=b'STALE IMAGE')
    registry, _ = tool.load_registry(reg)
    assert tool.audit_docx(doc, registry)['images'][0]['status'] == 'UNREGISTERED'


def test_caption_label_prefix_collision(tool, tmp_path):
    doc, reg = fixture(tmp_path, caption='Figure 30. Different figure')
    registry, _ = tool.load_registry(reg)
    assert tool.audit_docx(doc, registry)['images'][0]['status'] == 'CAPTION_LABEL_MISMATCH'


def test_source_drift_refused(tool, tmp_path):
    _, reg = fixture(tmp_path)
    (tmp_path / 'source.png').write_bytes(b'NEW BYTES')
    with pytest.raises(ValueError, match='source image hash changed'):
        tool.load_registry(reg)


def test_external_image_not_fetched_or_passed(tool, tmp_path):
    doc, reg = fixture(tmp_path, external=True)
    registry, _ = tool.load_registry(reg)
    result = tool.audit_docx(doc, registry)
    assert result['status'] == 'HOLD'
    assert result['images'][0]['status'] == 'EXTERNAL_IMAGE_NOT_CHECKED'


def test_duplicate_registry_ids_held(tool, tmp_path):
    _, reg = fixture(tmp_path)
    rows = json.loads(reg.read_text()); reg.write_text(json.dumps(rows * 2))
    with pytest.raises(ValueError, match='duplicate figure ID'):
        tool.load_registry(reg)
