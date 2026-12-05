"""Deterministic synthetic labeled invoices; no external or private financial data."""
from pathlib import Path
from decimal import Decimal
import json,csv,random
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
import openpyxl

ROOT=Path(__file__).resolve().parents[1]

def invoice(i,invalid=False,missing=False):
    q=2+i%4; price=Decimal(25+i); sub=q*price;tax=sub/10;total=sub+tax+(5 if invalid else 0)
    return {'invoice_number':f'INV-{i:04d}','invoice_date':f'2026-11-{(i%28)+1:02d}','supplier_name':['Aster Systems','Blue Harbor','Cedar Supply'][i%3],'customer_name':None if missing else 'Northwind Services','subtotal':str(sub),'tax':str(tax),'total':str(total),'currency':'USD','line_items':[{'description':['Laptop','Consulting','Shipping'][i%3],'quantity':str(q),'unit_price':str(price),'amount':str(sub)}]}

def lines(inv):
    labels=['Invoice Number','Invoice Date','Supplier','Customer','Subtotal','Tax','Total','Currency']
    rows=[f'{a}: {v}' for a,k in zip(labels,list(inv)[:8]) if (v:=inv[k]) is not None]
    return rows[:4]+[f'Item: {it["description"]} | {it["quantity"]} | {it["unit_price"]} | {it["amount"]}' for it in inv['line_items']]+rows[4:]

def pdf(path,invoices):
    c=canvas.Canvas(str(path),pagesize=A4)
    for inv in invoices:
        c.setFont('Helvetica-Bold',19);c.drawString(48,790,'INVOICE');c.setFont('Helvetica',13)
        for i,line in enumerate(lines(inv)):c.drawString(48,750-i*26,line)
        c.showPage()
    c.save()

def image(inv,poor=False):
    img=Image.new('RGB',(1700,1150),'white');draw=ImageDraw.Draw(img)
    font=ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 42)
    for i,line in enumerate(['INVOICE']+lines(inv)):draw.text((75,65+i*83),line,font=font,fill='#242424')
    if poor:img=img.resize((850,575)).filter(ImageFilter.GaussianBlur(.7))
    return img

def generate(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);manifest={}
    def record(name,invs,kind):manifest[name]={'records':invs,'kind':kind,'expected_status':'completed'}
    for i in range(1,5):
        name=f'digital_{i}.pdf';inv=invoice(i,invalid=i==4);pdf(root/name,[inv]);record(name,[inv],'digital_pdf')
    invs=[invoice(5),invoice(6)];pdf(root/'multi_page.pdf',invs);record('multi_page.pdf',invs,'multipage_pdf')
    for i,ext in [(7,'png'),(8,'jpg'),(9,'tiff'),(10,'png')]:
        inv=invoice(i,missing=i==10);name=f'ocr_{i}.{ext}';image(inv,poor=i==10).save(root/name);record(name,[inv],'poor_image' if i==10 else ext)
    inv=invoice(11);image(inv).save(root/'scanned.pdf','PDF',resolution=200);record('scanned.pdf',[inv],'scanned_pdf')
    invs=[invoice(12),invoice(13)];image(invs[0]).save(root/'multi_frame.tiff',save_all=True,append_images=[image(invs[1])]);record('multi_frame.tiff',invs,'multipage_tiff')
    wb=openpyxl.Workbook();wb.remove(wb.active);invs=[invoice(14),invoice(15)]
    for i,inv in enumerate(invs):
        ws=wb.create_sheet(f'Invoice {i+1}')
        for line in lines(inv):
            k,v=line.split(': ',1);ws.append([k,*([x.strip() for x in v.split('|')] if k=='Item' else [v])])
    wb.save(root/'multi_sheet.xlsx');record('multi_sheet.xlsx',invs,'xlsx')
    # CSV register: each row is an invoice. No line items in source, hence [] in truth.
    invs=[invoice(16),invoice(17)]
    with (root/'register.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['Invoice Number','Invoice Date','Supplier','Customer','Subtotal','Tax','Total','Currency'])
        for inv in invs:w.writerow(list(inv.values())[:8]);inv['line_items']=[]
    record('register.csv',invs,'csv')
    # Same invoice in another format for comparison.
    inv=invoice(1);wb=openpyxl.Workbook();ws=wb.active
    for line in lines(inv):
        k,v=line.split(': ',1);ws.append([k,*([x.strip() for x in v.split('|')] if k=='Item' else [v])])
    wb.save(root/'matching_copy.xlsx');record('matching_copy.xlsx',[inv],'xlsx')
    for n in ['broken.pdf','broken.xlsx','broken.png']:
        (root/n).write_bytes(b'not a valid document\x00');manifest[n]={'records':[],'kind':'corrupt','expected_status':'failed'}
    # Legacy XLS, when dev dependency is available.
    try:
        import xlwt
        inv=invoice(18);wb=xlwt.Workbook();ws=wb.add_sheet('Invoice')
        for i,line in enumerate(lines(inv)):
            k,v=line.split(': ',1)
            for j,x in enumerate([k,*([x.strip() for x in v.split('|')] if k=='Item' else [v])]):ws.write(i,j,x)
        wb.save(str(root/'legacy.xls'));record('legacy.xls',[inv],'xls')
    except ImportError:pass
    (root/'labels.json').write_text(json.dumps(manifest,indent=2));return manifest

if __name__=='__main__':generate(ROOT/'evaluation'/'dataset')
