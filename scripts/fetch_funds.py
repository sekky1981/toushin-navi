import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
import requests
from bs4 import BeautifulSoup

# 日本時間 (JST)
JST = timezone(timedelta(hours=9))
TODAY_STR = datetime.now(JST).strftime("%Y-%m-%d")
OUTPUT_FILE = "funds.json"

# 取得対象ファンドの設定（Yahoo!ファイナンスの投信コード等を指定）
# ※コードは各ファンドの実際の銘柄コードに合わせて調整してください
FUNDS_CONFIG = [
    {
        "id": "emaxis-all-country",
        "code": "0331418A",
        "name": "eMAXIS Slim 全世界株式（オール・カントリー）",
        "shortName": "オルカン",
        "company": "三菱UFJアセットマネジメント",
        "category": "全世界株式",
        "fee": 0.05775,
        "default_nav": 27480,
        "default_net_assets": 48520,
    },
    {
        "id": "emaxis-sp500",
        "code": "03311187",
        "name": "eMAXIS Slim 米国株式（S&P500）",
        "shortName": "S&P500",
        "company": "三菱UFJアセットマネジメント",
        "category": "米国株式",
        "fee": 0.09372,
        "default_nav": 33920,
        "default_net_assets": 61240,
    },
    {
        "id": "rakuten-plus-all-country",
        "code": "9I31223A",
        "name": "楽天・プラス・オールカントリー株式インデックス・ファンド",
        "shortName": "楽天オルカン",
        "company": "楽天投信投資顧問",
        "category": "全世界株式",
        "fee": 0.0561,
        "default_nav": 13845,
        "default_net_assets": 3420,
    },
    {
        "id": "nissay-foreign-equity",
        "code": "2931113C",
        "name": "ニッセイ外国株式インデックスファンド",
        "shortName": "ニッセイ外株",
        "company": "ニッセイアセットマネジメント",
        "category": "先進国株式",
        "fee": 0.09889,
        "default_nav": 41260,
        "default_net_assets": 8930,
    },
    {
        "id": "hifumi-plus",
        "code": "9C311125",
        "name": "ひふみプラス",
        "shortName": "ひふみプラス",
        "company": "レオス・キャピタルワークス",
        "category": "国内株式",
        "fee": 1.078,
        "default_nav": 54180,
        "default_net_assets": 5640,
    },
    {
        "id": "emaxis-topix",
        "code": "03311172",
        "name": "eMAXIS Slim 国内株式（TOPIX）",
        "shortName": "TOPIX",
        "company": "三菱UFJアセットマネジメント",
        "category": "国内株式",
        "fee": 0.143,
        "default_nav": 22650,
        "default_net_assets": 4120,
    },
    {
        "id": "emaxis-balance-8",
        "code": "03317172",
        "name": "eMAXIS Slim バランス（8資産均等型）",
        "shortName": "8資産均等",
        "company": "三菱UFJアセットマネジメント",
        "category": "バランス",
        "fee": 0.143,
        "default_nav": 17120,
        "default_net_assets": 3890,
    },
    {
        "id": "rakuten-vti",
        "code": "9I311179",
        "name": "楽天・全米株式インデックス・ファンド（楽天・VTI）",
        "shortName": "楽天VTI",
        "company": "楽天投信投資顧問",
        "category": "米国株式",
        "fee": 0.162,
        "default_nav": 31540,
        "default_net_assets": 19850,
    },
]


def load_existing_funds():
    """既存の funds.json があれば読み込んで辞書で返す"""
    if not os.path.exists(OUTPUT_FILE) or os.path.getsize(OUTPUT_FILE) == 0:
        return {}
    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            raw = f.read().strip()
            if not raw:
                return {}
            data = json.loads(raw)
            if not isinstance(data, list):
                return {}
            return {item["id"]: item for item in data if isinstance(item, dict) and "id" in item}
    except Exception as e:
        print(f"Warning: Failed to load existing {OUTPUT_FILE}: {e}")
        return {}


