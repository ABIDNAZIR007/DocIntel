import sys,os,time,json,csv,statistics,platform,tempfile
from pathlib import Path
from decimal import Decimal
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.fixtures import generate,pdf,invoice
from app.main import create_app
from fastapi.testclient import TestClient


def norm(k,v):
    if v is None:return None
    if k in ('subtotal','tax','total','quantity','unit_price','amount'):return Decimal(str(v)).normalize()
    if k=='line_items':return [{a:norm(a,b) for a,b in x.items()} for x in v]
    return str(v).strip().casefold()

def wait(c,id):
    end=time.monotonic()+180
    while time.monotonic()<end:
        d=c.get('/api/documents/'+id).json()
        if d['status'] in ('completed','failed'):return d
        time.sleep(.05)
    raise TimeoutError(id)

def main():
    os.environ.pop('LLM_API_KEY',None)
    dataset=ROOT/'evaluation'/'dataset';labels=generate(dataset);rows=[];fields={};errors=[];allcorrect=allfields=0
    with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(tmp,worker_count=2)) as c:
        for name,label in labels.items():
            start=time.perf_counter();u=c.post('/api/documents',files={'files':(name,(dataset/name).read_bytes())});id=u.json()['accepted'][0]['id'];d=wait(c,id);elapsed=time.perf_counter()-start
            count=correct=0;actual=d['records'];truth=label['records']
            for i,expected in enumerate(truth):
                observed=actual[i]['invoice'] if i<len(actual) else {}
                for key,val in expected.items():
                    ok=key in observed and norm(key,observed[key])==norm(key,val);count+=1;correct+=int(ok);fields.setdefault(key,[0,0]);fields[key][0]+=int(ok);fields[key][1]+=1
                    if not ok:errors.append({'file':name,'record':i,'field':key,'expected':val,'actual':observed.get(key)})
            if len(actual)>len(truth):
                extra=(len(actual)-len(truth))*9;count+=extra
            allcorrect+=correct;allfields+=count
            rows.append({'file':name,'format':label['kind'],'expected_status':label['expected_status'],'status':d['status'],'expected_records':len(truth),'actual_records':len(actual),'correct_fields':correct,'scored_fields':count,'seconds':round(elapsed,3),'review_records':sum(r['review_required'] for r in actual)})
        # 1000-page digital PDF: measure separately, with 1000 distinct invoice IDs.
        large=Path(tmp)/'1000_pages.pdf';pdf(large,[invoice(i) for i in range(1001,2001)]);start=time.perf_counter();u=c.post('/api/documents',files={'files':(large.name,large.read_bytes())});d=wait(c,u.json()['accepted'][0]['id']);large_result={'pages':1000,'records':len(d['records']),'status':d['status'],'seconds':round(time.perf_counter()-start,3),'bytes':large.stat().st_size}
    n=len(rows);completed=sum(x['status']=='completed' for x in rows);failed=sum(x['status']=='failed' for x in rows);valid=[r for r in rows if r['expected_status']=='completed'];valid_success=sum(x['status']=='completed' for x in valid);times=[x['seconds'] for x in rows]
    report={'dataset':'deterministic synthetic invoices + corrupt controls','environment':{'python':platform.python_version(),'platform':platform.platform(),'cpu_count':os.cpu_count(),'llm':'disabled (no credential required)'},'documents':n,'valid_documents':len(valid),'completed':completed,'failed':failed,'success_rate':completed/n,'failure_rate':failed/n,'valid_success_rate':valid_success/len(valid),'expected_status_accuracy':sum(x['status']==x['expected_status'] for x in rows)/n,'correct_fields':allcorrect,'scored_fields':allfields,'extraction_accuracy':allcorrect/allfields,'mean_seconds':statistics.mean(times),'median_seconds':statistics.median(times),'per_field':{k:{'correct':v[0],'total':v[1],'accuracy':v[0]/v[1]} for k,v in fields.items()},'large_pdf':large_result,'errors':errors,'per_document':rows}
    (ROOT/'evaluation'/'metrics.json').write_text(json.dumps(report,indent=2));
    with (ROOT/'evaluation'/'per_document.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print(json.dumps({k:v for k,v in report.items() if k not in ('per_document','errors','per_field')},indent=2));print('Errors:',json.dumps(errors,indent=2))
if __name__=='__main__':main()
