"""Bundle the readable FRB Lab sources into one offline HTML file."""
from pathlib import Path
import re
from export_presets import export

WEB = Path(__file__).resolve().parent


def build():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("guide-math.css", "style.css"):
        css = (WEB / name).read_text(encoding="utf-8")
        html = html.replace(f'<link rel="stylesheet" href="{name}">', f"<style>\n{css}</style>")
    scripts = re.findall('<script defer src="([^"]+)"></script>', html)
    for file in scripts:
        html = html.replace(f'<script defer src="{file}"></script>\n', '')
    code = "\n".join((WEB / name).read_text(encoding="utf-8") for name in scripts)
    assert "</script" not in code.lower()
    html = html.replace("</body>", "<script>\n" + code + "</script>\n</body>")
    return html


if __name__ == "__main__":
    export()
    (WEB.parent / "FRB-Lab.html").write_text(build(), encoding="utf-8")
