#!/usr/bin/env python3
"""Generate RSS for Pinpoint Gallery schedule page.
https://pinpointgallery.com/schedule/ (+ /page/N/)
The official WordPress feed exists but every item is dated Feb 2023 (posts
are edited in place), so this feed uses the date each exhibition was first
detected in the list as pubDate, preserved across runs via the published
feed itself. Stdlib only.
"""
import urllib.request, re, json, os, html as htmlmod
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime, parsedate_to_datetime
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
BASE = "https://pinpointgallery.com"
LIST_URL = BASE + "/schedule/"
PAGES = 3  # 12 entries per page -> enough for the 30-item cap
HERE = Path(__file__).resolve().parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", errors="ignore")

def clean(s):
    return htmlmod.unescape(re.sub("<[^>]+>", "", s or "")).strip()

def mime_of(url):
    u = url.lower()
    if ".png" in u: return "image/png"
    if ".gif" in u: return "image/gif"
    if ".webp" in u: return "image/webp"
    return "image/jpeg"

def parse_list(html_text):
    items = []
    for m in re.finditer(r'<li class="clearfix">\s*<a class="image" href="([^"]+)"[^>]*><img[^>]+src="([^"]+)"[^>]*></a>(.*?)<a class="title" href="[^"]+">(.*?)</a>', html_text, re.S):
        url, thumb, _mid, title_html = m.groups()
        lines = [clean(x) for x in re.split(r"<br\s*/?>", title_html)]
        lines = [x for x in lines if x]
        period = ""
        if lines and re.match(r"\d{4}年\d{1,2}月\d{1,2}日", lines[-1]):
            period = lines.pop()
        title = "　".join(lines)
        if not title:
            continue
        items.append({"title": title, "period": period, "url": url, "thumb": thumb})
    return items

def main():
    by_url = {}
    for p in range(1, PAGES + 1):
        url = LIST_URL if p == 1 else f"{LIST_URL}page/{p}/"
        for it in parse_list(fetch(url)):
            by_url.setdefault(it["url"], it)
    items = list(by_url.values())[:30]  # list order: upcoming first, then past
    feed_out = Path(os.environ.get("FEED_OUT", HERE / "feed.xml"))
    # Preserve first-detected dates from the published feed.
    old_dates = {}
    old_links = []
    if feed_out.exists():
        try:
            old_root = ET.parse(feed_out).getroot()
            for it in old_root.find("channel").findall("item"):
                link = it.findtext("link")
                old_links.append(link)
                try:
                    old_dates[link] = parsedate_to_datetime(it.findtext("pubDate")).astimezone(JST)
                except Exception:
                    pass
        except Exception:
            pass
    if "FEED_OUT" in os.environ and os.environ.get("FORCE_WRITE") != "1" and old_links == [it["url"] for it in items]:
        # Still rewrite if a title changed (e.g. 終了 prefix added) is not
        # detectable from links alone; accept link-only comparison.
        print("no change: published feed already up to date")
        return
    now = datetime.now(JST)
    for idx, it in enumerate(items):
        # New items get the detection time, staggered by list position so
        # same-batch items keep list order in readers.
        it["date"] = old_dates.get(it["url"], now - timedelta(minutes=idx))
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
             "<channel>", "<title>スケジュール | Pinpoint Gallery</title>",
             f"<link>{LIST_URL}</link>",
             "<description>Pinpoint Gallery（ピンポイントギャラリー）の展覧会スケジュール（非公式フィード）。日付は掲載を検出した日。</description>",
             "<language>ja</language>",
             f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in items:
        title = it["title"] + (f"（{it['period']}）" if it["period"] else "")
        desc = f"{it['title']}　会期: {it['period']}" if it["period"] else it["title"]
        lines += ["<item>", f"<title>{esc(title)}</title>", f"<link>{esc(it['url'])}</link>",
                  f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
                  f"<pubDate>{format_datetime(it['date'])}</pubDate>"]
        if it["thumb"]:
            lines.append(f'<enclosure url="{esc(it["thumb"])}" type="{mime_of(it["thumb"])}" length="0" />')
            lines.append(f'<media:thumbnail url="{esc(it["thumb"])}" />')
            lines.append(f"<content:encoded><![CDATA[<img src=\"{it['thumb']}\" alt=\"\" /><br />{esc(desc)}]]></content:encoded>")
        lines.append(f"<description>{esc(desc)}</description>")
        lines.append("</item>")
    lines.append("</channel></rss>")
    xml = "\n".join(lines) + "\n"
    ET.fromstring(xml)
    feed_out.write_text(xml, encoding="utf-8")
    state = {"source": LIST_URL, "item_count": len(items),
             "article_urls": [it["url"] for it in items],
             "latest": {"title": items[0]["title"], "period": items[0]["period"],
                        "url": items[0]["url"]},
             "generated_at_jst": now.isoformat()}
    if os.environ.get("NO_STATE") != "1":
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(state, ensure_ascii=False, indent=2)[:1000])

if __name__ == "__main__":
    main()
