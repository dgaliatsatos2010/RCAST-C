#!/usr/bin/env python3
"""RCAST-C reproducibility bridge and site-level Word reporting.

Reuses the frozen RCAST v0.7 estimator without modifying its calculations.
Required local inputs: original screened centre-stratum aggregates from the
combined official 2020-2022 Rio de Janeiro source and the historically verified
61-hospital CNES whitelist. Neither is bundled with the manuscript.

The original analysis cannot be reconstructed from the manuscript's summary
statistics. No per-site values are imputed by this script.
"""
import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REQUIRED_STRATA = ('Female <55', 'Female >=55', 'Male <55', 'Male >=55')
METHODS = ('RCAST-C', 'Median', 'Pooled')
REPORTED = {'RCAST-C': 11.80, 'Median': 11.80, 'Pooled': 12.39}
REPORTED_WIDTH_RCAST = 89.83


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def prepare_verified_aggregates(source_path, hospital_codes_path, output_path,
                                expected_hospitals=61, expected_records=46727):
    hospital_codes = json.loads(Path(hospital_codes_path).read_text(encoding='utf-8'))
    if not isinstance(hospital_codes, list) or len(set(hospital_codes)) != len(hospital_codes):
        raise ValueError('Hospital whitelist must be a unique JSON list of exact CNES identifiers')
    hospital_codes = set(map(str, hospital_codes))
    if len(hospital_codes) != expected_hospitals:
        raise ValueError(f'Expected {expected_hospitals} hospitals; received {len(hospital_codes)}')
    by_site = defaultdict(dict)
    with open(source_path, encoding='utf-8', newline='') as fh:
        rd = csv.DictReader(fh)
        if not {'site', 'stratum', 'n', 'positive'} <= set(rd.fieldnames or []):
            raise ValueError('Input requires site,stratum,n,positive columns')
        for row in rd:
            site, stratum = row['site'].strip(), row['stratum'].strip()
            if site not in hospital_codes:
                continue
            n, positive = int(row['n']), int(row['positive'])
            if stratum not in REQUIRED_STRATA or stratum in by_site[site]:
                raise ValueError('Invalid or duplicate stratum for site ' + site)
            if n < 20 or not 0 <= positive <= n:
                raise ValueError('Invalid n or positive count for site ' + site)
            by_site[site][stratum] = (n, positive)
    if set(by_site) != hospital_codes:
        raise ValueError('Source aggregates do not cover all verified hospital identifiers')
    total_records = 0
    output_rows = []
    for site in sorted(hospital_codes):
        if set(by_site[site]) != set(REQUIRED_STRATA):
            raise ValueError('Missing age-sex stratum for ' + site)
        centre_n = sum(v[0] for v in by_site[site].values())
        if centre_n < 200:
            raise ValueError('Hospital size below frozen minimum: ' + site)
        total_records += centre_n
        for stratum in REQUIRED_STRATA:
            n, positive = by_site[site][stratum]
            output_rows.append({'site': site, 'stratum': stratum,
                                'n': n, 'positive': positive})
    if expected_records is not None and total_records != expected_records:
        raise ValueError(f'Complete-record count {total_records} does not match {expected_records}')
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open('w', encoding='utf-8', newline='') as fh:
        wr = csv.DictWriter(fh, fieldnames=['site', 'stratum', 'n', 'positive'])
        wr.writeheader()
        wr.writerows(output_rows)
    return {site: sum(n for n, pos in by_site[site].values()) for site in sorted(hospital_codes)}


def safe_float(value):
    val = float(value)
    if not math.isfinite(val):
        raise ValueError('Non-finite scoring value')
    return val


