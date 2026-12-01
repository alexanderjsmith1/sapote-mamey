"""Resolve internal image parts and reject ambiguous or unsupported targets."""
import hashlib
import importlib.util
import json
from pathlib import Path
from xml.sax.saxutils import quoteattr
import zipfile
import pytest

ROOT = Path(__file__).resolve().parents[1]
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location('target_binding_under_test', ROOT / 'tools/figure_image_bindings.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def packet(tmp_path, target='media/plot.png', member='word/media/plot.png', mode=None,
           uppercase_xml=False, duplicate=None):
    image = b'BOUND IMAGE RESOURCE'
    source = tmp_path / 'source.bin'
    source.write_bytes(image)
    registry = tmp_path / 'registry.json'
    registry.write_text(json.dumps([dict(figure_id='figure_resource', image_path='source.bin',
        sha256=hashlib.sha256(image).hexdigest())]))
    body = f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="{R}"><w:body><w:p><w:r><w:drawing><a:blip r:embed="image"/></w:drawing></w:r></w:p></w:body></w:document>'
    mode_attr = '' if mode is None else ' TargetMode=' + quoteattr(mode)
    rels = f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="image" Type="{R}/image" Target={quoteattr(target)}{mode_attr}/></Relationships>'
    doc = tmp_path / 'targets.docx'
    with zipfile.ZipFile(doc, 'w') as archive:
        archive.writestr('WORD/DOCUMENT.XML' if uppercase_xml else 'word/document.xml', body)
        archive.writestr('WORD/_RELS/DOCUMENT.XML.RELS' if uppercase_xml else 'word/_rels/document.xml.rels', rels)
        archive.writestr(member, image)
        if duplicate == 'image': archive.writestr('WORD/MEDIA/PLOT.PNG', b'CONFLICTING RESOURCE')
        if duplicate == 'document': archive.writestr('WORD/DOCUMENT.XML', body)
    return doc, registry


@pytest.mark.parametrize('target,member', [
    ('media/PLOT.PNG', 'word/media/plot.png'),
    ('MEDIA/plot.png', 'word/media/plot.png'),
    ('/assets/plot.png', 'assets/plot.png'),
    ('../assets/plot.png', 'assets/plot.png'),
    ('media/plot%20one.png', 'word/media/plot%20one.png'),
    ('./media/plot.png', 'word/media/plot.png'),
    ('MEDIA/PLOT%20ONE.PNG', 'word/media/plot%20one.png'),
])
def test_supported_internal_part_target_binds(tool, tmp_path, target, member):
    doc, path = packet(tmp_path, target, member)
    registry, _ = tool.load_registry(path)
    result = tool.audit_docx(doc, registry)
    assert result['status'] == 'MATCHED_BODY_IMAGES'
    assert result['images'][0]['media'] == member


def test_required_xml_parts_use_the_same_case_comparison(tool, tmp_path):
    doc, path = packet(tmp_path, uppercase_xml=True)
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'MATCHED_BODY_IMAGES'


@pytest.mark.parametrize('duplicate', ['image', 'document'])
def test_equivalent_part_names_are_refused(tool, tmp_path, duplicate):
    doc, path = packet(tmp_path, duplicate=duplicate)
    registry, _ = tool.load_registry(path)
    with pytest.raises(ValueError, match='equivalent part names'):
        tool.audit_docx(doc, registry)


@pytest.mark.parametrize('mode', ['external', 'Unknown'])
def test_unknown_target_mode_cannot_be_treated_as_internal(tool, tmp_path, mode):
    doc, path = packet(tmp_path, mode=mode)
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'


@pytest.mark.parametrize('target,member', [
    ('//word/media/plot.png', 'word/media/plot.png'),
    ('media//plot.png', 'word/media/plot.png'),
    ('media/plot%ZZ.png', 'word/media/plot%ZZ.png'),
    ('media/plot.png?x', 'word/media/plot.png?x'),
    ('media/plot.png#x', 'word/media/plot.png#x'),
    ('media/plot one.png', 'word/media/plot one.png'),
    ('media/plot\\one.png', 'word/media/plot\\one.png'),
])
def test_unsupported_target_is_not_normalized_into_a_match(tool, tmp_path, target, member):
    doc, path = packet(tmp_path, target, member)
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'


def test_missing_target_remains_a_hold(tool, tmp_path):
    doc, path = packet(tmp_path, target='')
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'