def fetch_yahoo_fund_nav(code):
    """
    Yahoo!ファイナンスの投資信託ページから基準価額と前日比を取得する。
    複数のパターン（JSON埋め込み・metaタグ・本文正規表現）で抽出を試みる。
    """
    url = f"https://finance.yahoo.co.jp/quote/{code}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    }
    html = None
    for attempt in range(3):
        try:
            res = requests.get(url, headers=headers, timeout=15)
            if res.status_code >= 500:
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
            res.raise_for_status()
            html = res.text
            break
        except Exception as e:
            if attempt == 2:
                print(f"Error fetching {code}: {e}")
                return None, None
            time.sleep(1.5 * (attempt + 1))

    if not html:
        return None, None

    try:
        soup = BeautifulSoup(html, "html.parser")

        # パターン0: Yahoo!ファイナンスのJSON/スクリプト内から基準価額・前日比を抽出
        # 例: "基準価額": "27,480" / "price": "27480" / "standardPrice": ...
        key_patterns = [
            r'"(?:standardPrice|basePrice|currentPrice|nav|price)"\s*:\s*"?([\d,]+(?:\.\d+)?)"?',
            r'"price"\s*:\s*"([\d,]+(?:\.\d+)?)"',
        ]
        for pat in key_patterns:
            m = re.search(pat, html)
            if m:
                nav = int(float(m.group(1).replace(",", "")))
                if 1000 <= nav <= 200000:
                    diff_m = re.search(
                        r'"(?:changePrice|priceChange|diff|prevDiff)"\s*:\s*"?([+\-−]?[\d,]+(?:\.\d+)?)"?',
                        html,
                    )
                    change = 0
                    if diff_m:
                        raw_diff = diff_m.group(1).replace(",", "").replace("−", "-")
                        change = int(float(raw_diff))
                    return nav, change

        # パターン1: 画面表示要素（span/div/td等）から「基準価額」付近の数値を探す
        for el in soup.find_all(["span", "div", "p", "td"]):
            txt = el.get_text(" ", strip=True)
            if not txt or len(txt) > 80:
                continue
            if "基準価額" in txt:
                m = re.search(r"([\d,]{4,7})\s*円?", txt)
                if m:
                    nav = int(m.group(1).replace(",", ""))
                    if 1000 <= nav <= 200000:
                        return nav, 0

        # パターン2: meta description タグから抽出
        meta = soup.find("meta", attrs={"name": "description"})
        meta_text = meta.get("content", "") if meta else ""

        # 本文テキストも結合して検索（月次等の括弧書きは除外）
        body_text = soup.get_text(" ", strip=True)
        for target_text in [meta_text, body_text]:
            if not target_text:
                continue
            cleaned = re.sub(r"[（(][^）)]*[）)]", " ", target_text)
            nav_match = re.search(r"基準価額[\s:：円]*([\d,]{4,7})", cleaned)
            if nav_match:
                nav = int(nav_match.group(1).replace(",", ""))
                if 1000 <= nav <= 200000:
                    change = 0
                    change_match = re.search(
                        r"前日比[\s:：]*([+\-−]?[\d,]+)\s*円?", cleaned
                    )
                    if change_match:
                        raw_change = (
                            change_match.group(1).replace(",", "").replace("−", "-")
                        )
                        change = int(raw_change)
                    return nav, change

        print(f"Warning: Could not parse NAV for {code} (URL: {url})")
        # デバッグ用に先頭200文字だけログ出力
        snippet = body_text[:200].replace("\n", " ")
        print(f"  [DEBUG] Page snippet: {snippet}")
    except Exception as e:
        print(f"Error fetching {code}: {e}")
    return None, None


