"""Generated GenBank ZIPs exercise actual parser/stager calls without searches."""
import importlib.util
import io
from pathlib import Path
import zipfile
import pytest

pytest.importorskip("Bio")

from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqRecord import SeqRecord
from Bio.SeqFeature import SeqFeature, FeatureLocation

@pytest.fixture
def tool():
    p=Path(__file__).resolve().parents[1]/'tools/blastp_crawl/stage_bgc_queries.py'
    spec=importlib.util.spec_from_file_location('stager_qualifiers',p)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def archive(tmp_path,kind,key,values):
    def cds(locus):
        return SeqFeature(FeatureLocation(0,24),type='CDS',qualifiers={'locus_tag':[locus],'translation':['MPEPTIDE'],'gene_kind':['biosynthetic']})
    def record():
        r=SeqRecord(Seq('ATG'*40),id='contig_one',name='contig_one',description='generated test')
        r.annotations['molecule_type']='DNA';return r
    r=record();region_gene=cds('inside_gene');r.features=[SeqFeature(FeatureLocation(0,120),type='region',qualifiers={'region_number':['1'],'product':['other']}),region_gene]
    whole=record();outside_gene=cds('outside_gene');whole.features=[outside_gene]
    selected=region_gene if kind=='region' else outside_gene
    selected.qualifiers[key]=values
    path=tmp_path/'generated.zip'
    with zipfile.ZipFile(path,'w') as z:
        for name,rec in [('contig_one.region001.gbk',r),('whole.gbk',whole)]:
            buf=io.StringIO();SeqIO.write([rec],buf,'genbank');z.writestr(name,buf.getvalue())
    return path

def requested(kind):
    return None if kind=='region' else [['outside_gene','BGC001','contig_one']]

@pytest.mark.parametrize('kind',['region','genome'])
@pytest.mark.parametrize('key',['locus_tag','translation'])
@pytest.mark.parametrize('reverse',[False,True])
def test_conflicting_qualifiers_never_select_first(tool,tmp_path,kind,key,reverse):
    first='inside_gene' if kind=='region' else 'outside_gene'
    values=[first,'different_gene'] if key=='locus_tag' else ['MPEPTIDE','MDECOY']
    if reverse:values.reverse()
    path=archive(tmp_path,kind,key,values)
    with pytest.raises(ValueError,match='IDENTITY_HOLD'):
        tool.plan(path,'TEST',loci_rows=requested(kind))

@pytest.mark.parametrize('kind',['region','genome'])
@pytest.mark.parametrize('key',['locus_tag','translation'])
def test_cli_conflict_holds_before_any_output(tool,tmp_path,capsys,kind,key):
    first='inside_gene' if kind=='region' else 'outside_gene'
    values=[first,'different_gene'] if key=='locus_tag' else ['MPEPTIDE','MDECOY']
    path=archive(tmp_path,kind,key,values);out=tmp_path/'queue'
    args=['--zip',str(path),'--strain','TEST','--out',str(out),'--write']
    if kind=='genome':
        loci=tmp_path/'loci.tsv';loci.write_text('outside_gene\tBGC001\tcontig_one\n');args+=['--loci',str(loci)]
    assert tool.main(args)==2
    assert not out.exists()
    assert 'IDENTITY_HOLD' in capsys.readouterr().err

@pytest.mark.parametrize('kind',['region','genome'])
@pytest.mark.parametrize('key',['locus_tag','translation'])
def test_agreeing_duplicates_preserve_existing_space_handling(tool,tmp_path,kind,key):
    first='inside_gene' if kind=='region' else 'outside_gene'
    values=[first,first] if key=='locus_tag' else ['MPEPTIDE','M P E P T I D E']
    path=archive(tmp_path,kind,key,values)
    rows,missing=tool.plan(path,'TEST',loci_rows=requested(kind))
    assert rows==[('BGC001','contig_one','region001' if kind=='region' else '',first,'MPEPTIDE')]
    assert not missing
