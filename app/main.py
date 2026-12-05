import asyncio, hashlib, hmac, os, threading, time, uuid, re
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, UploadFile, File, HTTPException, Query, Request, Depends
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from .db import DB
from .models import Correction
from .processing import parse
from .extraction import extract,group_units
from .search import search
from decimal import Decimal

EXTS={'.pdf','.jpg','.jpeg','.png','.tiff','.tif','.xlsx','.xls','.csv'}
MAX_SIZE=int(os.getenv('MAX_UPLOAD_MB','150'))*1024*1024
ROOT=Path(__file__).resolve().parent.parent

def process(db,job):
    id=job['id']
    try:
        units=parse(job['path'],job['ext'],lambda p:db.update(id,p));groups=group_units(units);results=[]
        for i,g in enumerate(groups):
            text='\n'.join(u.text for u in g);inv,evidence,method,notes=extract(text)
            for u in g:
                if u.confidence is not None and u.confidence<.80:notes.append(f'Low OCR confidence {u.confidence:.2f}: {u.source}')
                if not u.text.strip():notes.append(f'Unreadable unit: {u.source}')
            results.append((', '.join(u.source for u in g),text,inv,evidence,'+'.join(sorted(set(u.method for u in g)))+'/'+method,notes));db.update(id,75+int(24*(i+1)/len(groups)))
        db.finish(id,results)
    except Exception as e:
        # Keep internal filesystem paths and external service details out of API errors.
        msg='Legacy XLS requires xlrd (see setup)' if isinstance(e,ModuleNotFoundError) and e.name=='xlrd' else f'Processing failed ({type(e).__name__})'
        if isinstance(e,ValueError):msg=str(e)[:200]
        db.fail(id,msg)

