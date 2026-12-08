#!/usr/bin/env python3
"""Unify Maldivian seller listings (ibay sqlite + data.js) into one schema.
Extracts phone contacts, normalizes condition, keeps source URL where available."""
import re, json, sqlite3, csv, os

ROOT='/Users/asifm/Documents/Craft Anything/ibay-com-mv'
DB=f'{ROOT}/maldiv-agent/data/inventory.sqlite3'
DATAJS=f'{ROOT}/app/assets/data.js'

PHONE_RE=re.compile(r'(?<!\d)(?:\+?960[\s-]?)?(7\d{6}|9\d{6}|3\d{6}|6\d{6})(?!\d)')

def extract_phone(text):
    if not text: return ''
    m=PHONE_RE.search(str(text))
    return m.group(1) if m else ''

def cond_bucket(c):
    c=(c or '').lower()
    if 'new' in c and 'like' not in c: return 'New'
    if 'like new' in c or 'excellent' in c: return 'Used-LikeNew'
    if 'usable' in c or 'used' in c or 'fair' in c: return 'Used'
    if 'refurb' in c: return 'Refurbished'
    return c.title() if c else 'Unstated'

def load_sqlite():
    out=[]
    con=sqlite3.connect(DB); con.row_factory=sqlite3.Row
    for r in con.execute("select * from products"):
        d=dict(r)
        phone=extract_phone(d.get('title','')) or extract_phone(d.get('description',''))
        out.append(dict(
            listing_id=d['id'], source=d.get('source','ibay.com.mv'), title=d.get('title',''),
            price_mvr=d.get('price_mvr'), condition=cond_bucket(d.get('condition')),
            seller_name=d.get('seller_name') or 'Not stated', seller_id=d.get('seller_id') or '',
            seller_contact=phone, seller_profile_url=(f"https://ibay.com.mv/index.php?page=profile&id={d['seller_id']}" if d.get('seller_id') and d['seller_id']!='unknown' else ''),
            location=d.get('location',''), category='', source_url=d.get('url',''),
            desc=d.get('description','')))
    return out

def load_datajs():
    s=open(DATAJS).read()
    m=re.search(r'window\.MALDIV\s*=\s*(\{.*\});?',s,re.S)
    d=json.loads(m.group(1))
    out=[]
    for p in d['products']:
        phone=extract_phone(p.get('title',''))
        out.append(dict(
            listing_id=p['id'], source='ibay.com.mv', title=p.get('title',''),
            price_mvr=p.get('price'), condition=cond_bucket(p.get('cond')),
            seller_name=p.get('loc') or 'Not stated', seller_id='', seller_contact=phone,
            seller_profile_url='', location='', category=p.get('group',''),
            source_url='', desc=''))
    return out

def main():
    rows=load_sqlite()+load_datajs()
    # dedupe by listing_id
    seen={}; 
    for r in rows:
        if r['listing_id'] not in seen: seen[r['listing_id']]=r
    rows=list(seen.values())
    with open(f'{ROOT}/research/maldives-customs/listings_unified.csv','w',newline='',encoding='utf-8') as fh:
        w=csv.DictWriter(fh,fieldnames=['listing_id','source','title','price_mvr','condition','seller_name','seller_id','seller_contact','seller_profile_url','location','category','source_url','desc'])
        w.writeheader(); w.writerows(rows)
    withprice=[r for r in rows if r['price_mvr']]
    print(f"unified listings: {len(rows)} (with price: {len(withprice)})")
    print(f"distinct sellers: {len({r['seller_name'] for r in rows})}")
    print(f"with phone: {len([r for r in rows if r['seller_contact']])}")
    # price stats
    ps=sorted(r['price_mvr'] for r in withprice)
    if ps: print(f"price MVR: min {ps[0]:,.0f} median {ps[len(ps)//2]:,.0f} max {ps[-1]:,.0f}")

if __name__=='__main__': main()
