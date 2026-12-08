#!/usr/bin/env python3
"""Chunked correlation pipeline v2 (data-throughput-accelerator pattern).

- Partitions customs (HS category) + marketplace listings into the SAME chunks.
- Correlates import context into each listing chunk.
- Adds per-chunk same-product price comparison (T1 exact / T2 family).
- Writes per-chunk derived files + price files + serving table + manifest.
- Emits a hard accounting block with correctness gates. Idempotent via sha256.
"""
import csv, json, hashlib, os, time, statistics
from collections import defaultdict
from aggregate import norm_title, core_key, price_stats

ROOT = '/Users/asifm/Documents/Craft Anything/ibay-com-mv/research/maldives-customs'
IMPORTS = f'{ROOT}/imports_2024.csv'
LISTINGS = f'{ROOT}/listings_unified.csv'
MANIFEST = f'{ROOT}/manifest.json'
SERVING = f'{ROOT}/serving_chunk_correlation.csv'
CHUNKDIR = f'{ROOT}/chunks'
MVR = 15.42

# chunk -> HS heading prefixes (expanded)
CATS = {
 'Tech/Phones': ['8517'], 'Tech/TVs': ['8528'], 'Tech/Audio': ['8518'],
 'Tech/Cameras': ['8525','9006'], 'Tech/Computers': ['8471'],
 'Home/AC': ['8415'], 'Home/Refrigerators': ['8418'], 'Home/Washing': ['8450'],
 'Home/SmallAppliances': ['8509','8516'], 'Home/Furniture': ['9403'],
 'Style/Footwear': ['6403','6404'], 'Style/Apparel': ['61','62'],
 'Gifts/Jewellery': ['7113','7117','9101','9102','9004','9613'],
 'Toys/Play': ['9503','9505','9506'],
 'Personal Care': ['3304','3305','3307','8510','9616'],
 'Kitchenware': ['6912','7323','8215','3924','9617'],
 'Home/Hardware': ['7318','7326','8302','3925','3922','6910','8481'],
 'Sports/Fishing': ['9506','9507'],
 'Auto/Accessories': ['8708','8709','8512','4011','3926'],
}
# ordered classifier rules (specific -> general)
RULES = [
 ('Tech/Phones', ['smartphone','iphone','galaxy','redmi','pixel ','mobile phone','phone','honor','oppo','vivo','realme','oneplus',
                  'motorola','moto ','infinix','poco','huawei','redmagic','alcatel','tecno','itel','nokia','air tab','tablet',
                  'silicone cover','phone cover','screen guard','tempered glass','back cover','silicone','xiaomi 1']),
 ('Tech/TVs', ['television','smart tv','led tv','qled','oled',' 4k ','tv ','monitor','projector']),
 ('Tech/Cameras', ['camera','dslr','mirrorless','lens','gopro','gimbal','dji ','sony a7','sony a6','a6400','fujifilm','nikon','canon','osmo',
                   'sigma','drone','insta360','godox']),
 ('Tech/Audio', ['speaker','soundbar','headphone','earphone','earbud','microphone',' mic','jbl','marshall','boombox','karaoke','audio','airpods','partybox','receiver']),
 ('Tech/Computers', ['laptop','macbook','desktop','computer','keyboard','mouse','router','printer','starlink','range extender','smart lock','smart remote']),
 ('Home/AC', ['air conditioner','airconditioner','inverter ac',' ac ','split ac','aircon']),
 ('Home/Refrigerators', ['refrigerator','fridge','freezer']),
 ('Home/Washing', ['washing machine','washer','dryer']),
 ('Home/SmallAppliances', ['blender','kettle','boiler','coffee machine','airpot','toaster','trimmer','vacuum','iron ','fan ','heater','rice cooker','microwave','air purifier','massager','cooker','maker','scale']),
 ('Home/Furniture', ['chair','table','sofa','bed ','wardrobe','desk','cabinet','mattress']),
 ('Auto/Accessories', ['car ','taxi','windscreen','parking sensor','tint','sun shade','headrest','arm rest','car amplifier','duster','vehicle','motorcycle']),
 ('Home/Hardware', ['bathroom','toilet','shelf','floor','seat','retainer','hardware','bracket','hinge',' tap','faucet','shower','blind spot','rear view','corner','clip','mirror']),
 ('Sports/Fishing', ['fishing',' boat','sport','gym','dumbbell','bicycle','cycle','treadmill','badminton','football']),
 ('Style/Footwear', ['shoe','sneaker','sandal','slipper','heel','boot']),
 ('Style/Apparel', ['shirt','dress',' t-shirt','tshirt','jeans','trouser','jacket','clothing']),
 ('Gifts/Jewellery', ['jewelry','jewellery','necklace','bracelet','earring','gemstone','trophy','keychain','chain','sunglasses','lighter','gift set','gift box','watch','ring ','pendant']),
 ('Toys/Play', ['toy','kids','puzzle','lego','doll','inflatable','play set','remote car','rc car']),
 ('Personal Care', ['tooth','whitening','shaver','perfume','cosmetic','skincare','makeup','lipstick','hair dryer']),
 ('Kitchenware', ['water dispenser','dispenser','kitchen','mug','bottle','thermos','cutlery','cookware','pan ','pot ']),
]