def validate_result_rows(score_path, expected_test=16):
    with open(score_path, encoding='utf-8', newline='') as fh:
        rows = list(csv.DictReader(fh))
    if len(rows) != 3 * expected_test:
        raise ValueError(f'Expected {3 * expected_test} scoring rows; found {len(rows)}')
    by_site = defaultdict(dict)
    for r in rows:
        site, method = r['site'], r['method']
        if method not in METHODS or method in by_site[site]:
            raise ValueError('Unexpected method or duplicate site/method')
        for field in ('observed', 'prediction', 'abs_error_pp', 'interval_lower',
                      'interval_upper', 'interval_width_pp', 'nearest_l1'):
            safe_float(r[field])
        for flag in ('approve', 'covered', 'false_approve', 'false_abstain'):
            if r[flag] not in ('0', '1'):
                raise ValueError('Nonbinary flag: ' + flag)
        if abs(abs(safe_float(r['observed']) - safe_float(r['prediction'])) * 100 - safe_float(r['abs_error_pp'])) > 1e-6:
            raise ValueError('Absolute error inconsistency')
        by_site[site][method] = r
    if len(by_site) != expected_test or any(set(s) != set(METHODS) for s in by_site.values()):
        raise ValueError('Incomplete or unexpected site/method combinations')
    return by_site


def summarize(by_site):
    out = {}
    for method in METHODS:
        arr = [r[method] for r in by_site.values()]
        out[method] = {'MAE_pp': sum(float(v['abs_error_pp']) for v in arr) / len(arr),
                       'mean_interval_width_pp': sum(float(v['interval_width_pp']) for v in arr) / len(arr),
                       'authorizations': sum(int(v['approve']) for v in arr),
                       'coverage_count': sum(int(v['covered']) for v in arr),
                       'false_authorizations': sum(int(v['false_approve']) for v in arr),
                       'false_abstentions': sum(int(v['false_abstain']) for v in arr)}
    return out


