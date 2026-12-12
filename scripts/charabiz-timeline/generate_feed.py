#!/usr/bin/env python3
"""Generate RSS for Charabiz.com 'Timeline' section (top page).
Parses timeline_article (full, with thumbnail) and timeline_article_short
entries from https://www.charabiz.com/ , then fetches each article page and
embeds the FULL article body (text + images) as content:encoded.

Exclusions (pit, 2026-11-08):
- Membership-gated articles: article URL redirects to membership_service.php
  when not logged in -> excluded entirely.
- Articles whose title contains キャラクターパワー調査 -> excluded entirely
  (treated as advertising).
Fetch/parse failures fall back to the top-page excerpt so items are not lost.
Stdlib only.
"""
import urllib.request, re, json, os, html as htmlmod
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
from urllib.parse import quote, urljoin
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
HOME = "https://www.charabiz.com/"
HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

def clean(s):
    return htmlmod.unescape(re.sub("<[^>]+>", "", s or "")).strip()

def grab(block, pat):
    m = re.search(pat, block, re.S)
    return clean(m.group(1)) if m else ""

def absurl(u):
    return quote(urljoin(HOME, u), safe=":/?#[]@!$&'()*+,;=%")

def mime_of(url):
    u = url.lower()
    if u.endswith(".png"): return "image/png"
    if u.endswith(".gif"): return "image/gif"
    if u.endswith(".webp"): return "image/webp"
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

def clean_body(block, base_url):
    """Strip headline/date/clear-divs/scripts from a detail_article block and
    absolutize relative src/href URLs."""
    m = re.search(r'<div class="article_detail_headline">', block)
    if m:
        head = extract_div(block, m.start())
        block = block.replace(head, "", 1)
    m = re.search(r'<div id="detail_date"', block)
    if m:
        d = extract_div(block, m.start())
        block = block.replace(d, "", 1)
    block = re.sub(r'<div class="div_clear"></div>', "", block)
    block = re.sub(r"<script\b.*?</script>", "", block, flags=re.S | re.I)
    block = re.sub(r"<style\b.*?</style>", "", block, flags=re.S | re.I)
    def absattr(m):
        attr, u = m.group(1), m.group(2)
        if u.startswith(("http://", "https://", "data:", "#", "mailto:")):
            return m.group(0)
        return f'{attr}="{absurl(urljoin(base_url, u))}"'
    block = re.sub(r'(src|href)="([^"]+)"', absattr, block)
    return block.strip()

