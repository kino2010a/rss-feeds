#!/usr/bin/env python3
"""Generate RSS for NANZUKA exhibitions (Japanese).
Data: the site's GraphQL API (https://api-478186897870.asia-northeast1.run.app/graphql),
query exhibitions(where: {status: "public"}), sorted by start date desc,
latest 30. pubDate is the date each exhibition was first detected,
preserved across runs via the published feed itself. Stdlib only.
"""
import urllib.request, json, os
from datetime import datetime, timezone, timedelta, date
from email.utils import format_datetime, parsedate_to_datetime
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
API = "https://api-478186897870.asia-northeast1.run.app/graphql"
SITE = "https://nanzuka.com"
BUCKET = "https://storage.googleapis.com/nanzuka-bucket/images"
HERE = Path(__file__).resolve().parent
QUERY = """
query Exhibitions($where: ExhibitionsWhereInput) {
  exhibitions(where: $where) {
    id resourceName from to status showOnHome
    artistJa artistEn titleJa titleEn venueJa venueEn hideSession
  }
}
"""
WEEKDAYS = "月火水木金土日"

def fetch_exhibitions():
    body = json.dumps({"query": QUERY, "variables": {"where": {"status": "public"}}}).encode()
    req = urllib.request.Request(API, data=body, headers={
        "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (Muse feed checker)"})
    r = json.loads(urllib.request.urlopen(req, timeout=30).read())
    if r.get("errors"):
        raise RuntimeError(f"GraphQL errors: {r['errors']}")
    return r["data"]["exhibitions"]

def session_text(frm, to):
    if not frm:
        return ""
    f = date.fromisoformat(frm[:10])
    s = f"{f.year}年{f.month}月{f.day}日({WEEKDAYS[f.weekday()]})"
    if not to:
        return s + " – 未定"
    t = date.fromisoformat(to[:10])
    if f.year == t.year:
        return f"{s} – {t.month}月{t.day}日({WEEKDAYS[t.weekday()]})"
    return f"{s} – {t.year}年{t.month}月{t.day}日({WEEKDAYS[t.weekday()]})"

def main():
    ex = fetch_exhibitions()
    ex.sort(key=lambda e: e.get("from") or "", reverse=True)
    items = []
    for e in ex[:30]:
        artist = e.get("artistJa") or e.get("artistEn") or ""
        title = e.get("titleJa") or e.get("titleEn") or ""
        venue = e.get("venueJa") or e.get("venueEn") or ""
        session = "" if e.get("hideSession") else session_text(e.get("from"), e.get("to"))
        items.append({
            "title": "　".join(x for x in [artist, title] if x),
            "session": session, "venue": venue,
            "url": f"{SITE}/ja/exhibitions/{e['resourceName']}",
            "thumb": f"{BUCKET}/{e['id']}/original",
        })
    feed_out = Path(os.environ.get("FEED_OUT", HERE / "feed.xml"))
    old_dates, old_links = {}, []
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
        print("no change: published feed already up to date")
        return
    now = datetime.now(JST)
    for idx, it in enumerate(items):
        it["date"] = old_dates.get(it["url"], now - timedelta(minutes=idx))
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/">',
             "<channel>", "<title>展覧会 | NANZUKA</title>",
             f"<link>{SITE}/ja</link>",
             "<description>NANZUKAの展覧会情報（非公式フィード）。日付は掲載を検出した日。</description>",
             "<language>ja</language>",
             f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in items:
        title = it["title"] + (f"（{it['session']}）" if it["session"] else "")
        desc_parts = [it["title"]]
        if it["session"]:
            desc_parts.append(f"会期: {it['session']}")
        if it["venue"]:
            desc_parts.append(f"会場: {it['venue']}")
        desc = "　".join(desc_parts)
        lines += ["<item>", f"<title>{esc(title)}</title>", f"<link>{esc(it['url'])}</link>",
                  f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
                  f"<pubDate>{format_datetime(it['date'])}</pubDate>",
                  f'<enclosure url="{esc(it["thumb"])}" type="image/jpeg" length="0" />',
                  f'<media:thumbnail url="{esc(it["thumb"])}" />',
                  f"<content:encoded><![CDATA[<img src=\"{it['thumb']}\" alt=\"\" /><br />{esc(desc)}]]></content:encoded>",
                  f"<description>{esc(desc)}</description>", "</item>"]
    lines.append("</channel></rss>")
    xml = "\n".join(lines) + "\n"
    ET.fromstring(xml)
    feed_out.write_text(xml, encoding="utf-8")
    state = {"source": API, "item_count": len(items),
             "article_urls": [it["url"] for it in items],
             "latest": {"title": items[0]["title"], "session": items[0]["session"],
                        "url": items[0]["url"]},
             "generated_at_jst": now.isoformat()}
    if os.environ.get("NO_STATE") != "1":
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(state, ensure_ascii=False, indent=2)[:1000])

if __name__ == "__main__":
    main()