def make_report(output_docx, by_site, site_n, stats, raw_source_sha, code_sha,
                show_site_ids=False):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.shared import Inches, Pt
    from docx.enum.section import WD_ORIENT
    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = Inches(11.69), Inches(8.27)
    sec.top_margin = sec.bottom_margin = Inches(.70)
    sec.left_margin = sec.right_margin = Inches(.65)
    normal = doc.styles['Normal']; normal.font.name = 'Aptos'; normal.font.size = Pt(9)
    doc.add_heading('RCAST-C: hospital-level held-out results', 0)
    doc.add_paragraph('Automatically generated from a local, independently supplied scoring input. '
                      'Sixteen held-out hospital units; one site is the entire 2020–2022 combined period. '
                      'Underlying records are not included.')
    doc.add_heading('Summary of calculated quantities', level=1)
    t = doc.add_table(rows=1, cols=6); t.style = 'Light Shading Accent 1'
    for cell,label in zip(t.rows[0].cells, ['Method','MAE (pp)','Width (pp)','Covered','Authorised','False abstentions']):cell.text=label
    for method, values in stats.items():
        c=t.add_row().cells
        for cell, val in zip(c,[method,f"{values['MAE_pp']:.4f}",f"{values['mean_interval_width_pp']:.4f}",str(values['coverage_count'])+'/16',str(values['authorizations'])+'/16',str(values['false_abstentions'])]):cell.text=val
    doc.add_heading('Table S3a. Hospital-specific predictions and absolute errors', level=1)
    t=doc.add_table(rows=1, cols=9);t.style='Light Shading Accent 1';t.alignment=WD_TABLE_ALIGNMENT.CENTER
    headers=['Site','n','Observed %','RCAST-C %','RCAST-C |error| pp','Median %','Median |error| pp','Pooled %','Pooled |error| pp']
    for c,h in zip(t.rows[0].cells,headers):c.text=h
    order=sorted(by_site)
    for i,site in enumerate(order,1):
        m=by_site[site];row=t.add_row().cells
        label=site if show_site_ids else f'T{i:02d}'
        vals=[label,str(site_n[site]),f"{100*float(m['RCAST-C']['observed']):.2f}"]
        for met in METHODS:
            vals.extend([f"{100*float(m[met]['prediction']):.2f}",f"{float(m[met]['abs_error_pp']):.2f}"])
        for c,v in zip(row,vals):c.text=v
    doc.add_heading('Table S3b. RCAST-C interval and decision diagnostics', level=1)
    t=doc.add_table(rows=1,cols=8);t.style='Light Shading Accent 1'
    hdr=['Site','CI lower %','CI upper %','Width pp','Covered','Authorised','False abstain','Nearest L1']
    for c,h in zip(t.rows[0].cells,hdr):c.text=h
    for i,site in enumerate(order,1):
        r=by_site[site]['RCAST-C']; c=t.add_row().cells
        vals=[site if show_site_ids else f'T{i:02d}',f"{float(r['interval_lower'])*100:.2f}",f"{float(r['interval_upper'])*100:.2f}",f"{float(r['interval_width_pp']):.2f}",r['covered'],r['approve'],r['false_abstain'],f"{float(r['nearest_l1']):.4f}"]
        for cell,val in zip(c,vals):cell.text=val
    doc.add_heading('Provenance and interpretation', level=1)
    doc.add_paragraph('Site labels T01–T16 are an output ordering, not identifiers, unless the --show-site-ids option was used. '
                      'Mean absolute errors are computed equally across sites. Authorisation is a permission rule for use of a centre-level fraction, not a claim of clinical safety.')
    doc.add_paragraph('Selected-aggregate SHA-256: ' + raw_source_sha)
    doc.add_paragraph('Frozen evaluator SHA-256: ' + code_sha)
    doc.save(output_docx)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--all-aggregates', type=Path, required=True)
    p.add_argument('--hospital-codes', type=Path, required=True)
    p.add_argument('--frozen-evaluator', type=Path, required=True)
    p.add_argument('--output-dir', type=Path, required=True)
    p.add_argument('--expected-records', type=int, default=46727)
    p.add_argument('--match-manuscript', action='store_true', help='Fail if headline estimates differ by >0.02 pp')
    p.add_argument('--show-site-ids', action='store_true')
    args=p.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    selected=args.output_dir/'hospital61_stratum_aggregates.csv'
    site_n=prepare_verified_aggregates(args.all_aggregates,args.hospital_codes,selected,
                                         expected_records=args.expected_records)
    results_dir=args.output_dir/'scoring'
    subprocess.run([sys.executable,str(args.frozen_evaluator),'--aggregates',str(selected),'--out',str(results_dir)],check=True)
    scored=results_dir/'v07_test_results_LOCAL.csv'
    if not scored.exists():raise RuntimeError('Frozen evaluator did not produce a test scoring file')
    by_site=validate_result_rows(scored)
    if not set(by_site).issubset(site_n):raise RuntimeError('Site scoring includes unknown hospital')
    stats=summarize(by_site)
    if args.match_manuscript:
        for method,target in REPORTED.items():
            if abs(stats[method]['MAE_pp'] - target) > .02:
                raise RuntimeError(f'Reported {method} MAE {target} does not match calculated {stats[method]["MAE_pp"]}')
            if stats[method]['authorizations'] != 0:
                raise RuntimeError(f'Reported 0 authorisations for {method}; got {stats[method]["authorizations"]}')
        if abs(stats['RCAST-C']['mean_interval_width_pp'] - REPORTED_WIDTH_RCAST) > .02:
            raise RuntimeError('RCAST-C interval width differs from manuscript')
    output_docx=args.output_dir/'RCAST_Hospital_Level_Results_CALCULATED.docx'
    make_report(output_docx,by_site,site_n,stats,sha256(selected),sha256(args.frozen_evaluator),args.show_site_ids)
    print(json.dumps({'report':str(output_docx),'sites':len(by_site),'metrics':stats},indent=2))

if __name__=='__main__':main()
