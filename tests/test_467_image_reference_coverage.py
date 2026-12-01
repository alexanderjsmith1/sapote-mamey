"""Every supported body-image reference must be checked, including SVG extensions."""
import hashlib
import importlib.util
import json
from pathlib import Path
import zipfile
import pytest

ROOT = Path(__file__).resolve().parents[1]
NS_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
SVG = 'http://schemas.microsoft.com/office/drawing/2016/SVG/main'


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location('reference_binding_under_test', ROOT / 'tools/figure_image_bindings.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def packet(tmp_path, extension='', extra_rels='', register_svg=False, base_extra='', image_type=None):
    png, svg = b'PNG FALLBACK BYTES', b'<svg xmlns="http://www.w3.org/2000/svg"><text>Separate resource</text></svg>'
    (tmp_path / 'source.png').write_bytes(png)
    (tmp_path / 'source.svg').write_bytes(svg)
    rows = [dict(figure_id='figure_png', image_path='source.png', sha256=hashlib.sha256(png).hexdigest())]
    if register_svg:
        rows.append(dict(figure_id='figure_svg', image_path='source.svg', sha256=hashlib.sha256(svg).hexdigest()))
    registry = tmp_path / 'registry.json'
    registry.write_text(json.dumps(rows))
    doc = tmp_path / 'reference.docx'
    image_type = image_type or NS_R + '/image'
    with zipfile.ZipFile(doc, 'w') as archive:
        archive.writestr('word/document.xml', f'''<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="{NS_R}" xmlns:asvg="{SVG}" xmlns:future="urn:synthetic-unknown-image"><w:body><w:p><w:r><w:drawing><a:blip r:embed="png" {base_extra}>{extension}</a:blip></w:drawing></w:r></w:p></w:body></w:document>''')
        archive.writestr('word/_rels/document.xml.rels', f'''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="png" Type="{image_type}" Target="media/image.png"/>{extra_rels}</Relationships>''')
        archive.writestr('word/media/image.png', png)
        archive.writestr('word/media/image.svg', svg)
    return doc, registry


@pytest.mark.parametrize('mode', ['unregistered', 'missing', 'external'])
def test_svg_cannot_be_hidden_by_a_matched_png(tool, tmp_path, mode):
    extension = '<a:extLst><a:ext uri="svg-test"><asvg:svgBlip r:embed="svg"/></a:ext></a:extLst>'
    rel = '' if mode == 'missing' else f'<Relationship Id="svg" Type="{NS_R}/image" Target="media/image.svg"/>'
    if mode == 'external':
        rel = f'<Relationship Id="svg" Type="{NS_R}/image" TargetMode="External" Target="https://example.invalid/image.svg"/>'
    doc, path = packet(tmp_path, extension, rel)
    registry, _ = tool.load_registry(path)
    result = tool.audit_docx(doc, registry)
    assert result['status'] == 'HOLD'
    assert any(r['relationship_id'] == 'svg' for r in result['images'])


def test_both_registered_svg_and_fallback_are_bound(tool, tmp_path):
    ext = '<a:extLst><a:ext uri="svg-test"><asvg:svgBlip r:embed="svg"/></a:ext></a:extLst>'
    rel = f'<Relationship Id="svg" Type="{NS_R}/image" Target="media/image.svg"/>'
    doc, path = packet(tmp_path, ext, rel, register_svg=True)
    registry, _ = tool.load_registry(path)
    result = tool.audit_docx(doc, registry)
    assert result['status'] == 'MATCHED_BODY_IMAGES'
    assert {r['relationship_id'] for r in result['images']} == {'png', 'svg'}


def test_second_link_reference_is_not_ignored(tool, tmp_path):
    rel = f'<Relationship Id="external" Type="{NS_R}/image" TargetMode="External" Target="https://example.invalid/image.png"/>'
    doc, path = packet(tmp_path, extra_rels=rel, base_extra='r:link="external"')
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'


def test_unknown_image_reference_form_is_an_explicit_hold(tool, tmp_path):
    ext = '<a:extLst><a:ext uri="future-test"><future:image r:embed="other"/></a:ext></a:extLst>'
    rel = f'<Relationship Id="other" Type="{NS_R}/image" Target="media/image.svg"/>'
    doc, path = packet(tmp_path, ext, rel, register_svg=True)
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'


def test_unknown_relationship_type_is_not_an_image_match(tool, tmp_path):
    doc, path = packet(tmp_path, image_type='urn:unrecognized/image')
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'


def test_svg_second_link_is_checked_even_when_both_embeds_match(tool, tmp_path):
    ext = '<a:extLst><a:ext uri="svg-test"><asvg:svgBlip r:embed="svg" r:link="external"/></a:ext></a:extLst>'
    rel = f'<Relationship Id="svg" Type="{NS_R}/image" Target="media/image.svg"/><Relationship Id="external" Type="{NS_R}/image" TargetMode="External" Target="https://example.invalid/image.svg"/>'
    doc, path = packet(tmp_path, ext, rel, register_svg=True)
    registry, _ = tool.load_registry(path)
    assert tool.audit_docx(doc, registry)['status'] == 'HOLD'
