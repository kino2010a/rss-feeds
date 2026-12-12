#!/usr/bin/env python3
"""Generate RSS for 'Mitenaito Shouchishinaiyo' (ComicWalker / Kadokomi).
Data: GET https://comic-walker.com/api/contents/details/work?workCode=KC_008656_S
Episodes are taken from firstEpisodes + latestEpisodes. Stdlib only.
"""
import urllib.request, json, os
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
WORK_CODE = "KC_008656_S"
API_URL = f"https://comic-walker.com/api/contents/details/work?workCode={WORK_CODE}"
WORK_URL = f"https://comic-walker.com/detail/{WORK_CODE}"
HERE = Path(__file__).resolve().parent

def main():
    req = urllib.request.Request(API_URL, headers={"User-Agent": "Mozilla/5.0 (Muse feed checker)",
                                                    "Accept": "application/json", "Referer": WORK_URL})
    j = json.loads(urllib.request.urlopen(req, timeout=20).read())
    work = j.get("work", {})
    series_title = work.get("title", "見てないと しょうちしないよ")
    authors = "、".join(a.get("name", "") for a in work.get("authors", []) if a.get("name"))
    by_code = {}
    for key in ("firstEpisodes", "latestEpisodes"):
        for e in (j.get(key, {}) or {}).get("result") or []:
            by_code[e["code"]] = e
    items = []
    for code, e in by_code.items():
        dt = datetime.fromisoformat(e["updateDate"].replace("Z", "+00:00")).astimezone(JST)
        no = (e.get("internal") or {}).get("episodeNo", 0)
        title = e.get("title", "")
        sub = e.get("subTitle") or ""
        if sub: title = f"{title}　{sub}"
        thumb = e.get("thumbnail") or ""
        items.append({"no": no, "code": code, "title": title, "date": dt,
                      "url": f"{WORK_URL}/episodes/{code}", "thumb": thumb})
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
             "<channel>", f"<title>{esc(series_title)} | カドコミ（コミックウォーカー）</title>",
             f"<link>{WORK_URL}</link>",
             f"<description>{esc(series_title)}（{esc(authors)}）のエピソード一覧（非公式フィード）。</description>",
             "<language>ja</language>",
             f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in items:
        lines += ["<item>", f"<title>{esc(it['title'])}</title>", f"<link>{esc(it['url'])}</link>",
                  f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
                  f"<pubDate>{format_datetime(it['date'])}</pubDate>"]
        if it["thumb"]:
            lines.append(f'<enclosure url="{esc(it["thumb"])}" type="image/jpeg" length="0" />')
            lines.append(f'<media:thumbnail url="{esc(it["thumb"])}" />')
            lines.append(f"<content:encoded><![CDATA[<img src=\"{it['thumb']}\" alt=\"\" /><br />{esc(it['title'])}（{esc(series_title)} / {esc(authors)}）]]></content:encoded>")
        lines.append(f"<description>{esc(it['title'])}（{esc(series_title)} / {esc(authors)}）</description>")
        lines.append("</item>")
    lines.append("</channel></rss>")
    xml = "\n".join(lines) + "\n"
    ET.fromstring(xml)
    feed_out.write_text(xml, encoding="utf-8")
    state = {"source": API_URL, "item_count": len(items),
             "episode_codes": [it["code"] for it in items],
             "latest": {"title": items[0]["title"], "date": items[0]["date"].date().isoformat(),
                        "url": items[0]["url"]},
             "generated_at_jst": now.isoformat()}
    if os.environ.get("NO_STATE") != "1":
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(state, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
