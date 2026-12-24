# Stanley Ngugi's website

Static HTML, CSS, and JavaScript. Serve this directory locally with
`python3 -m http.server 8765`, then visit `http://localhost:8765`.

## Design

One typeface, Source Serif 4 (self-hosted in `assets/fonts/`, SIL Open Font
License), in one 640px column. Monospace is only for code and blue is only for
links. Colours follow the system theme, and the header button overrides it.
All styles are in `styles.css`; new posts start from `posts/_template.html`.

## Articles

Each article is a Markdown file in `content/`, named after its URL. The title is
the first line. Descriptions, dates and code links are at the top of
`tools/build_posts.py`. To change an article, edit its Markdown and run:

```bash
python3 tools/build_posts.py
python3 tools/check_posts.py
```

The build needs Pandoc 3. It writes the page, its BibTeX file and
`content/manifest.json`, and updates the homepage, RSS and sitemap. Update the
article's `modified` date when the content changes. A new article also needs an
entry in `index.html`, `rss.xml` and `sitemap.xml`, copied from an existing one.

The two grammar articles were merged in December 2026, and so were the MathCheck
RL and Engine articles. The old addresses redirect. The original August 22
grammar posts stay in `archive/revisions/` with a revision notice and `noindex`.
Their figures come from `analysis/figures.py` in `ai-proof-grammars`.

## Publication dates

The homepage shows titles and descriptions without dates, keeping attention on
the work rather than publishing cadence. RSS, citation metadata, sitemap records,
and article history retain the real publication and revision dates. Revisions use
an accurate `dateModified`; original publication dates are never backdated or
redistributed for presentation.

## Search visibility

The live site's canonical address is `https://stanleyngugi.netlify.app/`.
Article and CV canonical URLs use Netlify's extensionless Pretty URLs. The
homepage, article metadata, sitemap, citation URLs, and feed links agree on
those addresses. Existing RSS GUIDs remain stable for subscribers.

The homepage identifies Stanley Ngugi through Person, ProfilePage, and WebSite
structured data. Articles link their author back to the same identity. Update
the verified `sameAs` links if another public author profile is added.

Retired `/research`, `/posts`, and `/about` overview routes redirect permanently
to the current homepage or its corresponding section. The archived
revisions use an `X-Robots-Tag: noindex` header. They remain
crawlable so search engines can read that instruction; a robots.txt crawl block
would prevent them from seeing it.

After deployment, open Google Search Console for this site's URL-prefix
property, submit `sitemap.xml`, and inspect the homepage, `/cv`, and the four
articles. Check the live redirects for `/research` and `/posts`,
and confirm an archived revision returns the noindex header. Keep the existing
Google verification file. Source changes cannot submit indexing requests on
their own, and search engines choose when to refresh snippets.
