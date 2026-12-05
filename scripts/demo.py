"""Actual Chromium browser smoke test and captioned walkthrough screenshots.
Use an exposed local function to the real in-process FastAPI TestClient; this also works
in environments where Chromium loopback connections are blocked by policy.
"""
import os,sys,time,json,tempfile
from pathlib import Path
from decimal import Decimal
from playwright.sync_api import sync_playwright
from fastapi.testclient import TestClient
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));dataset=ROOT/'evaluation'/'dataset';out=ROOT/'docs'/'demo';out.mkdir(parents=True,exist_ok=True)
from app.main import create_app
with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(tmp)) as api, sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':1080},device_scale_factor=1);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    # Run the real frontend against the real API using a local in-process bridge.
    # No external or loopback browser connection is used.
    def bridge(payload):
        kwargs={}
        if payload.get('files') is not None:
            kwargs['files']=[(f['field'],(f['name'],bytes(f['data']),f['type'] or 'application/octet-stream')) for f in payload['files']]
        elif payload.get('body') is not None:kwargs['content']=payload['body']
        res=api.request(payload['method'],payload['path'],headers=payload.get('headers',{}),**kwargs)
        return {'status':res.status_code,'body':res.text}
    page.expose_function('docintelBridge',bridge)
    shim="""<script>Object.defineProperty(window,'sessionStorage',{value:{getItem:()=>null,setItem:()=>{}}});window.fetch=async function(path,opts={}){let payload={path,method:opts.method||'GET',headers:opts.headers||{}};if(opts.body instanceof FormData){payload.files=[];for(const [field,f] of opts.body.entries()){payload.files.push({field,name:f.name,type:f.type,data:Array.from(new Uint8Array(await f.arrayBuffer()))})}}else if(opts.body)payload.body=opts.body;let r=await window.docintelBridge(payload);return {ok:r.status>=200&&r.status<300,status:r.status,statusText:String(r.status),json:async()=>JSON.parse(r.body),text:async()=>r.body}}</script>"""
    html=(ROOT/'frontend'/'index.html').read_text();html=html.replace('<link rel="stylesheet" href="/ui/style.css">','<style>'+(ROOT/'frontend'/'style.css').read_text()+'</style>')
    for script in ('vendor/react.production.min.js','vendor/react-dom.production.min.js','src/app.js'):
        html=html.replace('<script src="/ui/'+script+'"></script>','<script>'+(ROOT/'frontend'/script).read_text()+'</script>')
    html=html.replace('<div id="root"></div>','<div id="root"></div>'+shim)
    def snap(name):page.screenshot(path=str(out/(name+'.png')))
    page.set_content(html);page.get_by_text('Document overview').wait_for();snap('01_dashboard')
    page.locator('input[type=file]').set_input_files([str(dataset/n) for n in ('digital_4.pdf','digital_1.pdf','matching_copy.xlsx','ocr_7.png','broken.pdf')]);page.get_by_role('button',name='Upload & process').click();page.get_by_text('Queued 5 file(s).').wait_for();snap('02_upload')
    for _ in range(100):
        docs=api.get('/api/documents').json()
        if len(docs)>=5 and all(d['status'] in ('completed','failed') for d in docs):break
        page.wait_for_timeout(250)
    assert len(docs)>=5 and all(d['status'] in ('completed','failed') for d in docs)
    by={d['filename']:d for d in docs};page.get_by_text('digital_4.pdf',exact=True).first.click();page.get_by_text('Validation · 1 issue(s)').wait_for();snap('03_validation')
    inv=api.get('/api/documents/'+by['digital_4.pdf']['id']).json()['records'][0]['invoice'];page.locator('#total').fill(str(Decimal(inv['subtotal'])+Decimal(inv['tax'])));page.get_by_label('Correction reason').fill('Corrected using subtotal and tax');page.get_by_role('button',name='Save correction').click();page.get_by_text('Correction saved and validation rerun.').wait_for();page.get_by_text('No validation issues detected').wait_for();page.get_by_text('Document review',exact=True).scroll_into_view_if_needed();snap('04_corrected')
    page.get_by_label('Search query').fill('advisory');page.get_by_label('Search mode').select_option('semantic');page.get_by_role('button',name='Search',exact=True).click();page.get_by_text('search results',exact=False).wait_for();snap('05_search')
    ids=[api.get('/api/documents/'+by[n]['id']).json()['records'][0]['id'] for n in ('digital_1.pdf','matching_copy.xlsx')];page.get_by_label('Left record ID').fill(str(ids[0]));page.get_by_label('Right record ID').fill(str(ids[1]));page.get_by_role('button',name='Compare',exact=True).click();page.get_by_text('All fields match').wait_for();page.get_by_text('All fields match').scroll_into_view_if_needed();snap('06_compare')
    page.get_by_text('broken.pdf',exact=True).first.click();page.get_by_role('button',name='Retry failed job').wait_for();snap('07_failure');page.get_by_role('button',name='Retry failed job').click();page.wait_for_timeout(900);assert api.get('/api/documents/'+by['broken.pdf']['id']).json()['attempts']>=2;assert not errors,errors
    browser.close()
print('PASS: Chromium UI upload, extraction, review, correction, semantic search, PDF/Excel comparison, failed-job retry; no browser JavaScript errors. Requests routed to actual FastAPI app through TestClient.')
