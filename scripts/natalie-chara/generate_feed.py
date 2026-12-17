#!/usr/bin/env python3
"""Generate RSS for Natalie chara news from official X posts (@chara_nata)
via FxTwitter API. For GitHub Actions: fetches with retries, merges new
posts into the published feed (FEED_OUT), keeps earliest post per article,
latest 30 items. Stdlib only.
"""
import urllib.request, json, os, re, sys, time
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime, parsedate_to_datetime
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
API = "https://api.fxtwitter.com/2/profile/chara_nata/statuses"
SITE = "https://natalie.mu/chara/news"
ARTICLE_RE = re.compile(r"^https://natalie\.mu/chara/news/\d+$")

def fetch_posts():
last_err = None
for attempt in range(6):
try:
req = urllib.request.Request(API, headers={
"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
"Accept": "application/json"})
r = json.loads(urllib.request.urlopen(req, timeout=30).read())
if r.get("code") == 200 and r.get("results"):
return r["results"]
last_err = f"code={r.get('code')} results={len(r.get('results') or [])}"
except Exception as e:
last_err = str(e)
print(f"attempt {attempt + 1} failed: {last_err}", file=sys.stderr)
time.sleep(10 * (attempt + 1))
raise RuntimeError(f"FxTwitter API fetch failed: {last_err}")

def title_from_text(text):
lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
if not lines:
return ""
title = lines[0]
if (len(title) < 15 or re.fullmatch(r"]*】", title)) and len(lines) > 1:
title = title + lines[1]
return title

def main():
feed_out = Path(os.environ.get("FEED_OUT", "natalie-chara-news.xml"))
existing = {}
if feed_out.exists():
try:
root = ET.parse(feed_out).getroot()
for it in root.find("channel").findall("item"):
link = it.findtext("link")
thumb = None
enc = it.find("enclosure")
if enc is not None:
thumb = enc.get("url")
existing[link] = {
"title": it.findtext("title"), "url": link, "thumb": thumb,
"date": parsedate_to_datetime(it.findtext("pubDate")).astimezone(JST)}
except Exception:
pass
posts = fetch_posts()
added = 0
for p in posts:
url = None
for f in (p.get("raw_text") or {}).get("facets") or []:
if f.get("type") == "url" and ARTICLE_RE.match(f.get("replacement") or ""):
url = f["replacement"]
break
if not url or url in existing:
continue
photos = (p.get("media") or {}).get("photos") or []
existing[url] = {
"title": title_from_text(p.get("text") or ""), "url": url,
"thumb": photos[0]["url"] if photos else None,
"date": datetime.fromtimestamp(p["created_timestamp"], JST)}
added += 1
items = sorted(existing.values(), key=lambda x: x["date"], reverse=True)[:30]
old_links = []
if feed_out.exists():
try:
old_links = [it.findtext("link") for it in
ET.parse(feed_out).getroot().find("channel").findall("item")]
except Exception:
pass
if "FEED_OUT" in os.environ and os.environ.get("FORCE_WRITE")!= "1" \
and old_links == [it["url"] for it in items]:
print(f"no change (posts={len(posts)}, added={added})")
return
def esc(s):
return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
now = datetime.now(JST)
lines = ['<?xml version="1.0" encoding="UTF-8"?>',
'<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
"<channel>", "<title>最新ニュース | キャラなた</title>",
f"<link>{SITE}</link>",
"<description>キャラなた（ナタリー）の最新ニュース（公式Xポスト経由・非公式フィード）</description>",
"<language>ja</language>",
f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
for it in items:
lines += ["<item>", f"<title>{esc(it['title'])}</title>", f"<link>{esc(it['url'])}</link>",
f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
f"<pubDate>{format_datetime(it['date'])}</pubDate>"]
if it.get("thumb"):
lines += [f'<enclosure url="{esc(it["thumb"])}" type="image/jpeg" length="0" />',
f'<media:thumbnail url="{esc(it["thumb"])}" />',
f"<content:encoded><![CDATA[<img src=\"{it['thumb']}\" alt=\"\" /><br />{esc(it['title'])}]]></content:encoded>"]
lines += [f"<description>{esc(it['title'])}</description>", "</item>"]
lines.append("</channel></rss>")
xml = "\n".join(lines) + "\n"
ET.fromstring(xml)
feed_out.write_text(xml, encoding="utf-8")
print(f"wrote {len(items)} items (posts={len(posts)}, added={added})")

if __name__ == "__main__":
main()
