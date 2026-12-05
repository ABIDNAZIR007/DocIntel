from decimal import Decimal
from .models import Invoice
TOL=Decimal('0.01')
FIELDS=('invoice_number','invoice_date','supplier_name','customer_name','subtotal','tax','total','currency')

def validate(inv:Invoice):
    issues=[]
    def add(code,field,message):issues.append(dict(code=code,field=field,message=message))
    for f in FIELDS:
        if getattr(inv,f) is None or getattr(inv,f)=='':add('missing',f,'Required value missing or uncertain')
    for f in ('subtotal','tax','total'):
        v=getattr(inv,f)
        if v is not None and v<0:add('negative',f,'Negative amount; review credit note or invalid value')
    if inv.currency and inv.currency not in {'USD','BDT','EUR','GBP','INR','CAD','AUD','JPY','AED','SGD','PKR'}:add('currency','currency','Unsupported or invalid currency code')
    if None not in (inv.subtotal,inv.tax,inv.total) and abs(inv.subtotal+inv.tax-inv.total)>TOL:add('total_mismatch','total','Subtotal + tax does not equal total')
    if not inv.line_items:add('missing','line_items','No verifiable line items')
    for i,it in enumerate(inv.line_items):
        for f in ('description','quantity','unit_price','amount'):
            if getattr(it,f) in (None,''):add('missing',f'line_items[{i}].{f}','Missing item value')
        for f in ('quantity','unit_price','amount'):
            v=getattr(it,f)
            if v is not None and v<0:add('negative',f'line_items[{i}].{f}','Negative item value')
        if None not in (it.quantity,it.unit_price,it.amount) and abs(it.quantity*it.unit_price-it.amount)>TOL:add('item_mismatch',f'line_items[{i}]','Quantity × unit price differs from amount')
    if inv.line_items and inv.subtotal is not None and all(it.amount is not None for it in inv.line_items) and abs(sum(it.amount for it in inv.line_items)-inv.subtotal)>TOL:add('subtotal_mismatch','subtotal','Sum of line amounts differs from subtotal')
    return issues
