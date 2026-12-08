#!/usr/bin/env python3
"""Aggregator meta-search engine: seller profiles + same-product price comparison.
Two match tiers:
  T1 'same product'  = identical normalized title (phones/prices/marketing stripped)
  T2 'product family'= shared brand + core spec tokens (heuristic, verify manually)
Condition bucket must match for a valid price comparison."""
import csv, re, statistics, json
from collections import defaultdict

ROOT='/Users/asifm/Documents/Craft Anything/ibay-com-mv'
IN=f'{ROOT}/research/maldives-customs/listings_unified.csv'
OUT=f'{ROOT}/research/maldives-customs'

STOP=set('''brand new call calls viber whatsapp whats delivery free available now for sale sell used like condition mvr rs rufiyaa
with and the a an of in on at to is it this that your our we you can contact pls please best quality original
genuine sealed box warranty stock limited offer price only fix fixed negotiable'''.split())
BRANDS=set('''jbl tcl godox xiaomi redmi portronics mapesen hisense ugreen vinnfier crony micom samsung apple iphone
sony lg panasonic huawei oppo vivo realme anker baseus hikvision dahua tp-link lenovo asus acer hp dell canon nikon
fujifilm gopro dji bose marshall edifier havit logitech razer'''.split())
SPEC=set('''gb tb inch ch poe nvr dvr pro max plus ultra lite air mini smart led qled oled uhd 4k 8k hd fhd wifi
bluetooth wireless speaker soundbar karaoke mic camera ac conditioner fridge tv monitor laptop phone router'''.split())

def norm_title(t):
    t=(t or '').lower()
    t=re.sub(r'\+?960',' ',t)
    t=re.sub(r'\b(7\d{6}|9\d{6}|3\d{6}|6\d{6})\b',' ',t)      # phones
    t=re.sub(r'mvr\s*[\d,]+',' ',t)
    t=re.sub(r'[\d,]+\s*(?:mvr|rs|rufiyaa|/=)',' ',t)
    t=re.sub(r'[^a-z0-9 ]',' ',t)
    toks=[x for x in t.split() if x not in STOP and len(x)>1]
    return toks

def brand_of(toks):
    for x in toks:
        if x in BRANDS: return x
    return ''

def core_key(toks):
    core=[x for x in toks if re.search(r'\d',x) or x in BRANDS or x in SPEC]
    if not core: core=toks[:3]
    return tuple(sorted(set(core)))

def load():
    rows=list(csv.DictReader(open(IN)))
    out=[]
    for r in rows:
        try: price=float(r['price_mvr'])
        except: price=None
        toks=norm_title(r['title'])
        out.append(dict(r, price=price, toks=toks, brand=brand_of(toks),
                        t1=' '.join(toks), t2=core_key(toks)))
    return out

def price_stats(vals):
    vals=sorted(vals)
    return dict(n=len(vals), min=vals[0], max=vals[-1], median=statistics.median(vals),
                mean=round(statistics.mean(vals),1))

def compare(rows, keyfield, label, min_n=2):
    groups=defaultdict(list)
    for r in rows:
        if r['price'] is None or r['price']<=0: continue
        groups[(r[keyfield], r['condition'])].append(r)
    res=[]
    for (k,cond),items in groups.items():
        if len(items)<min_n: continue
        # dedupe identical price+seller
        prices=[i['price'] for i in items]
        st=price_stats(prices)
        if st['max']==st['min']: continue  # no spread, skip
        sellers=sorted({(i['seller_name'], i['seller_contact']) for i in items})
        res.append(dict(key=k if isinstance(k,str) else ' + '.join(k), condition=cond,
                        sample_title=items[0]['title'][:70], stats=st,
                        spread_pct=round(100*(st['max']-st['min'])/st['min'],1),
                        sellers=sellers, items=items))
    res.sort(key=lambda x:-x['stats']['n'])
    return res

def seller_profiles(rows):
    prof=defaultdict(list)
    for r in rows:
        prof[r['seller_name']].append(r)
    out=[]
    for name,items in prof.items():
        prices=[i['price'] for i in items if i['price'] and i['price']>0]
        phone=next((i['seller_contact'] for i in items if i['seller_contact']),'')
        purl=next((i['seller_profile_url'] for i in items if i['seller_profile_url']),'')
        cats=sorted({i['category'] for i in items if i['category']})
        out.append(dict(seller=name, listings=len(items), priced=len(prices),
                        price_min=min(prices) if prices else '', price_max=max(prices) if prices else '',
                        price_median=statistics.median(prices) if prices else '',
                        phone=phone, profile_url=purl, categories=','.join(cats),
                        sample=items[0]['title'][:50]))
    out.sort(key=lambda x:-x['listings'])
    return out

def main():
    rows=load()
    # seller profiles
    prof=seller_profiles(rows)
    with open(f'{OUT}/seller_profiles.csv','w',newline='',encoding='utf-8') as fh:
        w=csv.DictWriter(fh,fieldnames=['seller','listings','priced','price_min','price_max','price_median','phone','profile_url','categories','sample'])
        w.writeheader(); w.writerows(prof)
    # T1 same product
    t1=compare(rows,'t1','T1')
    # T2 family
    t2=compare(rows,'t2','T2')
    # write comparisons
    def dump(name, comps):
        with open(f'{OUT}/{name}.csv','w',newline='',encoding='utf-8') as fh:
            w=csv.writer(fh)
            w.writerow(['match_key','condition','sample_title','n_offers','min_mvr','max_mvr','median_mvr','spread_pct','sellers(contact)'])
            for c in comps:
                w.writerow([c['key'],c['condition'],c['sample_title'],c['stats']['n'],
                            round(c['stats']['min']),round(c['stats']['max']),round(c['stats']['median']),
                            c['spread_pct'],' ; '.join(f"{s[0]}({s[1] or 'no phone'})" for s in c['sellers'])])
    dump('price_comparison_same_product', t1)
    dump('price_comparison_family', t2)
    print(f"listings: {len(rows)}; sellers: {len(prof)}")
    print(f"T1 same-product comparable groups: {len(t1)}")
    print(f"T2 family comparable groups: {len(t2)}")
    print("\n=== TOP SAME-PRODUCT PRICE SPREADS (T1) ===")
    for c in sorted(t1,key=lambda x:-x['spread_pct'])[:12]:
        s=c['stats']
        print(f"[{c['condition']}] {c['sample_title'][:48]:48} | n={s['n']} {s['min']:,.0f}–{s['max']:,.0f} MVR (+{c['spread_pct']}%) | "+', '.join(x[0] for x in c['sellers']))
    print("\n=== TOP SELLERS ===")
    for p in prof[:8]:
        print(f"{p['seller'][:20]:20} listings={p['listings']:3} priced={p['priced']:3} range={p['price_min']}–{p['price_max']} phone={p['phone'] or '-'}")

if __name__=='__main__': main()
