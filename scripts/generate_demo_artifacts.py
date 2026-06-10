from __future__ import annotations

from pathlib import Path
import json
import shutil

import markdown

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / 'data' / 'processed'
RUNS = PROCESSED / 'agent_traces'
LEGACY_RUNS = PROCESSED / 'obsidian_runs'
DOCS_EXAMPLES = ROOT / 'docs' / 'examples'

HTML_TEMPLATE = '''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Marketing Intelligence Report Sample</title>
  <style>
    body {{ margin: 0; background: #0b1020; color: #e2e8f0; font-family: Inter, Arial, sans-serif; }}
    main {{ max-width: 920px; margin: 0 auto; padding: 56px 28px 96px; }}
    article {{ background: rgba(15, 23, 42, 0.75); border: 1px solid rgba(148, 163, 184, 0.15); border-radius: 28px; padding: 40px; box-shadow: 0 16px 60px rgba(15, 23, 42, 0.45); }}
    h1 {{ font-size: 2.4rem; margin: 0 0 24px; color: white; }}
    h2 {{ font-size: 1.35rem; margin-top: 32px; padding-top: 20px; border-top: 1px solid rgba(148, 163, 184, 0.15); color: white; }}
    h3 {{ font-size: 1.05rem; margin-top: 24px; color: white; }}
    p, li {{ line-height: 1.8; font-size: 0.97rem; color: #cbd5e1; }}
    code {{ background: rgba(148, 163, 184, 0.12); padding: 2px 6px; border-radius: 8px; color: #f8fafc; }}
    a {{ color: #93c5fd; }}
    ul, ol {{ padding-left: 1.5rem; }}
  </style>
</head>
<body>
  <main>
    <article>
      {body}
    </article>
  </main>
</body>
</html>
'''


def latest_file(pattern: str) -> Path:
    files = sorted(PROCESSED.glob(pattern), key=lambda item: item.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit(f'No files found for {pattern}')
    return files[0]


def main() -> int:
    DOCS_EXAMPLES.mkdir(parents=True, exist_ok=True)
    try:
        report_path = latest_file('report_*.md')
        run_id = report_path.stem.replace('report_', '').split('_')[0]
    except SystemExit:
        report_path = latest_file('Obsidian_Intelligence_Report_*.md')
        run_id = report_path.stem.replace('Obsidian_Intelligence_Report_', '').split('_')[0]
    report_text = report_path.read_text(encoding='utf-8')
    html_body = markdown.markdown(report_text, extensions=['extra', 'sane_lists'])

    report_md_target = DOCS_EXAMPLES / 'obsidian_intelligence_report_sample.md'
    report_html_target = DOCS_EXAMPLES / 'obsidian_intelligence_report_sample.html'
    dashboard_json_target = DOCS_EXAMPLES / 'dashboard_snapshot.json'

    shutil.copyfile(report_path, report_md_target)
    report_html_target.write_text(HTML_TEMPLATE.format(body=html_body), encoding='utf-8')

    dashboard_path = RUNS / f'{run_id}_dashboard.json'
    if not dashboard_path.exists():
        dashboard_path = LEGACY_RUNS / f'{run_id}_dashboard.json'
    if dashboard_path.exists():
        payload = json.loads(dashboard_path.read_text(encoding='utf-8'))
        dashboard_json_target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')

    print(json.dumps({
        'report_markdown': str(report_md_target),
        'report_html': str(report_html_target),
        'dashboard_snapshot': str(dashboard_json_target),
        'source_report': str(report_path),
    }, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
