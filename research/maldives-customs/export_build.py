#!/usr/bin/env python3
"""Parse Maldives Customs annual EXPORT workbooks (FOB-based) and build trend/destinations."""
import re, glob, zipfile, csv, statistics
import xml.etree.ElementTree as ET
from collections import defaultdict

NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
MVR=15.42
ROOT='/Users/asifm/Documents/Craft Anything/ibay-com-mv/research/maldives-customs'

def colnum(letter):
    n=0
    for ch in letter: n=n*26+(ord(ch)-64)
    return n

def load_sheet(path):
    z=zipfile.ZipFile(path); ss=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        r=ET.fromstring(z.read('xl/sharedStrings.xml'))
        for si in r.findall(f'{{{NS}}}si'): ss.append(''.join(t.text or '' for t in si.iter(f'{{{NS}}}t')))
    sheets=sorted(n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))
    best=[]; bestn=0
    for shn in sheets:
        r=ET.fromstring(z.read(shn)); rows=list(r.iter(f'{{{NS}}}row'))
        if len(rows)>bestn: bestn=len(rows); best=rows
    return best, ss

def cells_of(row, ss):
    out={}
    for c in row.findall(f'{{{NS}}}c'):
        ref=c.get('r') or ''; col=re.match(r'[A-Z]+',ref).group(0) if ref else ''
        v=c.find(f'{{{NS}}}v'); t=c.get('t')
        val=ss[int(v.text)] if (t=='s' and v is not None and v.text and int(v.text)<len(ss)) else (v.text if v is not None else '')
        out[colnum(col)]=val
    return out

def parse(path):
    rows,ss=load_sheet(path)
    hdr_i=None; hdr=None
    for i,row in enumerate(rows):
        c=cells_of(row,ss); j=' '.join(str(v) for v in c.values()).upper()
        if 'HS DESCRIPTION' in j and 'FOB' in j and ('HSCODE' in j or 'CODE' in j):
            hdr_i=i; hdr=c; break
    if hdr_i is None: return None
    def find(*names):
        for k,v in hdr.items():
            if any(str(v).upper().startswith(n) for n in names): return k
        return None
    cHS=find('HSCODE','CODE'); cDESC=find('HS DESC'); cU=find('UNIT'); cC=find('COUNTRY'); cQ=find('QUANTITY'); cF=find('FOB')
    out=[]
    for row in rows[hdr_i+1:]:
        c=cells_of(row,ss); hs=str(c.get(cHS,'')).strip()
        if not hs or not re.match(r'^\d',hs): continue
        def f(x):
            try: return float(str(x).replace(',',''))
            except: return None
        out.append(dict(hs=hs, desc=str(c.get(cDESC,'')), unit=str(c.get(cU,'')),
                        country=str(c.get(cC,'')), qty=f(c.get(cQ)), fob_mvr=f(c.get(cF))))
    return out

def main():
    paths=sorted(glob.glob(f'{ROOT}/x_*.xlsx'))
    data={}
    for p in paths:
        yr=int(re.search(r'(\d{4})',p).group(1)); recs=parse(p)
        if recs: data[yr]=recs; print(f'{yr}: {len(recs)} rows, FOB MVR {sum(r["fob_mvr"] for r in recs if r["fob_mvr"]):,.0f}')
        else: print(yr,'parse-fail')
    yrs=sorted(data)
    with open(f'{ROOT}/export_totals.csv','w',newline='') as fh:
        w=csv.writer(fh); w.writerow(['year','rows','distinct_hs','destinations','total_fob_mvr','total_fob_usd'])
        for yr in yrs:
            recs=data[yr]; tot=sum(r['fob_mvr'] for r in recs if r['fob_mvr'])
            w.writerow([yr,len(recs),len({r['hs'] for r in recs}),len({r['country'] for r in recs}),round(tot),round(tot/MVR)])
    # destinations for latest full year
    latest=2024 if 2024 in data else yrs[-1]
    dest=defaultdict(float)
    for r in data[latest]:
        if r['fob_mvr']: dest[r['country']]+=r['fob_mvr']
    tot=sum(dest.values())
    with open(f'{ROOT}/export_destinations.csv','w',newline='') as fh:
        w=csv.writer(fh); w.writerow(['country','fob_mvr','fob_usd','share_pct'])
        for c,v in sorted(dest.items(),key=lambda x:-x[1]):
            w.writerow([c,round(v),round(v/MVR),round(100*v/tot,1)])
    # trade balance (import CIF vs export FOB, indicative)
    imp={}
    for r in csv.DictReader(open(f'{ROOT}/annual_totals.csv')):
        imp[int(r['year'])]=float(r['total_cif_mvr'])
    lines=['# Maldives trade correlation — imports (CIF) vs exports (FOB)\n',
           '> CIF and FOB are different valuation bases; balance is indicative, not a BoP figure.\n',
           '| Year | Imports CIF USD | Exports FOB USD | Ratio (I/E) |','|---|---|---|---|']
    for yr in sorted(set(imp)&set(data)):
        e=sum(r['fob_mvr'] for r in data[yr] if r['fob_mvr'])/MVR
        i=imp[yr]/MVR
        lines.append(f'| {yr} | {i:,.0f} | {e:,.0f} | {i/e:.1f}x |')
    lines.append(f'\n## Top export destinations {latest} (FOB)\n')
    lines.append('| Destination | FOB USD | Share |')
    lines.append('|---|---|---|')
    for c,v in sorted(dest.items(),key=lambda x:-x[1])[:12]:
        lines.append(f'| {c} | {v/MVR:,.0f} | {100*v/tot:.1f}% |')
    open(f'{ROOT}/trade_balance.md','w').write('\n'.join(lines)+'\n')
    print('wrote export_totals.csv, export_destinations.csv, trade_balance.md')
    print('\n'.join(lines[:14]))

if __name__=='__main__': main()
