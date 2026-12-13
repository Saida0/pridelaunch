"""Build offline-demo/pridelaunch_demo.html: the real frontend + an in-browser copy of the API.

    python offline-demo/build_demo.py

The result is one HTML file that works without Python (double-click to open). Data is kept in memory only.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
OUT = Path(__file__).resolve().parent / "pridelaunch_demo.html"
XLSX_CDN = "https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"


def main() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    mock = (Path(__file__).resolve().parent / "mock-api.js").read_text(encoding="utf-8")
    for name, key in [("coa_with_errors.csv", "__COA_WITH_ERRORS__"), ("coa_clean.csv", "__COA_CLEAN__")]:
        text = (ROOT / "demo" / name).read_text(encoding="utf-8")
        mock = mock.replace(f'"{key}"', json.dumps(text))
    meta = ('<meta name="description" content="PrideLaunch demo: an ERP implementation and data migration '
            'control center. Upload chart of accounts CSV files, see rule errors by row, approve and export an '
            'import file, track UAT, milestones and defects, and watch a 0 to 100 go-live readiness score with a gate at 85.">')
    banner = ('<div class="demo-banner">Offline demo: runs fully in your browser with sample data; nothing is saved. '
              'The full app (FastAPI + database) is in the pridelaunch-app folder.</div>')
    html = html.replace("</title>", "</title>\n  " + meta, 1)
    html = html.replace('<link rel="stylesheet" href="/static/style.css">',
                        f"<style>\n{css}\n.demo-banner {{ background: #fff4d6; color: #5c4400; text-align: center; "
                        f"padding: 6px 12px; font-size: 13px; }}\n</style>")
    html = html.replace("<body>", "<body>\n" + banner, 1)
    html = html.replace('<script src="/static/app.js"></script>',
                        f'<script src="{XLSX_CDN}"></script>\n<script>\n{mock}\n</script>\n<script>\n{app_js}\n</script>')
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