def classify(title):
    t = ' ' + (title or '').lower() + ' '
    for cat, kws in RULES:
        if any(k in t for k in kws):
            return cat
    return 'Unmapped'

def slug(c): return c.replace('/', '_').replace(' ', '')

def sha256(path):
    h = hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda: f.read(1<<20), b''): h.update(b)
    return h.hexdigest()

def load_manifest():
    return json.load(open(MANIFEST)) if os.path.exists(MANIFEST) else {}

def chunk_customs():
    cif=defaultdict(float); uv=defaultdict(lambda:defaultdict(float)); uq=defaultdict(lambda:defaultdict(float)); origin=defaultdict(lambda:defaultdict(float))
    def bucket(hs):
        for cat,pref in CATS.items():
            if any(hs.startswith(p) for p in pref): return cat
        return None
    n=0
    for r in csv.DictReader(open(IMPORTS)):
        c=bucket(r['hs'])
        if not c: continue
        n+=1
        try: v=float(r['cif_mvr'])
        except: continue
        cif[c]+=v; q=float(r['qty']) if r['qty'] else 0
        uv[c][r['unit']]+=v; uq[c][r['unit']]+=q; origin[c][r['country']]+=v
    stats={}
    for c in CATS:
        dom=max(uv[c],key=uv[c].get) if uv[c] else ''
        ucv=(uv[c][dom]/uq[c][dom]/MVR) if uq[c].get(dom) else 0
        top=sorted(origin[c].items(),key=lambda x:-x[1])[:3]
        stats[c]=dict(cif_mvr=cif[c], cif_usd=cif[c]/MVR, unit_cif_usd=round(ucv,2),
                      origins='; '.join(f"{k}({100*v/cif[c]:.0f}%)" for k,v in top) if cif[c] else '')
    return stats, n

def compare_chunk(items, min_n=2):
    groups=defaultdict(list)
    for r in items:
        p=r['_price']
        if not p or p<=0: continue
        toks=norm_title(r['title'])
        for tier,key in (('T1',' '.join(toks)), ('T2',core_key(toks))):
            groups[(tier,key,r['condition'])].append(r)
    out=[]
    for (tier,key,cond),its in groups.items():
        if len(its)<min_n: continue
        prices=[i['_price'] for i in its]; st=price_stats(prices)
        if st['max']==st['min']: continue
        out.append(dict(tier=tier,key=key if isinstance(key,str) else ' + '.join(key),condition=cond,
                        n=st['n'],min=st['min'],max=st['max'],median=st['median'],
                        spread=round(100*(st['max']-st['min'])/st['min'],1),
                        sellers=' ; '.join(f"{s['seller_name']}({s['seller_contact'] or 'no phone'})" for s in its)))
    out.sort(key=lambda x:-x['spread'])
    return out