def article_body(url):
    """Fetch an article page. Returns (status, body_html):
    status = 'gated' (redirected to membership page), 'ok', or 'error'."""
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=25) as r:
            final_url = r.geturl()
            page = r.read().decode("utf-8", errors="ignore")
    except Exception:
        return "error", ""
    if "membership_service.php" in final_url:
        return "gated", ""
    m = re.search(r'<div id="detail_article">', page)
    if not m:
        return "error", ""
    block = extract_div(page, m.start())
    body = clean_body(block, url)
    if not body:
        return "error", ""
    # Follow pagination (次へ) for multi-page articles, up to 5 extra pages.
    cur = page
    for _ in range(5):
        pm = re.search(r'<div class="paging">(.*?)</div>', cur, re.S)
        if not pm:
            break
        nm = re.search(r'<a href="([^"]+)"[^>]*>\s*次へ', pm.group(1))
        if not nm:
            break
        nxt = urljoin(url, nm.group(1))
        try:
            req = urllib.request.Request(nxt, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as r:
                if "membership_service.php" in r.geturl():
                    break
                cur = r.read().decode("utf-8", errors="ignore")
        except Exception:
            break
        mm = re.search(r'<div id="detail_article">', cur)
        if not mm:
            break
        extra = clean_body(extract_div(cur, mm.start()), nxt)
        if extra:
            body += "\n" + extra
    return "ok", body

def main():
    req = urllib.request.Request(HOME, headers={"User-Agent": "Mozilla/5.0 (Muse feed checker)"})
    html_text = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")
    start = html_text.find('id="timeline_body"')
    seg = html_text[start:] if start >= 0 else ""
    events = [(m.start(), m.group(1)) for m in re.finditer(r'<div class="(timeline_article|timeline_article_short)">', seg)]
    items = []
    excluded_power, excluded_gated, fallbacks = [], [], []
    for idx, (pos, kind) in enumerate(events):
        b = seg[pos: events[idx + 1][0] if idx + 1 < len(events) else len(seg)]
        if kind == "timeline_article":
            m = re.search(r'article_word_title">\s*<a href="([^"]+)">(.*?)</a>', b, re.S)
            if not m: continue
            link, title = m.group(1), clean(m.group(2))
            date_s = grab(b, r'article_l_date">&nbsp;([\d/]+)<')
            cat = grab(b, r'article_l_category">&nbsp;([^<]+)<')
            sub = grab(b, r'article_word_subtitle">(.*?)</div>')
            img = grab(b, r'<img class="article_r_img"[^>]*src="([^"]+)"')
            text = grab(b, r'<div class="article_text">(.*?)<strong>')
        else:
            m = re.search(r'article_short_r_title">\s*<a href="([^"]+)">(.*?)</a>', b, re.S)
            if not m: continue
            link, title = m.group(1), clean(m.group(2))
            date_s = grab(b, r'article_short_r_date">([\d/]+)<')
            cat = grab(b, r'article_short_l_category">&nbsp;([^<]+)<')
            sub = ""; img = ""; text = ""
        if not date_s or not title: continue
        if "キャラクターパワー調査" in title:
            excluded_power.append(title)
            continue
        dt = datetime.strptime(date_s, "%Y/%m/%d").replace(hour=10, minute=0, tzinfo=JST)
        url = absurl(link)
        status, body = article_body(url)
        if status == "gated":
            excluded_gated.append(title)
            continue
        if status != "ok":
            fallbacks.append(title)
            body = ""
        items.append({"title": title, "date": dt, "url": url, "category": cat,
                      "sub": sub, "text": text, "thumb": absurl(img) if img else "",
                      "body": body})
    items.sort(key=lambda x: x["date"], reverse=True)
    items = items[:30]  # cap: latest 30 items only (pit, 2026-11-03)
    # Repo/Actions mode (FEED_OUT set): if the published feed already has the
    # same items in the same order, skip rewriting so no empty commit is made.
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
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    now = datetime.now(JST)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
             "<channel>", "<title>Ｔｉｍｅｌｉｎｅ | Charabiz.com</title>",
             f"<link>{HOME}</link>",
             "<description>キャラクタービジネス総合サイト Charabiz.com の「Ｔｉｍｅｌｉｎｅ」記事（非公式フィード）。</description>",
             "<language>ja</language>",
             f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in items:
        desc_parts = [p for p in [it["sub"], it["text"]] if p]
        desc = " ".join(desc_parts) or it["title"]
        lines += ["<item>", f"<title>{esc(it['title'])}</title>", f"<link>{esc(it['url'])}</link>",
                  f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
                  f"<pubDate>{format_datetime(it['date'])}</pubDate>"]
        if it["category"]:
            lines.append(f"<category>{esc(it['category'])}</category>")
        if it["thumb"]:
            lines.append(f'<enclosure url="{esc(it["thumb"])}" type="{mime_of(it["thumb"])}" length="0" />')
            lines.append(f'<media:thumbnail url="{esc(it["thumb"])}" />')
        if it["body"]:
            content_html = it["body"]
        elif it["thumb"]:
            content_html = f'<img src="{it["thumb"]}" alt="" /><br />{esc(desc)}'
        else:
            content_html = esc(desc)
        content_html = content_html.replace("]]>", "]]&gt;")
        lines.append(f"<content:encoded><![CDATA[{content_html}]]></content:encoded>")
        lines.append(f"<description>{esc(desc)}</description>")
        lines.append("</item>")
    lines.append("</channel></rss>")
    xml = "\n".join(lines) + "\n"
    ET.fromstring(xml)
    feed_out.write_text(xml, encoding="utf-8")
    state = {"source": HOME, "item_count": len(items),
             "article_urls": [it["url"] for it in items],
             "latest": {"title": items[0]["title"], "date": items[0]["date"].date().isoformat(),
                        "url": items[0]["url"]},
             "full_text_items": sum(1 for it in items if it["body"]),
             "excluded_membership": excluded_gated,
             "excluded_power_survey": excluded_power,
             "excerpt_fallback": fallbacks,
             "generated_at_jst": now.isoformat()}
    if os.environ.get("NO_STATE") != "1":
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(state, ensure_ascii=False, indent=2)[:1200])

if __name__ == "__main__":
    main()
