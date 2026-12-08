#!/usr/bin/env python3
"""Build the firecrawl-knowledge-ingest JSON deliverable in the exact requested shape.
Sections: import files, export files, broker directory, seller directory, correlation chunks.
"""
import re, csv, json, time, html

ROOT='/Users/asifm/Documents/Craft Anything/ibay-com-mv/research/maldives-customs'
TMP='/private/var/folders/4c/p3v3x15d6379mv2_hsnj1yvw0000gn/T/opencode'
PORTAL='https://www.customs.gov.mv'
BROKER_PDF=f'{PORTAL}/d/Customs%20Broker%20List%20-%20Active.pdf'

def parse_brokers():
    """Line-based: also recovers blank rows and malformed email domains, preserving defects."""
    txt=open(f'{TMP}/brokers.txt').read()
    out=[]
    line_re=re.compile(r'^\s*(\d+)\s+(B\d+)\s*(.*)$')
    for line in txt.splitlines():
        m=line_re.match(line)
        if not m: continue
        n,lic,rest=m.groups()
        emails=[]
        company=rest.strip()
        for tok in rest.split():
            if '@' in tok:
                tok=tok.strip(';,/()')
                # repair a mistyped comma in the TLD, e.g. @gmail,com
                if ',' in tok and '.' not in tok.split('@')[-1]:
                    tok=tok.replace(',','.')
                emails.append(html.unescape(tok))
                company=company.replace(tok,'')
        company=html.unescape(company).strip(' ;,/-')
        out.append(dict(no=int(n), license_no=lic, company=company, emails=emails))
    return out

def main():
    brokers=parse_brokers()
    with open(f'{ROOT}/customs_brokers.csv','w',newline='',encoding='utf-8') as fh:
        w=csv.writer(fh); w.writerow(['no','license_no','company','emails'])
        for b in brokers: w.writerow([b['no'],b['license_no'],b['company'],'; '.join(b['emails'])])
    print(f'parsed {len(brokers)} brokers')

    site=[l.strip() for l in open(f'{ROOT}/customs_site_map.txt') if l.strip().startswith('/d/')]
    imports=[l for l in site if 'import' in l.lower()]
    exports=[l for l in site if 'export' in l.lower()]

    sellers=list(csv.DictReader(open(f'{ROOT}/seller_profiles.csv')))
    chunks=list(csv.DictReader(open(f'{ROOT}/serving_chunk_correlation.csv')))

    extracted=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
    sections=[]
    def article(title,url,section,content,metadata):
        return dict(title=title,url=url,section=section,content=content,metadata=metadata)

    arts=[]
    for l in imports:
        yr=(re.search(r'(20\d{2})',l) or [None,'n/a'])[1]
        arts.append(article(l.split('/')[-1], PORTAL+l, 'Import statistics',
            f'Maldives Customs merchandise import statistics workbook ({yr}).',
            dict(kind='import-workbook', year=yr, granularity='HS x country of consignment')))
    sections.append(dict(name='Import statistics', articleCount=len(arts), articles=arts))

    arts=[]
    for l in exports:
        yr=(re.search(r'(20\d{2})',l) or [None,'n/a'])[1]
        arts.append(article(l.split('/')[-1], PORTAL+l, 'Export statistics',
            f'Maldives Customs merchandise export statistics workbook ({yr}).',
            dict(kind='export-workbook', year=yr)))
    sections.append(dict(name='Export statistics', articleCount=len(arts), articles=arts))

    # derived export analysis (FOB basis)
    arts=[]
    for r in csv.DictReader(open(f'{ROOT}/export_totals.csv')):
        arts.append(article(f"Exports {r['year']} (FOB)", PORTAL+'/Statistics', 'Export analysis',
            f"FOB MVR {r['total_fob_mvr']}; {r['rows']} rows; {r['destinations']} destinations.",
            dict(kind='export-total', year=r['year'], total_fob_usd=r['total_fob_usd'], basis='FOB')))
    for r in list(csv.DictReader(open(f'{ROOT}/export_destinations.csv')))[:12]:
        arts.append(article(f"Destination: {r['country']}", PORTAL+'/Statistics', 'Export analysis',
            f"2024 FOB USD {r['fob_usd']} ({r['share_pct']}% of exports).",
            dict(kind='export-destination', country=r['country'], share_pct=r['share_pct'])))
    sections.append(dict(name='Export analysis', articleCount=len(arts), articles=arts))

    arts=[]
    for b in brokers:
        arts.append(article(b['company'], BROKER_PDF, 'Broker directory',
            '; '.join(b['emails']),
            dict(kind='licensed-customs-broker', license_no=b['license_no'], emails=b['emails'], source='Maldives Customs Service')))
    sections.append(dict(name='Broker directory', articleCount=len(arts), articles=arts))

    arts=[]
    for s in sellers:
        arts.append(article(s['seller'], s['profile_url'] or 'https://ibay.com.mv/', 'Seller directory',
            f"{s['listings']} listings; priced range MVR {s['price_min']}-{s['price_max']}.",
            dict(kind='marketplace-seller', listings=s['listings'], phone=s['phone'],
                 price_min=s['price_min'], price_max=s['price_max'])))
    sections.append(dict(name='Seller directory', articleCount=len(arts), articles=arts))

    arts=[]
    for c in chunks:
        arts.append(article(c['chunk'], PORTAL+'/Statistics', 'Correlation chunks',
            f"Import CIF USD {c['import_cif_usd_2024']}; unit landed USD {c['import_unit_cif_usd']}; {c['listings']} listings; {c['price_groups']} price groups.",
            dict(kind='category-chunk', hs_prefix=c['hs_prefix'], import_cif_usd=c['import_cif_usd_2024'],
                 listings=c['listings'], price_groups=c['price_groups'], top_spread_pct=c['top_spread_pct'])))
    sections.append(dict(name='Correlation chunks', articleCount=len(arts), articles=arts))

    doc=dict(source='Maldives Customs Service', url=PORTAL+'/Statistics', extractedAt=extracted,
             totalArticles=sum(s['articleCount'] for s in sections), sections=sections)
    json.dump(doc, open(f'{ROOT}/ingest.json','w'), indent=2, ensure_ascii=False)
    print(f"wrote ingest.json: {doc['totalArticles']} articles across {len(sections)} sections")
    for s in sections: print(f"  {s['name']}: {s['articleCount']}")

if __name__=='__main__': main()