def create_app(root=None,worker_count=2):
    db=DB(root or os.getenv('DATA_DIR',str(ROOT/'data')));stop=threading.Event();threads=[]
    @asynccontextmanager
    async def lifespan(app):
        # Single API instance owns workers. Requeue abandoned jobs after a process restart.
        with db.connect() as c:
            for r in c.execute("SELECT id FROM documents WHERE status='processing'").fetchall():
                c.execute("UPDATE documents SET status='queued',progress=0 WHERE id=?",(r['id'],));db.event(c,r['id'],'recovered')
        def worker():
            while not stop.is_set():
                job=db.claim()
                if job:process(db,job)
                else:stop.wait(.2)
        stop.clear()
        for i in range(worker_count):
            t=threading.Thread(target=worker,daemon=True,name=f'doc-worker-{i}');t.start();threads.append(t)
        yield
        stop.set()
        for t in threads:t.join(timeout=5)
    app=FastAPI(title='DocIntel API',version='1.0.0',lifespan=lifespan);app.state.db=db
    def auth(request:Request):
        key=os.getenv('DOCINTEL_API_KEY')
        if key and not hmac.compare_digest(request.headers.get('X-API-Key',''),key):raise HTTPException(401,'API key required')
    def public(r):return {k:v for k,v in r.items() if k!='path'}
    def get(id):
        r=db.row(id)
        if not r:raise HTTPException(404,'Document not found')
        return r
    @app.get('/api/health')
    def health():return {'status':'ok','workers':worker_count}
    @app.post('/api/documents',status_code=202,dependencies=[Depends(auth)])
    async def upload(files:list[UploadFile]=File(...)):
        if not 1<=len(files)<=25:raise HTTPException(400,'Upload 1 to 25 files per batch')
        accepted=[];rejected=[]
        for f in files:
            name=Path((f.filename or 'unnamed').replace('\\','/')).name[:250];ext=Path(name).suffix.lower();id=str(uuid.uuid4());path=db.root/'uploads'/(id+ext);size=0;sha=hashlib.sha256()
            try:
                if ext not in EXTS:raise ValueError('Unsupported file extension')
                with path.open('xb') as out:
                    while chunk:=await f.read(1024*1024):
                        size+=len(chunk)
                        if size>MAX_SIZE:raise ValueError('File exceeds size limit')
                        sha.update(chunk);out.write(chunk)
                if not size:raise ValueError('Empty file')
                with db.connect() as c:
                    now=time.time();c.execute('INSERT INTO documents(id,filename,ext,path,sha256,size,status,created,updated) VALUES (?,?,?,?,?,?,\'queued\',?,?)',(id,name,ext,str(path),sha.hexdigest(),size,now,now));db.event(c,id,'queued')
                accepted.append({'id':id,'filename':name,'status':'queued'})
            except ValueError as e:path.unlink(missing_ok=True);rejected.append({'filename':name,'error':str(e)})
            finally:await f.close()
        return {'accepted':accepted,'rejected':rejected}
    @app.get('/api/documents',dependencies=[Depends(auth)])
    def listing(status:str|None=None,limit:int=Query(100,ge=1,le=500),offset:int=Query(0,ge=0)):
        with db.connect() as c:
            rows=c.execute('SELECT d.*, (SELECT COUNT(*) FROM records WHERE document_id=d.id) AS record_count FROM documents d WHERE (? IS NULL OR status=?) ORDER BY created DESC LIMIT ? OFFSET ?',(status,status,limit,offset)).fetchall();return [public(dict(r)) for r in rows]
    @app.get('/api/documents/{id}',dependencies=[Depends(auth)])
    def detail(id:str):
        r=public(get(id));r['records']=db.records(id)
        with db.connect() as c:r['history']=[dict(x) for x in c.execute('SELECT created,event,detail FROM history WHERE document_id=? ORDER BY id',(id,))]
        return r
    @app.get('/api/documents/{id}/results',dependencies=[Depends(auth)])
    def results(id:str):get(id);return db.records(id)
    @app.patch('/api/documents/{id}/records/{rid}',dependencies=[Depends(auth)])
    def correction(id:str,rid:int,body:Correction):
        get(id)
        try:r=db.correct(id,rid,body)
        except ValueError as e:raise HTTPException(409,str(e))
        if not r:raise HTTPException(404,'Record not found')
        return r
    @app.post('/api/documents/{id}/retry',status_code=202,dependencies=[Depends(auth)])
    def retry(id:str):
        get(id)
        with db.connect() as c:
            r=c.execute("UPDATE documents SET status='queued',progress=0,error=NULL,updated=? WHERE id=? AND status='failed'",(time.time(),id))
            if not r.rowcount:raise HTTPException(409,'Only failed jobs may be retried')
            db.event(c,id,'retry')
        return {'id':id,'status':'queued'}
    @app.get('/api/search',dependencies=[Depends(auth)])
    def query(q:str=Query(min_length=1,max_length=200),mode:str=Query('keyword',pattern='^(keyword|semantic)$'),limit:int=Query(30,ge=1,le=100)):
        return search(db,q,mode,limit)
    @app.get('/api/compare',dependencies=[Depends(auth)])
    def compare(left:int,right:int):
        with db.connect() as c:
            rows=[c.execute('SELECT r.*,d.filename FROM records r JOIN documents d ON d.id=r.document_id WHERE r.id=?',(i,)).fetchone() for i in (left,right)]
        if not all(rows):raise HTTPException(404,'Record not found')
        a,b=[db.record(r) for r in rows];fields=[]
        for k,x in a['invoice'].items():
            y=b['invoice'][k]
            if k in ('subtotal','tax','total') and x is not None and y is not None:equal=abs(Decimal(x)-Decimal(y))<=Decimal('.01')
            elif k=='line_items':
                def canonical(items):return sorted(str(sorted((key,str(Decimal(v).normalize()) if key in ('quantity','amount','unit_price') and v is not None else str(v).casefold().strip()) for key,v in it.items())) for it in items)
                equal=canonical(x)==canonical(y)
            else:equal=str(x).casefold().strip()==str(y).casefold().strip()
            fields.append({'field':k,'left':x,'right':y,'status':'unknown' if x is None or y is None or (k=='line_items' and (not x or not y)) else ('match' if equal else 'mismatch')})
        return {'left':a['filename'],'right':b['filename'],'fields':fields,'verified':all(f['status']=='match' for f in fields)}
    app.mount('/ui',StaticFiles(directory=ROOT/'frontend'),name='ui')
    @app.get('/',include_in_schema=False)
    def home():return FileResponse(ROOT/'frontend'/'index.html')
    return app

app=create_app()
