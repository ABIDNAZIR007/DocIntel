"""FTS5 keyword search plus local LSA/synonym semantic retrieval."""
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics.pairwise import cosine_similarity
GROUPS=[('invoice','bill','receipt','statement'),('supplier','vendor','seller','merchant'),('customer','buyer','client','purchaser'),('tax','vat','gst','levy'),('total','amount','cost','price','payable','payment'),('computer','laptop','notebook','pc'),('shipping','delivery','freight','transport'),('consulting','advisory','consultancy'),('software','application','program')]

def expand(s):
    words=set(re.findall(r'\w+',s.lower()));return s+' '+' '.join(' '.join(g) for g in GROUPS if words.intersection(g))

def search(db,q,mode,limit=30,status=None):
    with db.connect() as c:
        if mode=='keyword':
            terms=re.findall(r'\w+',q,flags=re.UNICODE)[:20]
            if not terms:return []
            rows=c.execute('SELECT r.*,d.filename, bm25(search_index) AS rank FROM search_index JOIN records r ON r.id=search_index.record_id JOIN documents d ON d.id=r.document_id WHERE search_index MATCH ? AND (? IS NULL OR d.status=?) ORDER BY rank LIMIT ?',(' AND '.join('"'+t+'"*' for t in terms),status,status,limit)).fetchall()
            return [dict(db.record(r),score=round(-r['rank'],5)) for r in rows]
        rows=c.execute('SELECT r.*,d.filename FROM records r JOIN documents d ON d.id=r.document_id WHERE (? IS NULL OR d.status=?) ORDER BY r.id DESC LIMIT 5000',(status,status)).fetchall()
    if not rows:return []
    corpus=[expand(r['text'][:30000]+' '+r['invoice'][:10000]) for r in rows];query=expand(q)
    try:
        vect=TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True,max_features=25000);x=vect.fit_transform(corpus);y=vect.transform([query]);scores=cosine_similarity(y,x)[0]
        n=min(64,x.shape[0]-1,x.shape[1]-1)
        if n>=2 and y.nnz:
            model=TruncatedSVD(n_components=n,random_state=42);z=model.fit_transform(x);zy=model.transform(y);scores=.65*scores+.35*cosine_similarity(zy,z)[0]
    except ValueError:return []
    order=sorted(range(len(rows)),key=lambda i:float(scores[i]),reverse=True)
    return [dict(db.record(rows[i]),score=round(float(scores[i]),5)) for i in order[:limit] if scores[i]>.025]
