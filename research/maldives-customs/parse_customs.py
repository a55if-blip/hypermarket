#!/usr/bin/env python3
"""Parse Maldives Customs annual import workbook (stdlib only).
Outputs: imports_YYYY.csv (clean), summary_YYYY.md (derived analysis).
Public data granularity: HS CODE x COUNTRY OF CONSIGNMENT x UNIT x QTY x CIF(MVR).
No seller/importer names, no bill-level rows, CIF only (no FOB) are present.
"""
import re, sys, csv, zipfile, xml.etree.ElementTree as ET
from collections import defaultdict

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
MVR_PER_USD = 15.42  # Maldives Rufiyaa pegged band, approx.

def load_xlsx(path):
    z = zipfile.ZipFile(path)
    ss = []
    if 'xl/sharedStrings.xml' in z.namelist():
        root = ET.fromstring(z.read('xl/sharedStrings.xml'))
        for si in root.findall(f'{{{NS}}}si'):
            ss.append(''.join(t.text or '' for t in si.iter(f'{{{NS}}}t')))
    sheet_name = [n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')][0]
    root = ET.fromstring(z.read(sheet_name))
    rows = []
    for r in root.iter(f'{{{NS}}}row'):
        cells = {}
        for c in r.findall(f'{{{NS}}}c'):
            ref = c.get('r') or ''
            col = re.match(r'[A-Z]+', ref).group(0) if ref else ''
            v = c.find(f'{{{NS}}}v')
            if v is None:
                val = ''
            elif c.get('t') == 's':
                try: val = ss[int(v.text)]
                except Exception: val = v.text
            else:
                val = v.text
            cells[col] = val
        rows.append((r.get('r'), cells))
    return rows

def colnum(letter):
    n = 0
    for ch in letter: n = n*26 + (ord(ch)-64)
    return n

def parse(path, year):
    rows = load_xlsx(path)
    # find header row containing 'HS CODE'
    header_idx = None
    for i,(rn,cells) in enumerate(rows):
        joined = ' '.join(cells.values()).upper()
        if 'HS CODE' in joined and 'CIF' in joined:
            header_idx = i; break
    if header_idx is None:
        print('no header found'); return
    hdr = rows[header_idx][1]
    # map column letters to header names
    colmap = {colnum(k): v.strip() for k,v in hdr.items()}
    def get(cells, want):
        for k,v in cells.items():
            if colmap.get(colnum(k),'').upper().startswith(want):
                return v
        return ''
    out_rows = []
    for rn,cells in rows[header_idx+1:]:
        hs = (get(cells,'HS CODE') or '').strip()
        if not hs or not re.match(r'^\d', hs): continue
        desc = get(cells,'HS DESC') or get(cells,'HS DESCRIPTION')
        country = get(cells,'COUNTRY')
        unit = get(cells,'UNIT')
        qty = get(cells,'QUANTITY')
        cif = get(cells,'CIF')
        rate = get(cells,'RATE')
        def f(x):
            try: return float(x)
            except Exception: return None
        qtyf, ciff = f(qty), f(cif)
        unit_cif = (ciff/qtyf) if (ciff is not None and qtyf not in (None,0)) else None
        out_rows.append(dict(hs=hs, desc=desc, country=country, unit=unit,
                             qty=qtyf, cif_mvr=ciff, rate=f(rate),
                             unit_cif_mvr=unit_cif,
                             unit_cif_usd=(unit_cif/MVR_PER_USD if unit_cif else None)))
    # write CSV
    csvpath = f'imports_{year}.csv'
    with open(csvpath,'w',newline='',encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=['hs','desc','country','unit','qty','cif_mvr','rate','unit_cif_mvr','unit_cif_usd'])
        w.writeheader(); w.writerows(out_rows)
    print(f'wrote {csvpath}: {len(out_rows)} rows')
    return out_rows

def analyze(rows, year):
    total_cif = sum(r['cif_mvr'] for r in rows if r['cif_mvr'])
    # top HS by CIF
    hs_cif = defaultdict(float); hs_desc={}; hs_qty=defaultdict(float); hs_unit={}
    for r in rows:
        if r['cif_mvr']:
            hs_cif[r['hs']] += r['cif_mvr']; hs_desc[r['hs']]=r['desc']; hs_unit[r['hs']]=r['unit']
            if r['qty']: hs_qty[r['hs']] += r['qty']
    top = sorted(hs_cif.items(), key=lambda x:-x[1])[:25]
    # country shares
    c_cif = defaultdict(float)
    for r in rows:
        if r['cif_mvr']: c_cif[r['country']] += r['cif_mvr']
    topc = sorted(c_cif.items(), key=lambda x:-x[1])[:20]
    # distinct
    hs_count = len({r['hs'] for r in rows})
    country_count = len({r['country'] for r in rows})
    lines = []
    lines.append(f'# Maldives Merchandise Imports {year} — Derived Analysis\n')
    lines.append(f'- Source: Maldives Customs Service, Total Merchandise Imports {year} (published .xlsx)')
    lines.append(f'- Rows parsed: {len(rows)} (HS code × consignment country)')
    lines.append(f'- Distinct HS codes: {hs_count}; distinct consignment countries: {country_count}')
    lines.append(f'- Total CIF: MVR {total_cif:,.0f} (~USD {total_cif/MVR_PER_USD:,.0f} @ {MVR_PER_USD})')
    lines.append(f'- NOTE: CIF only. FOB is NOT published. No seller/importer names, no bill-level, no shipment frequency.\n')
    lines.append('## Top 25 HS codes by CIF value')
    lines.append('| HS | Description | Unit | Qty | CIF MVR | Unit CIF MVR | Unit CIF USD |')
    lines.append('|---|---|---|---|---|---|---|')
    for hs,cif in top:
        q = hs_qty.get(hs,0)
        uc = cif/q if q else None
        lines.append(f"| {hs} | {str(hs_desc.get(hs,''))[:60]} | {hs_unit.get(hs,'')} | {q:,.0f} | {cif:,.0f} | {uc:,.2f} | {(uc/MVR_PER_USD if uc else 0):,.2f} |")
    lines.append('\n## Top 20 countries of consignment by CIF value (supplier-origin proxy)')
    lines.append('| Country | CIF MVR | Share |')
    lines.append('|---|---|---|')
    for c,cif in topc:
        lines.append(f'| {c} | {cif:,.0f} | {100*cif/total_cif:.1f}% |')
    md = '\n'.join(lines)+'\n'
    with open(f'summary_{year}.md','w',encoding='utf-8') as fh: fh.write(md)
    print(md[:1800])

if __name__ == '__main__':
    path = sys.argv[1] if len(sys.argv)>1 else 'imp2024.xlsx'
    year = sys.argv[2] if len(sys.argv)>2 else '2024'
    rows = parse(path, year)
    if rows: analyze(rows, year)
