import os,time,io,pytest
from pathlib import Path
from decimal import Decimal
from fastapi.testclient import TestClient
from app.main import create_app
from app.processing import parse
from app.extraction import rules,extract,group_units
from app.models import Invoice,Item
from app.validation import validate
from scripts.fixtures import generate,invoice,lines

@pytest.fixture(scope='module')
def fixtures(tmp_path_factory):
    p=tmp_path_factory.mktemp('fixtures');return p,generate(p)

def wait(c,id):
    for _ in range(400):
        d=c.get('/api/documents/'+id).json()
        if d['status'] in ('completed','failed'):return d
        time.sleep(.05)
    pytest.fail('worker timed out')

def send(c,path):
    r=c.post('/api/documents',files={'files':(path.name,path.read_bytes())});assert r.status_code==202;return wait(c,r.json()['accepted'][0]['id'])

@pytest.mark.parametrize('name,ext,count,method',[('digital_1.pdf','.pdf',1,'digital'),('multi_page.pdf','.pdf',2,'digital'),('scanned.pdf','.pdf',1,'ocr'),('ocr_7.png','.png',1,'ocr'),('ocr_8.jpg','.jpg',1,'ocr'),('multi_frame.tiff','.tiff',2,'ocr'),('multi_sheet.xlsx','.xlsx',2,'spreadsheet'),('register.csv','.csv',2,'spreadsheet')])
def test_parsers(fixtures,name,ext,count,method):
    p,_=fixtures;units=parse(p/name,ext);assert len(units)==count;assert all(u.method==method for u in units);assert all('Invoice' in u.text for u in units)

def test_xls(fixtures):
    pytest.importorskip('xlrd');pytest.importorskip('xlwt');p,_=fixtures;assert 'Invoice' in parse(p/'legacy.xls','.xls')[0].text

@pytest.mark.parametrize('name,ext',[('broken.pdf','.pdf'),('broken.xlsx','.xlsx'),('broken.png','.png')])
def test_corrupt(fixtures,name,ext):
    with pytest.raises(Exception):parse(fixtures[0]/name,ext)

def test_extraction_and_validation(monkeypatch):
    monkeypatch.delenv('LLM_API_KEY',raising=False);inv,evidence,method,notes=extract('\n'.join(lines(invoice(1))));assert inv.invoice_number=='INV-0001';assert inv.total==Decimal('85.8');assert inv.line_items[0].description=='Consulting';assert not validate(inv);assert method=='rules';assert evidence['total']

def test_missing_ambiguous():
    inv,_=rules('Invoice Number: X1\nInvoice Date: 01/02/2026\nTotal: $25\nTotal: $26');assert inv.invoice_date is None and inv.total is None and inv.currency is None;assert validate(inv)

def test_mismatches():
    inv=Invoice(subtotal=10,tax=2,total=15,line_items=[Item(description='X',quantity=2,unit_price=4,amount=9)]);codes={x['code'] for x in validate(inv)};assert {'total_mismatch','item_mismatch','subtotal_mismatch','missing'}<=codes

def test_grouping(fixtures):
    p,_=fixtures;assert len(group_units(parse(p/'multi_page.pdf','.pdf')))==2

def test_api_flow(tmp_path,fixtures,monkeypatch):
    monkeypatch.delenv('DOCINTEL_API_KEY',raising=False);monkeypatch.delenv('LLM_API_KEY',raising=False);p,_=fixtures
    with TestClient(create_app(tmp_path)) as c:
        assert c.get('/api/health').json()['status']=='ok';assert c.get('/').status_code==200;assert c.get('/api/documents/missing').status_code==404
        a=send(c,p/'digital_1.pdf');b=send(c,p/'matching_copy.xlsx');assert a['status']==b['status']=='completed'
        a=c.get('/api/documents/'+a['id']).json();r=a['records'][0];t=b['records'][0];assert any(i['code']=='duplicate_invoice' for i in r['issues']);assert c.get(f'/api/compare?left={r["id"]}&right={t["id"]}').json()['verified'];assert c.get('/api/search?q=INV-0001').json();assert c.get('/api/search?q=advisory&mode=semantic').json()
        payload={'invoice':dict(r['invoice'],total='1000'),'version':r['version'],'reason':'Corrected test value'};url=f'/api/documents/{a["id"]}/records/{r["id"]}';res=c.patch(url,json=payload);assert res.status_code==200;assert any(i['code']=='total_mismatch' for i in res.json()['issues']);assert c.patch(url,json=payload).status_code==409;assert not c.get(f'/api/compare?left={r["id"]}&right={t["id"]}').json()['verified'];assert c.post('/api/documents/'+a['id']+'/retry').status_code==409
        bad=send(c,p/'broken.pdf');assert bad['status']=='failed';assert c.post('/api/documents/'+bad['id']+'/retry').status_code==202;assert wait(c,bad['id'])['attempts']==2
        r=c.post('/api/documents',files=[('files',('malware.exe',b'abc')),('files',('empty.pdf',b''))]);assert len(r.json()['rejected'])==2

def test_auth(tmp_path,monkeypatch):
    monkeypatch.setenv('DOCINTEL_API_KEY','test-secret');
    with TestClient(create_app(tmp_path)) as c:
        assert c.get('/api/documents').status_code==401;assert c.get('/api/documents',headers={'X-API-Key':'test-secret'}).status_code==200

def test_llm_evidence_guard(monkeypatch):
    from types import SimpleNamespace
    import sys,json
    openai=SimpleNamespace(OpenAI=None)
    monkeypatch.setitem(sys.modules,'openai',openai)
    monkeypatch.setenv('LLM_API_KEY','fake-test-key')
    def complete(**kwargs):
        assert 'JSON schema:' in kwargs['messages'][0]['content']
        candidate={'invoice_number':'X1','customer_name':'Invented Customer','total':'9999','currency':'USD'}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(candidate)))])
    monkeypatch.setattr(openai,'OpenAI',lambda **kwargs:SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=complete))))
    inv,evidence,method,notes=extract('Invoice Number: X1\nTotal: 10\nCurrency: USD')
    assert method=='hybrid' and inv.customer_name is None and inv.total==Decimal('10') and len(notes)==2
