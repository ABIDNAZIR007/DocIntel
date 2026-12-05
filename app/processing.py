"""Bounded, per-page/frame/sheet processing. No macros or formula execution."""
import csv, io, os, zipfile, re, warnings
from pathlib import Path
from dataclasses import dataclass
import fitz
from PIL import Image, ImageOps, ImageFilter, ImageSequence
import pytesseract
import openpyxl

MAX_PAGES=int(os.getenv('MAX_PAGES','2000'))
MAX_CHARS=int(os.getenv('MAX_CHARS','10000000'))
MAX_ROWS=100000
MAX_CELLS=1000000
Image.MAX_IMAGE_PIXELS=25000000

@dataclass
class Unit:
    source: str
    text: str
    method: str
    confidence: float | None = None


def ocr(img):
    with warnings.catch_warnings():
        warnings.simplefilter('error',Image.DecompressionBombWarning)
        img=ImageOps.exif_transpose(img).convert('L')
    if img.width<1400:
        scale=min(3,1400/max(1,img.width)); img=img.resize((int(img.width*scale),int(img.height*scale)))
    img.thumbnail((3500,3500))
    img=ImageOps.autocontrast(img).filter(ImageFilter.MedianFilter(3))
    d=pytesseract.image_to_data(img,lang=os.getenv('OCR_LANG','eng'),config='--psm 6',output_type=pytesseract.Output.DICT,timeout=60)
    lines={}; scores=[]
    for i,w in enumerate(d['text']):
        if not w.strip(): continue
        key=tuple(d[k][i] for k in ('block_num','par_num','line_num'))
        lines.setdefault(key,[]).append(w)
        c=float(d['conf'][i]); scores.extend([c] if c>=0 else [])
    return '\n'.join(' '.join(v) for v in lines.values()), round(sum(scores)/len(scores)/100,3) if scores else 0.0


def clean_cell(x):
    if x is None: return ''
    if hasattr(x,'isoformat'): return x.isoformat()[:10]
    if isinstance(x,float) and x.is_integer(): return str(int(x))
    return str(x).replace('\n',' ').replace('\r',' ')


def sheet_units(name, rows):
    # Recognize a tabular register by its invoice-number column. Each row is one invoice;
    # otherwise preserve key/value and line-item rows as a single sheet document.
    rows=[list(map(clean_cell,r)) for r in rows]
    rows=[r[:max((i+1 for i,v in enumerate(r) if v), default=0)] for r in rows]
    rows=[r for r in rows if any(r)]
    if not rows: return [Unit(name,'','spreadsheet')]
    norm=lambda x: re.sub(r'[^a-z0-9]','',x.lower())
    headers=[norm(x) for x in rows[0]]
    if any(x in headers for x in ('invoicenumber','invoiceno','invoiceid','invoice')) and sum(h in {'invoicenumber','invoiceno','invoiceid','invoice','invoicedate','date','supplier','suppliername','customer','customername','subtotal','tax','total','currency','vendor'} for h in headers)>=3:
        return [Unit(f'{name} row {i}', '\n'.join(f'{h}: {v}' for h,v in zip(rows[0],r) if v), 'spreadsheet') for i,r in enumerate(rows[1:],2)] or [Unit(name,'','spreadsheet')]
    return [Unit(name,'\n'.join((' | '.join(r) if len(r)>=3 else ': '.join(r)).rstrip(' :|') for r in rows),'spreadsheet')]


def bounded_rows(rows):
    cells=0
    for i,row in enumerate(rows):
        if i>=MAX_ROWS: raise ValueError('Spreadsheet row limit exceeded')
        row=list(row); cells+=len(row)
        if cells>MAX_CELLS: raise ValueError('Spreadsheet cell limit exceeded')
        yield row


def parse(path, ext, progress=lambda n:None):
    ext=ext.lower(); result=[]; total_chars=0
    def add(u):
        nonlocal total_chars
        total_chars+=len(u.text)
        if total_chars>MAX_CHARS: raise ValueError('Extracted text limit exceeded')
        result.append(u)
    if ext=='.pdf':
        with fitz.open(path) as doc:
            if doc.needs_pass: raise ValueError('Encrypted PDF is unsupported')
            if not 0<len(doc)<=MAX_PAGES: raise ValueError('PDF page limit exceeded or empty PDF')
            for i,p in enumerate(doc):
                text=p.get_text(sort=True).strip(); method='digital'; conf=None
                # Sparse digital layer can be only a page number; OCR large scanned image pages.
                if len(text)<30 or (p.get_images() and len(text)<120):
                    scale=min(2.5,3500/max(p.rect.width,p.rect.height)); pix=p.get_pixmap(matrix=fitz.Matrix(scale,scale),colorspace=fitz.csGRAY,alpha=False)
                    text,conf=ocr(Image.frombytes('L',(pix.width,pix.height),pix.samples)); method='ocr'
                add(Unit(f'page {i+1}',text,method,conf)); progress(int(75*(i+1)/len(doc)))
    elif ext in ('.jpg','.jpeg','.png','.tiff','.tif'):
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(path) as img:
                n=getattr(img,'n_frames',1)
                if n>MAX_PAGES: raise ValueError('Image frame limit exceeded')
                for i,frame in enumerate(ImageSequence.Iterator(img)):
                    text,conf=ocr(frame.copy()); add(Unit(f'frame {i+1}',text,'ocr',conf)); progress(int(75*(i+1)/n))
    elif ext=='.xlsx':
        with zipfile.ZipFile(path) as z:
            if sum(x.file_size for x in z.infolist())>250_000_000: raise ValueError('Workbook expanded size limit exceeded')
        wb=openpyxl.load_workbook(path,read_only=True,data_only=True,keep_links=False)
        try:
            for i,ws in enumerate(wb.worksheets):
                for u in sheet_units(ws.title,bounded_rows(ws.values)): add(u)
                progress(int(75*(i+1)/len(wb.worksheets)))
        finally: wb.close()
    elif ext=='.xls':
        import xlrd
        wb=xlrd.open_workbook(str(path),on_demand=True)
        try:
            for i in range(wb.nsheets):
                ws=wb.sheet_by_index(i)
                def rows():
                    for row in ws.get_rows():
                        yield [xlrd.xldate_as_datetime(c.value,wb.datemode) if c.ctype==xlrd.XL_CELL_DATE else c.value for c in row]
                for u in sheet_units(ws.name,bounded_rows(rows())): add(u)
                progress(int(75*(i+1)/wb.nsheets))
        finally: wb.release_resources()
    elif ext=='.csv':
        with open(path,encoding='utf-8-sig',newline='') as f:
            sample=f.read(4096); f.seek(0)
            try: dialect=csv.Sniffer().sniff(sample,delimiters=',;\t')
            except csv.Error: dialect=csv.excel
            for u in sheet_units('CSV',bounded_rows(csv.reader(f,dialect,strict=True))): add(u)
        progress(75)
    else: raise ValueError('Unsupported format')
    if not any(u.text.strip() for u in result): raise ValueError('No readable text or cells')
    return result
