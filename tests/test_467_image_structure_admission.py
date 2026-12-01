"""Refuse ambiguous body/root selection before claiming matched body images."""
import copy
import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import pytest

ROOT=Path(__file__).resolve().parents[1]
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
REL='http://schemas.openxmlformats.org/package/2006/relationships'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
spec=importlib.util.spec_from_file_location('structure_packet_helpers',ROOT/'tests/test_467_image_target_resolution.py')
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)


@pytest.fixture
def tool():
    spec=importlib.util.spec_from_file_location('image_structure_under_test',ROOT/'tools/figure_image_bindings.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod


def packet(tmp_path,case):
    original,registry=helper.packet(tmp_path)
    with zipfile.ZipFile(original) as archive:parts={n:archive.read(n) for n in archive.namelist()}
    document=ET.fromstring(parts['word/document.xml'])
    relationships=ET.fromstring(parts['word/_rels/document.xml.rels'])
    body=document.find('{'+W+'}body')
    if case.startswith('document_root:'):document.tag=case.split(':',1)[1]
    elif case.startswith('relationships_root:'):relationships.tag=case.split(':',1)[1]
    elif case.startswith('second_body:'):
        other=copy.deepcopy(body);kind=case.split(':',1)[1]
        if kind=='empty':other.clear()
        if kind=='unregistered':
            for element in other.iter():
                if '{'+R+'}embed' in element.attrib:element.set('{'+R+'}embed','extra')
            rel=copy.deepcopy(relationships[0]);rel.set('Id','extra');rel.set('Target','media/extra.bin');relationships.append(rel)
            parts['word/media/extra.bin']=b'UNREGISTERED SYNTHETIC RESOURCE'
        document.append(other)
    elif case=='no_body':document.remove(body)
    elif case=='missing_id':relationships[0].attrib.pop('Id')
    elif case.startswith('duplicate_id:'):
        kind=case.split(':',1)[1];other=copy.deepcopy(relationships[0])
        if kind=='other':other.set('Target','media/other.bin')
        if kind=='unused':relationships[0].set('Id','unused');other.set('Id','unused')
        relationships.append(other)
    parts['word/document.xml']=ET.tostring(document,encoding='utf-8')
    parts['word/_rels/document.xml.rels']=ET.tostring(relationships,encoding='utf-8')
    doc=tmp_path/'structure.docx'
    with zipfile.ZipFile(doc,'w') as archive:
        for name,data in parts.items():archive.writestr(name,data)
    return doc,registry


BAD=['document_root:{'+W+'}wrapper','document_root:document','document_root:{urn:wrong}document',
     'relationships_root:{'+REL+'}Wrapper','relationships_root:Relationships',
     'relationships_root:{urn:wrong}Relationships',
     'second_body:empty','second_body:registered','second_body:unregistered']


@pytest.mark.parametrize('case',BAD)
def test_untrusted_root_or_multiple_bodies_are_refused(tool,tmp_path,case):
    doc,path=packet(tmp_path,case);registry,_=tool.load_registry(path);before=doc.read_bytes()
    with pytest.raises(ValueError,match='DOCX_HOLD'):tool.audit_docx(doc,registry)
    assert doc.read_bytes()==before


@pytest.mark.parametrize('case',['relationships_root:{'+REL+'}Wrapper','second_body:unregistered'])
def test_cli_refuses_before_printing_match_json(tool,tmp_path,capsys,case):
    doc,path=packet(tmp_path,case);before=doc.read_bytes()
    assert tool.main([str(doc),'--registry',str(path)])==2
    result=capsys.readouterr();assert result.out=='' and 'DOCX_HOLD' in result.err
    assert doc.read_bytes()==before


@pytest.mark.parametrize('case',['duplicate_id:same','duplicate_id:other','duplicate_id:unused','missing_id'])
def test_existing_missing_duplicate_id_guards_remain(tool,tmp_path,case):
    doc,path=packet(tmp_path,case);registry,_=tool.load_registry(path)
    with pytest.raises(ValueError,match='relationship ID'):tool.audit_docx(doc,registry)


def test_prefix_independent_valid_roots_still_match(tool,tmp_path):
    doc,path=packet(tmp_path,'serialize');registry,_=tool.load_registry(path)
    result=tool.audit_docx(doc,registry)
    assert result['status']=='MATCHED_BODY_IMAGES' and len(result['images'])==1


def test_existing_missing_body_hold_remains(tool,tmp_path):
    doc,path=packet(tmp_path,'no_body');registry,_=tool.load_registry(path)
    with pytest.raises(ValueError,match='DOCX_HOLD'):tool.audit_docx(doc,registry)
