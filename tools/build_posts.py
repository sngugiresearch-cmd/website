#!/usr/bin/env python3
"""Render the articles in content/ with Pandoc and sync the homepage, RSS and sitemap."""

from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
BASE = "https://stanleyngugi.netlify.app"
GITHUB = "https://github.com/stanleyngugi"
POSTS = (
    {
        "slug": "formally-verified-c",
        "repo": f"{GITHUB}/formally-verified-code-rl",
        "published": "2026-09-13",
        "modified": "2026-12-24",
        "description": "An RL environment where the model writes C against a fixed ACSL contract and the reward comes from Frama-C proving it, with 64 small tasks so far (and a reward that can still be gamed, which is explained near the top).",
    },
    {
        "slug": "mathcheck-rl",
        "repo": f"{GITHUB}/mathcheck-rl",
        "published": "2026-09-12",
        "modified": "2026-12-24",
        "description": "An RL environment for maths where the reward comes from checking the model's answer against the problem's specification in Lean, not against a stored answer.",
    },
    {
        "slug": "2026-08-22-grammar-constrained-decoding-lean",
        "repo": f"{GITHUB}/ai-proof-grammars",
        "published": "2026-08-22",
        "modified": "2026-12-24",
        "description": "A small grammar for Lean proof steps, built from Mathlib, takes Qwen from 420/640 to 640/640 accepted first lines, but it also accepts English sentences.",
    },
    {
        "slug": "taming_polysemanticity",
        "repo": f"{GITHUB}/taming_polysemanticity",
        "published": "2025-10-19",
        "modified": "2026-12-24",
        "description": "I trained a small MLP under all 16 combinations of init, noise, regularisation and activation to see how they change what an SAE finds in it, and GELU made the biggest difference with L2 a smaller and less certain one.",
    },
)


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def write(path, text):
    (ROOT / path).write_text(text, encoding="utf-8", newline="\n")


def to_html(markdown):
    html = subprocess.run(
        ["pandoc", "--from=gfm+tex_math_dollars", "--to=html", "--mathml", "--wrap=none", "--no-highlight"],
        input=markdown, text=True, encoding="utf-8", capture_output=True, check=True,
    ).stdout
    # Long formulas and tables scroll inside the article on narrow screens.
    html = re.sub(
        r'<p>\s*(<math display="block".*?</math>)\s*</p>',
        r'<div class="math-display" tabindex="0" role="region" aria-label="Scrollable mathematical formula">\1</div>',
        html, flags=re.S,
    )
    html = html.replace(
        "<table>",
        '<div class="table-wrap" tabindex="0" role="region" aria-label="Scrollable data table"><table>',
    ).replace("</table>", "</table></div>")
    headings = re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', html)
    links = "\n".join(f'<li><a href="#{anchor}">{label}</a></li>' for anchor, label in headings)
    contents = (
        '<details class="article-contents"><summary>In this article</summary>'
        f'<nav aria-label="Article contents"><ul>{links}</ul></nav></details>\n'
    )
    return html.replace("<h2 ", contents + "<h2 ", 1)


def render(post):
    slug, repo = post["slug"], post["repo"]
    source = read(f"content/{slug}.md")
    heading, body = source.split("\n", 1)
    title = heading.removeprefix("# ").strip()
    url = f"{BASE}/posts/{slug}"
    minutes = (len(source.split()) + 219) // 220
    year, month = post["published"].split("-")[:2]

    template = read("posts/_template.html")
    prefix = template.split('<article class="prose">', 1)[0]
    suffix = template.split("</article>", 1)[1]
    prefix = re.sub(r"<!--.*?-->\s*", "", prefix, flags=re.S)
    for placeholder, value in (
        ("[Post Title]", escape(title)),
        ("[One-sentence summary of the post.]", escape(post["description"])),
        ("[filename]", slug),
        ("[YYYY-MM-DD]", post["published"]),
    ):
        prefix = prefix.replace(placeholder, value)
    metadata = {
        "@context": "https://schema.org", "@type": "Article", "@id": url + "#article",
        "headline": title, "description": post["description"],
        "author": {"@type": "Person", "@id": BASE + "/#person", "name": "Stanley Ngugi",
                   "url": BASE + "/", "sameAs": [GITHUB]},
        "datePublished": post["published"], "dateModified": post["modified"],
        "url": url, "mainEntityOfPage": url,
    }
    prefix = prefix.replace(
        "</head>",
        f'<link rel="canonical" href="{url}">\n'
        f'<script type="application/ld+json">{json.dumps(metadata, ensure_ascii=False)}</script>\n</head>',
    )
    months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    bib = (
        f"@misc{{ngugi{year}{re.sub('[^a-z]', '', slug)},\n"
        f"  title = {{{title}}},\n  author = {{Ngugi, Stanley}},\n"
        f"  year = {{{year}}},\n  month = {{{months[int(month) - 1]}}},\n  url = {{{url}}},\n"
        f"  note = {{Code: {repo}}}\n}}\n"
    )
    write(f"citations/{slug}.bib", bib)
    article = (
        '<article class="prose">\n'
        f'<header class="article-header"><h1>{escape(title)}</h1>\n'
        f'<div class="entry-date">By <a href="/" rel="author">Stanley Ngugi</a>, {minutes} min read. '
        f'<a href="{repo}">Code</a></div></header>\n'
        f"{to_html(body)}\n"
        '<div class="cite-box"><div class="cite-label">Cite this post</div>\n'
        f'<p><a href="/citations/{slug}.bib" download>Download BibTeX</a></p>\n'
        f"<pre><code>{escape(bib)}</code></pre></div>\n"
        "</article>"
    )
    write(f"posts/{slug}.html", prefix + article + suffix)
    return {"sha256": sha256(source.encode("utf-8")).hexdigest(), "output": f"posts/{slug}.html",
            "title": title, "reading_minutes": minutes}


def sync(text, pattern, replacement, slug):
    text, count = re.subn(pattern, lambda m: replacement(m), text, flags=re.S)
    if count != 1:
        raise RuntimeError(f"Expected one entry for {slug}, found {count}")
    return text


def main():
    manifest = {}
    index, rss, sitemap = read("index.html"), read("rss.xml"), read("sitemap.xml")
    for post in POSTS:
        slug = post["slug"]
        manifest[f"{slug}.md"] = record = render(post)
        title, description = escape(record["title"], quote=False), escape(post["description"], quote=False)
        url = re.escape(f"{BASE}/posts/{slug}")
        index = sync(
            index,
            rf'(<a href="/posts/{re.escape(slug)}" class="entry">\s*<span class="entry-title">)[^<]*'
            r'(</span>\s*<div class="entry-desc">)[^<]*',
            lambda m: m[1] + title + m[2] + description, slug,
        )
        rss = sync(
            rss,
            rf"(<item>\s*<title>)[^<]*(</title>\s*<link>{url}</link>\s*<guid[^>]*>[^<]*</guid>\s*"
            r"<pubDate>[^<]*</pubDate>\s*<description>)[^<]*",
            lambda m: m[1] + title + m[2] + description, slug,
        )
        sitemap = sync(
            sitemap, rf"(<loc>{url}</loc>\s*<lastmod>)[^<]*", lambda m: m[1] + post["modified"], slug,
        )
    write("index.html", index)
    write("rss.xml", rss)
    write("sitemap.xml", sitemap)
    write("content/manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(f"Rendered {len(POSTS)} articles and synced the homepage, RSS and sitemap.")


if __name__ == "__main__":
    main()
