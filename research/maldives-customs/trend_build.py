#!/usr/bin/env python3
"""Build multi-year Maldives import trend + per-HS frequency from annual workbooks."""
import re, glob, zipfile, csv, xml.etree.ElementTree as ET
from collections import defaultdict

NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
MVR_PER_USD=15.42

def colnum(letter):
    n=0
    for ch in letter: n=n*26+(ord(ch)-64)
    return n

def load_sheet(path):
    z=zipfile.ZipFile(path)
    ss=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        r=ET.fromstring(z.read('xl/sharedStrings.xml'))
        for si in r.findall(f'{{{NS}}}si'):
            ss.append(''.join(t.text or '' for t in si.iter(f'{{{NS}}}t')))
    sheets=[n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')]
    sheets.sort()
    # choose the sheet with most rows
    best=None;bestn=0
    for shn in sheets:
        r=ET.fromstring(z.read(shn)); rows=list(r.iter(f'{{{NS}}}row'))
        if len(rows)>bestn: bestn=len(rows); best=(rows,)
    return best[0], ss

def parse_year(path):
    rows, ss = load_sheet(path)
    header_idx=None; colmap={}
    for i,row in enumerate(rows):
        cells={}
        for c in row.findall(f'{{{NS}}}c'):
            ref=c.get('r') or ''; col=re.match(r'[A-Z]+',ref).group(0) if ref else ''
            v=c.find(f'{{{NS}}}v'); t=c.get('t')
            val = ss[int(v.text)] if (t=='s' and v is not None and v.text and int(v.text)<len(ss)) else (v.text if v is not None else '')
            cells[colnum(col)]=val
        joined=' '.join(str(x) for x in cells.values()).upper()
        if 'HS CODE' in joined and 'CIF' in joined:
            header_idx=i; colmap={k:str(v).strip() for k,v in cells.items()}; break
    if header_idx is None: return None
    def find(*names):
        for k,v in colmap.items():
            u=v.upper()
            for nm in names:
                if u.startswith(nm): return k
        return None
    cHS=find('HS CODE'); cDESC=find('HS DESC','HS DESCR'); cC=find('COUNTRY'); cU=find('UNIT'); cQ=find('QUANTITY'); cCIF=find('CIF'); cR=find('RATE')
    if cHS is None or cCIF is None: return None
    def get(cells,c):
        return cells.get(c,'') if c is not None else ''
    def f(x):
        try: return float(str(x).replace(',',''))
        except: return None
    recs=[]
    for row in rows[header_idx+1:]:
        cells={}
        for c in row.findall(f'{{{NS}}}c'):
            ref=c.get('r') or ''; col=re.match(r'[A-Z]+',ref).group(0) if ref else ''
            v=c.find(f'{{{NS}}}v'); t=c.get('t')
            val = ss[int(v.text)] if (t=='s' and v is not None and v.text and int(v.text)<len(ss)) else (v.text if v is not None else '')
            cells[colnum(col)]=val
        hs=str(get(cells,cHS)).strip()
        if not hs or not re.match(r'^\d',hs): continue
        cif=f(get(cells,cCIF)); qty=f(get(cells,cQ))
        recs.append(dict(hs=hs, desc=str(get(cells,cDESC)), country=str(get(cells,cC)), unit=str(get(cells,cU)),
                         qty=qty, cif=cif, rate=f(get(cells,cR))))
    return recs

def main():
    years=sorted(int(re.search(r'(\d{4})',p).group(1)) for p in glob.glob('a_*.xlsx'))
    data={}
    for p in sorted(glob.glob('a_*.xlsx')):
        yr=int(re.search(r'(\d{4})',p).group(1))
        recs=parse_year(p)
        if not recs: print('skip',p); continue
        data[yr]=recs
        tot=sum(r['cif'] for r in recs if r['cif'])
        print(f"{yr}: {len(recs)} rows, {len({r['hs'] for r in recs})} HS, CIF MVR {tot:,.0f}")
    # annual totals
    with open('annual_totals.csv','w',newline='') as fh:
        w=csv.writer(fh); w.writerow(['year','rows','distinct_hs','distinct_countries','total_cif_mvr','total_cif_usd'])
        for yr in sorted(data):
            recs=data[yr]; tot=sum(r['cif'] for r in recs if r['cif'])
            w.writerow([yr,len(recs),len({r['hs'] for r in recs}),len({r['country'] for r in recs}),round(tot),round(tot/MVR_PER_USD)])
    # per-HS trend
    yrs=sorted(data)
    hs_cif=defaultdict(lambda:defaultdict(float)); hs_qty=defaultdict(lambda:defaultdict(float))
    hs_desc={}; hs_unit={}
    for yr in yrs:
        for r in data[yr]:
            if r['cif']:
                hs_cif[r['hs']][yr]+=r['cif']; hs_desc[r['hs']]=r['desc']; hs_unit[r['hs']]=r['unit']
                if r['qty']: hs_qty[r['hs']][yr]+=r['qty']
    # total per year for share
    yr_tot={yr:sum(hs_cif[h][yr] for h in hs_cif) for yr in yrs}
    # rank by latest year
    latest=yrs[-1]
    ranked=sorted(hs_cif, key=lambda h:-hs_cif[h].get(latest,0))[:60]
    with open('hs_trend.csv','w',newline='') as fh:
        w=csv.writer(fh)
        hdr=['hs','desc','unit','years_present']+[f'cif_{y}' for y in yrs]+[f'unitcif_usd_{y}' for y in yrs]
        w.writerow(hdr)
        for h in ranked:
            present=sum(1 for y in yrs if hs_cif[h].get(y,0)>0)
            cifrow=[round(hs_cif[h].get(y,0)) for y in yrs]
            ucrow=[]
            for y in yrs:
                q=hs_qty[h].get(y,0); c=hs_cif[h].get(y,0)
                ucrow.append(round((c/q)/MVR_PER_USD,2) if q else '')
            w.writerow([h,hs_desc.get(h,'')[:70],hs_unit.get(h,''),present]+cifrow+ucrow)
    print('wrote annual_totals.csv, hs_trend.csv')
    # markdown
    lines=['# Maldives Import Trend (annual) — activity, items, frequency\n']
    lines.append('| Year | Rows | HS codes | Countries | Total CIF (MVR) | Total CIF (USD) |')
    lines.append('|---|---|---|---|---|---|')
    for yr in yrs:
        recs=data[yr]; tot=sum(r['cif'] for r in recs if r['cif'])
        lines.append(f"| {yr} | {len(recs)} | {len({r['hs'] for r in recs})} | {len({r['country'] for r in recs})} | {tot:,.0f} | {tot/MVR_PER_USD:,.0f} |")
    lines.append('\n## Top items: CIF across years (unit CIF USD in hs_trend.csv)')
    lines.append('| HS | Item | '+ ' | '.join(str(y) for y in yrs) +' | yrs present |')
    lines.append('|---|---|'+'---|'*len(yrs)+'---|')
    for h in ranked[:20]:
        present=sum(1 for y in yrs if hs_cif[h].get(y,0)>0)
        cells=[f"{hs_cif[h].get(y,0)/1e6:,.0f}M" if hs_cif[h].get(y,0) else '—' for y in yrs]
        lines.append(f"| {h} | {hs_desc.get(h,'')[:34]} | "+ ' | '.join(cells) + f" | {present}/{len(yrs)} |")
    open('market_trend.md','w').write('\n'.join(lines)+'\n')
    print('wrote market_trend.md')

if __name__=='__main__': main()