def fetch_toushin_fund_nav(code, headers):
    """
    投信協会の公開エンドポイントから基準価額と前日比の取得を試みる。
    Yahoo!ファイナンスでSPA描画により取得できない場合の補助ルート。
    """
    endpoints = [
        f"https://toushin-lib.fwg.ne.jp/Fchart/toushin/fundDetail/{code}.json",
        f"https://toushin-lib.fwg.ne.jp/Fchart/toushin/data/{code}.json",
        f"https://toushin-lib.fwg.ne.jp/Fchart/toushin/csv/{code}.csv",
    ]
    for url in endpoints:
        try:
            res = requests.get(url, headers=headers, timeout=10)
            if res.status_code != 200:
                print(f"  [DEBUG] toushin {code}: HTTP {res.status_code} ({url})")
                continue

            # CSV形式が返ってきた場合の簡易パース
            if url.endswith(".csv"):
                lines = [ln.strip() for ln in res.text.splitlines() if ln.strip()]
                if len(lines) >= 2:
                    cols = [c.strip('" ') for c in lines[-1].split(",")]
                    nums = []
                    for c in cols:
                        m = re.search(r"^([+\-−]?[\d,]+(?:\.\d+)?)$", c)
                        if m:
                            val = int(float(m.group(1).replace(",", "").replace("−", "-")))
                            if 1000 <= val <= 200000:
                                nums.append(val)
                    if nums:
                        nav = nums[0]
                        change = nums[1] - nums[0] if len(nums) >= 2 else 0
                        return nav, change
                print(f"  [DEBUG] toushin {code}: CSV parse empty ({url})")
                continue

            data = res.json()
            # レスポンス構造の揺れに対応して数値候補を探索
            candidates = []

            def walk(obj):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        key_l = str(k).lower()
                        if any(t in key_l for t in ("kijun", "nav", "price", "zenjitsu", "diff", "change")):
                            candidates.append((key_l, v))
                        walk(v)
                elif isinstance(obj, list):
                    for v in obj:
                        walk(v)

            walk(data)
            nav = None
            change = 0
            for k, v in candidates:
                if nav is None and ("kijun" in k or "nav" in k or "price" in k):
                    m = re.search(r"([\d,]+(?:\.\d+)?)", str(v))
                    if m:
                        val = int(float(m.group(1).replace(",", "")))
                        if 1000 <= val <= 200000:
                            nav = val
                if change == 0 and ("zenjitsu" in k or "diff" in k or "change" in k):
                    m = re.search(r"([+\-−]?[\d,]+(?:\.\d+)?)", str(v))
                    if m:
                        raw = m.group(1).replace(",", "").replace("−", "-")
                        change = int(float(raw))
            if nav is not None:
                return nav, change
            print(f"  [DEBUG] toushin {code}: JSON keys not matched ({url})")
        except Exception as e:
            print(f"  [DEBUG] toushin {code} error: {e}")
            continue
    return None, None


def fetch_fund_nav_with_fallback(code):
    """投信協会ルートを優先し、失敗時はYahoo!ファイナンスを試す"""
    print(f"  [DEBUG] Checking sources for {code}...")
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
        "Referer": "https://toushin-lib.fwg.ne.jp/",
    }
    nav, change = fetch_toushin_fund_nav(code, headers)
    if nav is not None:
        return nav, change, "toushin"

    nav, change = fetch_yahoo_fund_nav(code)
    if nav is not None:
        return nav, change, "yahoo"

    return None, None, "none"


def main():
    existing = load_existing_funds()
    updated_funds = []

    for cfg in FUNDS_CONFIG:
        fid = cfg["id"]
        prev = existing.get(fid, {})

        nav, change, source = fetch_fund_nav_with_fallback(cfg["code"])
        if nav is None:
            # 取得に失敗した場合は前回値（初回はデフォルト値）を使用
            nav = prev.get("nav", cfg["default_nav"])
            change = prev.get("change", 0)
            print(f"[FALLBACK] {cfg['shortName']}: {nav} (change: {change})")
        else:
            print(f"[OK:{source}] {cfg['shortName']}: {nav} (change: {change})")

        # 履歴データを引き継いで本日の基準価額を追記・更新
        history = list(prev.get("history", []))
        if history and history[-1].get("date") == TODAY_STR:
            history[-1]["value"] = nav
        else:
            history.append({"date": TODAY_STR, "value": nav})

        # 履歴が増えすぎないよう直近約3年分(1100件)に制限
        history = history[-1100:]

        updated_funds.append(
            {
                "id": fid,
                "name": cfg["name"],
                "shortName": cfg["shortName"],
                "company": cfg["company"],
                "category": cfg["category"],
                "nav": nav,
                "change": change,
                "netAssets": prev.get("netAssets", cfg["default_net_assets"]),
                "fee": cfg["fee"],
                "history": history,
            }
        )

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(updated_funds, f, ensure_ascii=False, indent=2)

    print(f"Saved {len(updated_funds)} funds to {OUTPUT_FILE} ({TODAY_STR})")


if __name__ == "__main__":
    main()
