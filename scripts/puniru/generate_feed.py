#!/usr/bin/env python3
"""Generate RSS for 'Puniru wa Kawaii Slime' FREE chapters only (Corocoro Online).
Data source: GET https://api.www.corocoro.jp/title/detail?title_id=38
returns a protobuf-encoded Proto.TitleDetailView. A chapter is FREE when its
pointConsumption (field 5) carries no positive cost values. Stdlib only.
"""
import urllib.request, json, os
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
import xml.etree.ElementTree as ET
from pathlib import Path

JST = timezone(timedelta(hours=9))
API_URL = "https://api.www.corocoro.jp/title/detail?title_id=38"
TITLE_URL = "https://www.corocoro.jp/title/38"
HERE = Path(__file__).resolve().parent

def varint(b, i):
    shift = 0; val = 0
    while True:
        x = b[i]; i += 1; val |= (x & 0x7f) << shift
        if not (x & 0x80): break
        shift += 7
    return val, i

def parse(b):
    fields = []; i = 0
    while i < len(b):
        key, i = varint(b, i)
        num, wt = key >> 3, key & 7
        if wt == 0:
            v, i = varint(b, i); fields.append((num, wt, v))
        elif wt == 2:
            ln, i = varint(b, i); v = b[i:i+ln]; i += ln; fields.append((num, wt, v))
        elif wt == 5:
            fields.append((num, wt, b[i:i+4])); i += 4
        elif wt == 1:
            fields.append((num, wt, b[i:i+8])); i += 8
        else:
            raise ValueError(f"wire type {wt}")
    return fields

def get(fields, num):
    return [v for n, w, v in fields if n == num]

def txt(v):
    return v.decode("utf-8", errors="replace") if isinstance(v, bytes) else ""

def main():
    req = urllib.request.Request(API_URL, headers={"User-Agent": "Mozilla/5.0 (Muse feed checker)",
                                                    "Referer": TITLE_URL, "Accept": "application/protobuf"})
    data = urllib.request.urlopen(req, timeout=20).read()
    root = parse(data)
    now = datetime.now(JST)
    items = []
    for raw in get(root, 8):  # TitleDetailView.chapters
        cf = parse(raw)
        ids = get(cf, 1)
        if not ids: continue
        cid = ids[0]
        # paid check: pointConsumption (field 5) with any positive varint cost => paid
        paid = False
        for pc_raw in get(cf, 5):
            for n, w, v in parse(pc_raw):
                if w == 0 and v > 0: paid = True
        if paid: continue
        st = get(cf, 9)
        if not st: continue
        start = datetime.fromtimestamp(st[0], JST)
        if start > now: continue  # not yet released
        name = txt(get(cf, 2)[0]) if get(cf, 2) else ""
        sub = txt(get(cf, 3)[0]) if get(cf, 3) else ""
        title = name + (f" {sub}" if sub else "")
        items.append({"id": cid, "title": title, "date": start,
                      "url": f"https://www.corocoro.jp/chapter/{cid}/viewer"})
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
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<rss version="2.0"><channel>',
             "<title>ぷにるはかわいいスライム【無料話のみ】 | 週刊コロコロコミック</title>",
             f"<link>{TITLE_URL}</link>",
             "<description>まえだくん『ぷにるはかわいいスライム』の無料で読める話だけの非公式フィード（有料話は含みません）。週刊コロコロコミックの作品データから生成。</description>",
             "<language>ja</language>",
             f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in items:
        lines += ["<item>", f"<title>{esc(it['title'])}</title>", f"<link>{esc(it['url'])}</link>",
                  f'<guid isPermaLink="true">{esc(it["url"])}</guid>',
                  f"<pubDate>{format_datetime(it['date'])}</pubDate>",
                  f"<description>{esc(it['title'])}（ぷにるはかわいいスライム / まえだくん）</description>", "</item>"]
    lines.append("</channel></rss>")
    xml = "\n".join(lines) + "\n"
    ET.fromstring(xml)
    feed_out.write_text(xml, encoding="utf-8")
    state = {"source": API_URL, "item_count": len(items),
             "free_chapter_ids": [it["id"] for it in items],
             "latest": {"title": items[0]["title"], "date": items[0]["date"].date().isoformat(),
                        "url": items[0]["url"]},
             "generated_at_jst": now.isoformat()}
    if os.environ.get("NO_STATE") != "1":
        (HERE / "state.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(state, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
