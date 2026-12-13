#!/usr/bin/env python3
"""Generate RSS with FULL article text for Kyobunkwan Narnia 'exciting new
releases' (きになる新刊). List pages:
https://www.kyobunkwan.co.jp/narnia/exciting-new-releases/ (+ /page/N/)
Article body is the <div class="column-block-editor"> block on each entry
page, embedded as content:encoded. Stdlib only.
"""
import urllib.request, re, json, os, html as htmlmod
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
from urllib.parse import quote, urljoin
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
BASE = "https://www.kyobunkwan.co.jp"
LIST_URL = BASE + "/narnia/exciting-new-releases/"
PAGES = 3  # 12 entries per page -> enough for the 30-item cap
HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", errors="ignore")

def clean(s):
    return htmlmod.unescape(re.sub("<[^>]+>", "", s or "")).strip()

def absurl(u):
    return quote(urljoin(BASE + "/", u), safe=":/?#[]@!$&'()*+,;=%")

def mime_of(url):
    u = url.lower()
    if ".png" in u: return "image/png"
    if ".gif" in u: return "image/gif"
    if ".webp" in u: return "image/webp"
    return "image/jpeg"

def extract_div(html_text, start_idx):
    """Return the full <div ...>...</div> block starting at start_idx (div-depth aware)."""
    depth = 0
    for m in re.finditer(r"<div\b|</div>", html_text[start_idx:]):
        if m.group(0) == "</div>":
            depth -= 1
            if depth == 0:
                return html_text[start_idx:start_idx + m.end()]
        else:
            depth += 1
    return ""

def article_body(url):
    """Fetch an entry page and return the column-block-editor HTML ('' on failure)."""
    try:
        page = fetch(url)
    except Exception:
        return ""
    m = re.search(r'<div class="column-block-editor">', page)
    if not m:
        return ""
    body = extract_div(page, m.start())
    body = re.sub(r"<script\b.*?</script>", "", body, flags=re.S | re.I)
    body = re.sub(r"<style\b.*?</style>", "", body, flags=re.S | re.I)
    def absattr(m):
        attr, u = m.group(1), m.group(2)
        if u.startswith(("http://", "https://", "data:", "#", "mailto:")):
            return m.group(0)
        return f'{attr}="{absurl(urljoin(url, u))}"'
    body = re.sub(r'(src|href)="([^"]+)"', absattr, body)
    return body.strip()

def parse_list(html_text):
    items = []
    for m in re.finditer(r'<a class="entry_link" href="([^"]+)">(.*?)</a>', html_text, re.S):
        url, block = m.group(1), m.group(2)
        tm = re.search(r'<time datetime="([\d-]+)"', block)
        ti = re.search(r'<h3 class="entry_list_title">(.*?)</h3>', block, re.S)
        im = re.search(r'<img src="([^"]+)"', block)
        tags = [clean(t) for t in re.findall(r'<span class="tag-label">(.*?)</span>', block, re.S)]
        if not tm or not ti:
            continue
        dt = datetime.strptime(tm.group(1), "%Y-%m-%d").replace(hour=10, minute=0, tzinfo=JST)
        items.append({"title": clean(ti.group(1)), "date": dt, "url": absurl(url),
                      "thumb": absurl(im.group(1)) if im else "", "tags": tags})
    return items

def main():
    by_url = {}
    for p in range(1, PAGES + 1):
        url = LIST_URL if p == 1 else f"{LIST_URL}page/{p}/"
        for it in parse_list(fetch(url)):
            by_url.setdefault(it["url"], it)
    items = sorted(by_url.values(), key=lambda x: x["date"], reverse=True)[:30]
    # Repo/Actions mode (FEED_OUT set): if the published feed already has the
    # same items in the same order, skip body fetches and rewriting entirely.
    feed_out = Path(os.environ.get("FEED_OUT", HERE / "feed.xml"))
    if "FEED_OUT" in os.environ and os.environ.get("FORCE_WRITE") != "1" and feed_out.exists():
        try:
            old_root = ET.parse(feed_out).getroot()
            old_links = [it.findtext("link") for it in old_root.find("channel").findall("item")]
            if old_links == [it["url"] for it in items]:
                print("no change: published feed already up to date")
                return
        except Exception:
            pass
    for it in items:
        it["body"] = article_body(it["url"])
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    now = datetime.now(JST)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
             "<channel>", "<title>きになる新刊 | 教文館ナルニア国</title>",
             f"<link>{LIST_URL}</link>",
             "<description>教文館ナルニア国「きになる新刊」の記事（非公式フィード、本文全文入り）。</description>",
             "<language>ja</language>",
             f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in items:
        text = re.sub(r"\s+", " ", clean(it["body"])).strip()
        desc = text[:200] + ("…" if len(text) > 200 else "") if text else it["title"]
        lines += ["<item>", f"<title>{esc(it['title'])}</title>", f"<link>{esc(it['url'])}</link>",
                  f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
                  f"<pubDate>{format_datetime(it['date'])}</pubDate>"]
        for tag in it["tags"]:
            lines.append(f"<category>{esc(tag)}</category>")
        if it["thumb"]:
            lines.append(f'<enclosure url="{esc(it["thumb"])}" type="{mime_of(it["thumb"])}" length="0" />')
            lines.append(f'<media:thumbnail url="{esc(it["thumb"])}" />')
        content_html = it["body"] or esc(desc)
        content_html = content_html.replace("]]>", "]]&gt;")
        lines.append(f"<content:encoded><![CDATA[{content_html}]]></content:encoded>")
        lines.append(f"<description>{esc(desc)}</description>")
        lines.append("</item>")
    lines.append("</channel></rss>")
    xml = "\n".join(lines) + "\n"
    ET.fromstring(xml)
    feed_out.write_text(xml, encoding="utf-8")
    state = {"source": LIST_URL, "item_count": len(items),
             "article_urls": [it["url"] for it in items],
             "latest": {"title": items[0]["title"], "date": items[0]["date"].date().isoformat(),
                        "url": items[0]["url"]},
             "full_text_items": sum(1 for it in items if it["body"]),
             "generated_at_jst": now.isoformat()}
    if os.environ.get("NO_STATE") != "1":
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(state, ensure_ascii=False, indent=2)[:1200])

if __name__ == "__main__":
    main()
