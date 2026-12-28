"""Susun halaman situs dari README.md dan docs/*.md, supaya isinya tidak dobel."""

import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site_src"
REPO = "https://github.com/onepunya/stareys"


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def sections(text: str):
    """Potong README per heading '## ', abaikan '##' di dalam blok kode."""
    title, body, fenced = "Beranda", [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if line.startswith("## ") and not fenced:
            yield title, "\n".join(body).strip()
            title, body = line[3:].strip(), []
        else:
            body.append(line)
    yield title, "\n".join(body).strip()


def find_logo(text: str):
    """Gambar pertama di README yang bukan badge: <img src=...> atau ![](...)."""
    for match in re.finditer(r'<img[^>]*?\bsrc=["\']([^"\']+)|!\[[^\]]*\]\(([^)\s]+)', text):
        src = match.group(1) or match.group(2)
        if "shields.io" not in src and "badge" not in src:
            return src
    return None


def fix_links(text: str) -> str:
    return re.sub(rf"{REPO}/blob/main/docs/([\w-]+\.md)", r"\1", text)


shutil.rmtree(OUT, ignore_errors=True)
shutil.copytree(ROOT / "docs", OUT)
readme = (ROOT / "README.md").read_text(encoding="utf-8")
logo = find_logo(readme)
if logo and not logo.startswith(("http://", "https://")):
    # path relatif: salin berkasnya ke dalam situs
    source = ROOT / logo.split("?")[0].removeprefix("./").lstrip("/")
    target = f"assets/{source.name}"
    (OUT / "assets").mkdir(exist_ok=True)
    shutil.copy(source, OUT / target)
    readme = readme.replace(logo, target)
    logo = target
nav = []
for title, body in sections(readme):
    if title == "Documentation" or not body:
        continue
    name = "index.md" if title == "Beranda" else f"{slug(title)}.md"
    heading = "" if name == "index.md" else f"# {title}\n\n"
    (OUT / name).write_text(heading + fix_links(body) + "\n", encoding="utf-8")
    nav.append({title: name})
for title, name in (("Client", "client.md"), ("Events", "events.md"), ("Parity Baileys", "PARITY.md")):
    if (OUT / name).exists():
        nav.append({title: name})

config = {
    "site_name": "Stareys",
    "site_description": "Python library for WhatsApp",
    "site_url": "https://onepunya.github.io/stareys/",
    "repo_url": REPO,
    "docs_dir": "site_src",
    "theme": {
        "name": "material",
        "features": ["content.code.copy", "navigation.footer", "search.suggest"],
        "palette": [
            {"media": "(prefers-color-scheme: light)", "scheme": "default", "primary": "teal",
             "toggle": {"icon": "material/weather-night", "name": "Mode gelap"}},
            {"media": "(prefers-color-scheme: dark)", "scheme": "slate", "primary": "teal",
             "toggle": {"icon": "material/weather-sunny", "name": "Mode terang"}},
        ],
    },
    "markdown_extensions": ["admonition", "tables", "pymdownx.superfences", {"toc": {"permalink": True}}],
    "nav": nav,
}
if logo:
    config["theme"]["logo"] = logo
    config["theme"]["favicon"] = logo
# JSON juga YAML yang sah
(ROOT / "mkdocs.yml").write_text(json.dumps(config, indent=2), encoding="utf-8")