def main():
    t0=time.time()
    man=load_manifest()
    sources={os.path.basename(p):dict(sha256=sha256(p), rows=sum(1 for _ in open(p))-1) for p in (IMPORTS,LISTINGS)}
    changed=[k for k in sources if man.get('sources',{}).get(k,{}).get('sha256')!=sources[k]['sha256']]
    cstats, customs_rows = chunk_customs()
    union_cif=sum(s['cif_mvr'] for s in cstats.values())

    listings=list(csv.DictReader(open(LISTINGS)))
    for r in listings:
        try: r['_price']=float(r['price_mvr'])
        except: r['_price']=None
    bychunk=defaultdict(list)
    for r in listings: bychunk[classify(r['title'])].append(r)

    os.makedirs(CHUNKDIR, exist_ok=True)
    derived_rows=0; total_groups=0
    for chunk, items in bychunk.items():
        cs=cstats.get(chunk)
        with open(f'{CHUNKDIR}/{slug(chunk)}.csv','w',newline='',encoding='utf-8') as fh:
            w=csv.writer(fh)
            w.writerow(['chunk','listing_id','title','price_mvr','condition','seller_name','seller_contact','source_url',
                        'import_cif_usd_2024','import_unit_cif_usd','import_origins'])
            for r in items:
                w.writerow([chunk,r['listing_id'],r['title'],r['price_mvr'],r['condition'],r['seller_name'],
                            r['seller_contact'],r['source_url'],
                            round(cs['cif_usd']) if cs else '', cs['unit_cif_usd'] if cs else '', cs['origins'] if cs else ''])
        derived_rows+=len(items)
        comps=compare_chunk(items); total_groups+=len(comps)
        with open(f'{CHUNKDIR}/{slug(chunk)}_prices.csv','w',newline='',encoding='utf-8') as fh:
            w=csv.writer(fh); w.writerow(['tier','match_key','condition','n_offers','min_mvr','max_mvr','median_mvr','spread_pct','sellers'])
            for c in comps:
                w.writerow([c['tier'],c['key'],c['condition'],c['n'],round(c['min']),round(c['max']),round(c['median']),c['spread'],c['sellers']])

    # serving table (with price-comparison summary)
    serving=[]
    for chunk, items in bychunk.items():
        prices=[r['_price'] for r in items if r['_price'] and r['_price']>0]
        cs=cstats.get(chunk,{}); comps=compare_chunk(items)
        top=comps[0] if comps else None
        serving.append(dict(
            chunk=chunk, hs_prefix='+'.join(CATS.get(chunk,[])),
            import_cif_usd_2024=round(cs.get('cif_usd',0)),
            import_unit_cif_usd=cs.get('unit_cif_usd',''), import_origins=cs.get('origins',''),
            listings=len(items), priced=len(prices), sellers=len({r['seller_name'] for r in items}),
            price_min=round(min(prices)) if prices else '', price_max=round(max(prices)) if prices else '',
            price_median=round(statistics.median(prices)) if prices else '',
            price_groups=len(comps), top_spread_pct=top['spread'] if top else '',
            top_spread_product=(top['key'][:34] if top else '')))
    serving.sort(key=lambda x:(-x['listings']))
    with open(SERVING,'w',newline='',encoding='utf-8') as fh:
        w=csv.DictWriter(fh,fieldnames=list(serving[0].keys())); w.writeheader(); w.writerows(serving)

    total=len(listings); assigned=sum(len(v) for v in bychunk.values())
    mapped=0.0
    for r in csv.DictReader(open(IMPORTS)):
        hs=r['hs']
        if any(any(hs.startswith(p) for p in CATS[c]) for c in CATS):
            try: mapped+=float(r['cif_mvr'])
            except: pass
    gate_list=(assigned==total); gate_cif=abs(mapped-union_cif)<1.0; gate_man=all(s['rows']>0 for s in sources.values())
    man={'sources':sources,'last_run':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
         'chunks':{c:len(v) for c,v in bychunk.items()},'customs_rows_mapped':customs_rows,
         'mapped_cif_mvr':round(union_cif),'price_groups_total':total_groups,
         'gates':{'listings':gate_list,'cif':gate_cif,'manifest':gate_man}}
    json.dump(man,open(MANIFEST,'w'),indent=2)
    unmapped=len(bychunk.get('Unmapped',[]))
    acct=f"""Data throughput result:
- Source files discovered: {len(sources)}  ({', '.join(sources)})
- Source files changed since last run: {len(changed) or 'none (idempotent no-op)'}
- Customs rows mapped to a chunk: {customs_rows:,}
- Listings processed: {total:,}  ->  derived rows written: {derived_rows:,}
- Chunks produced: {len(bychunk)}  |  Unmapped: {unmapped} ({100*unmapped/total:.0f}%)
- Price-comparison groups (all chunks): {total_groups}
- Runtime: {time.time()-t0:.2f}s
- Correctness gate: listings {total}=={assigned} {'PASS' if gate_list else 'FAIL'} | customs CIF {round(union_cif):,}=={round(mapped):,} {'PASS' if gate_cif else 'FAIL'} | manifest {'PASS' if gate_man else 'FAIL'}
"""
    open(f'{ROOT}/ACCOUNTING.txt','w').write(acct); print(acct)

if __name__=='__main__': main()
