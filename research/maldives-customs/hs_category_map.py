#!/usr/bin/env python3
"""Correlate customs HS headings with marketplace categories.
For each consumer category, aggregate 2024 import CIF, qty, unit CIF (USD), top origin countries."""
import csv, re
from collections import defaultdict

ROOT='/Users/asifm/Documents/Craft Anything/ibay-com-mv/research/maldives-customs'
MVR=15.42
rows=list(csv.DictReader(open(f'{ROOT}/imports_2024.csv')))

# marketplace category -> HS heading prefixes (4-digit)
CATS={
 'Tech/Phones (smartphones)': ['8517'],
 'Tech/TVs & monitors': ['8528'],
 'Tech/Audio (speakers, headphones)': ['8518'],
 'Tech/Cameras': ['8525','9006'],
 'Tech/Computers & laptops': ['8471'],
 'Home/AC units': ['8415'],
 'Home/Refrigerators': ['8418'],
 'Home/Washing machines': ['8450'],
 'Home/Small appliances': ['8509','8516'],
 'Home/Furniture': ['9403'],
 'Style/Footwear': ['6403','6404'],
 'Style/Apparel (knit/woven)': ['61','62'],
}

def agg(prefixes):
    cif=0.0; qty=defaultdict(float); bycountry=defaultdict(float); qbyunit=defaultdict(float)
    units=defaultdict(float); unitqty=defaultdict(float)
    for r in rows:
        hs=r['hs']
        if any(hs.startswith(p) for p in prefixes):
            try: c=float(r['cif_mvr'])
            except: continue
            cif+=c
            q=float(r['qty']) if r['qty'] else 0
            qbyunit[r['unit']]+=q
            units[r['unit']]+=c
            bycountry[r['country']]+=c
    return cif, qbyunit, units, bycountry

out=[]
for cat,pref in CATS.items():
    cif,qbyunit,units,bycountry=agg(pref)
    # unit cif: pick dominant unit by value
    dom_unit=max(units,key=units.get) if units else ''
    unit_cif=(units[dom_unit]/qbyunit[dom_unit]/MVR) if qbyunit.get(dom_unit) else 0
    topc=sorted(bycountry.items(),key=lambda x:-x[1])[:3]
    out.append(dict(category=cat, hs='+'.join(pref), cif_2024_mvr=round(cif),
                    cif_2024_usd=round(cif/MVR), dominant_unit=dom_unit,
                    qty_dominant=round(qbyunit.get(dom_unit,0)),
                    unit_cif_usd=round(unit_cif,2),
                    top_origins='; '.join(f"{c}({100*v/cif:.0f}%)" for c,v in topc) if cif else ''))

out.sort(key=lambda x:-x['cif_2024_mvr'])
with open(f'{ROOT}/hs_category_correlation.csv','w',newline='') as fh:
    w=csv.DictWriter(fh,fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
print(f"{'category':40} {'CIF USD':>12} {'unit':6} {'unitCIF$':>9} top origins")
for o in out:
    print(f"{o['category'][:40]:40} {o['cif_2024_usd']:>12,} {o['dominant_unit']:6} {o['unit_cif_usd']:>9} {o['top_origins'][:60]}")
