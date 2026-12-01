"""Registry source claims cannot silently select duplicate decoded JSON fields."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('registry_packet_helpers',ROOT/'tests/test_467_image_target_resolution.py')
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)


@pytest.fixture
def tool():
    spec=importlib.util.spec_from_file_location('registry_unique_under_test',ROOT/'tools/figure_image_bindings.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def packet(tmp_path):
    doc,path=helper.packet(tmp_path)
    row=json.loads(path.read_text())[0]
    (tmp_path/'other.bin').write_bytes((tmp_path/'source.bin').read_bytes())
    return doc,path,row


def encode(pairs,last_key=None,extra=None):
    fields=[json.dumps(k)+':'+json.dumps(v) for k,v in pairs]
    if last_key is not None:fields[-1]=last_key+':'+json.dumps(pairs[-1][1])
    if extra:fields.append(extra)
    return '[{'+','.join(fields)+'}]'


@pytest.mark.parametrize('field',['figure_id','image_path','sha256','caption_label'])
@pytest.mark.parametrize('reverse',[False,True])
def test_duplicate_source_fields_refused_in_both_orders(tool,tmp_path,field,reverse):
    _,path,row=packet(tmp_path)
    if field=='caption_label':row[field]='Figure 3'
    other={'figure_id':'other_figure','image_path':'other.bin','sha256':'0'*64,'caption_label':'Figure 4'}[field]
    pairs=[(k,v) for k,v in row.items() if k!=field]
    values=[other,row[field]]
    if reverse:values.reverse()
    pairs.extend((field,value) for value in values);path.write_text(encode(pairs));before=path.read_bytes()
    with pytest.raises(ValueError,match='duplicate registry field'):tool.load_registry(path)
    assert path.read_bytes()==before


@pytest.mark.parametrize('field,encoded_tail',[('figure_id','figure'+chr(92)+'u005fid'),('sha256','sha25'+chr(92)+'u0036')])
def test_escaped_decoded_duplicate_is_refused(tool,tmp_path,field,encoded_tail):
    _,path,row=packet(tmp_path);pairs=list(row.items())+[(field,row[field])]
    path.write_text(encode(pairs,last_key='"'+encoded_tail+'"'))
    with pytest.raises(ValueError,match='duplicate registry field'):tool.load_registry(path)


def test_identical_repeated_value_is_still_a_duplicate_field(tool,tmp_path):
    _,path,row=packet(tmp_path);path.write_text(encode(list(row.items())+[('figure_id',row['figure_id'])]))
    with pytest.raises(ValueError,match='duplicate registry field'):tool.load_registry(path)


def test_nested_unknown_metadata_cannot_hide_duplicate_fields(tool,tmp_path):
    _,path,row=packet(tmp_path);path.write_text(encode(list(row.items()),extra='"metadata":{"note":1,"note":2}'))
    with pytest.raises(ValueError,match='duplicate registry field'):tool.load_registry(path)


def test_cli_refuses_ambiguous_registry_before_match_json(tool,tmp_path,capsys):
    doc,path,row=packet(tmp_path);path.write_text(encode(list(row.items())+[('figure_id','other_figure')]))
    assert tool.main([str(doc),'--registry',str(path)])==2
    result=capsys.readouterr();assert result.out=='' and 'duplicate registry field' in result.err


def test_same_hash_different_unique_ids_remain_supported(tool,tmp_path):
    doc,path,row=packet(tmp_path);path.write_text(json.dumps([row,dict(row,figure_id='other_figure')]))
    registry,source=tool.load_registry(path);result=tool.audit_docx(doc,registry)
    assert result['status']=='MATCHED_BODY_IMAGES'
    assert result['images'][0]['figure_ids']==['figure_resource','other_figure']
    assert source['sha256']==hashlib.sha256(path.read_bytes()).hexdigest()


def test_case_distinct_unknown_keys_are_not_conflated(tool,tmp_path):
    _,path,row=packet(tmp_path);row.update(Figure_id='annotation',metadata={'note':'a','Note':'b'})
    path.write_text(json.dumps([row]));assert tool.load_registry(path)[0]


def test_unique_unicode_metadata_is_preserved_without_changing_receipt_hash(tool,tmp_path):
    _,path,row=packet(tmp_path);row['metadata']={'métadonnée':'α','note':'β'}
    path.write_text(json.dumps([row],ensure_ascii=False));before=path.read_bytes()
    registry,source=tool.load_registry(path)
    assert next(iter(registry.values()))[0]['metadata']==row['metadata']
    assert source['sha256']==hashlib.sha256(before).hexdigest() and path.read_bytes()==before


def test_existing_duplicate_figure_id_rows_remain_held(tool,tmp_path):
    _,path,row=packet(tmp_path);path.write_text(json.dumps([row,row]))
    with pytest.raises(ValueError,match='duplicate figure ID'):tool.load_registry(path)
