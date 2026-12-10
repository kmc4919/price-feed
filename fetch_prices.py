#!/usr/bin/env python3
"""tickers.json の銘柄の価格を取得して prices.json に書く。

- 株: Yahoo Finance のチャートAPI(銘柄コードに .T を付けた形)。市場時間中は遅延つきの現在値、閉場後は終値。
- 投信: マネックス証券の投信ページから基準価額と基準日を読む。
個人用の低頻度の取得を想定しています。各サービスの利用規約を確認のうえで使ってください。
失敗した銘柄は ok=false と error を残します(古い値を新しい日付で書くことはしません)。
"""
import datetime as dt
import json
import re
import sys
import time
import urllib.request

JST = dt.timezone(dt.timedelta(hours=9))
UA = "Mozilla/5.0 (compatible; personal-price-feed/1.0)"


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch_stock(code):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.T?range=5d&interval=1d"
    data = json.loads(http_get(url))
    res = data["chart"]["result"][0]
    meta = res["meta"]
    price = meta.get("regularMarketPrice")
    ts = meta.get("regularMarketTime")
    if price is None or ts is None:
        raise ValueError("価格または時刻が空です")
    when = dt.datetime.fromtimestamp(ts, JST)
    # 15:30(東証の大引け)以降の時刻なら終値とみなす
    closed = (when.hour, when.minute) >= (15, 30)
    return {
        "price": float(price),
        "asOf": when.isoformat(timespec="minutes"),
        "final": bool(closed),
        "previousClose": meta.get("chartPreviousClose"),
        "source": "yahoo-chart",
    }


def to_int(s):
    return float(s.replace(",", ""))


def fetch_fund(fund_code):
    url = f"https://fund.monex.co.jp/detail/{fund_code}"
    html = http_get(url)
    # 山かっこ(\x3c, \x3e)は正規表現の中で文字コード指定にしてある
    text = re.sub(r"\x3cscript.*?\x3c/script\x3e|\x3cstyle.*?\x3c/style\x3e", " ", html, flags=re.S)
    text = re.sub(r"\x3c[^\x3e]+\x3e", " ", text)
    text = re.sub(r"\s+", " ", text)
    m = re.search(r"基準価額[^0-9]{0,40}([0-9][0-9,]*)\s*円", text)
    if not m:
        raise ValueError("基準価額が見つかりません")
    price = to_int(m.group(1))
    d = re.search(r"基準日[^0-9]{0,20}(\d{4})[年/](\d{1,2})[月/](\d{1,2})", text)
    if not d:
        raise ValueError("基準日が見つかりません")
    asof = dt.date(int(d.group(1)), int(d.group(2)), int(d.group(3)))
    return {"price": price, "asOf": asof.isoformat(), "final": True, "source": "monex-fund"}


def main():
    with open("tickers.json", encoding="utf-8") as f:
        tickers = json.load(f)
    items = []
    for t in tickers:
        item = {"code": t["code"], "kind": t["kind"], "name": t.get("name", "")}
        try:
            if t["kind"] == "stock":
                item.update(fetch_stock(t["code"]))
            else:
                item.update(fetch_fund(t["fundCode"]))
            item["ok"] = True
        except Exception as e:  # noqa: BLE001
            item["ok"] = False
            item["error"] = f"{type(e).__name__}: {e}"[:200]
        items.append(item)
        time.sleep(1.0)
    out = {
        "generatedAt": dt.datetime.now(JST).isoformat(timespec="minutes"),
        "okCount": sum(1 for i in items if i["ok"]),
        "total": len(items),
        "items": items,
    }
    with open("prices.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"ok {out['okCount']}/{out['total']}")
    for i in items:
        if not i["ok"]:
            print("NG", i["code"], i["error"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
