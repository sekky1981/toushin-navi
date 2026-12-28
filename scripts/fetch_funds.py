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


def fetch_yahoo_history_nav(code):
    """
    Yahoo!ファイナンスの履歴ページ（/history）から最新行の基準価額・前日比と、
    テーブルにある複数日分の履歴リストを一括取得する。
    """
    url = f"https://finance.yahoo.co.jp/quote/{code}/history"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    res = None
    for attempt in range(3):
        try:
            res = requests.get(url, headers=headers, timeout=15)
            if res.status_code == 200:
                break
            if res.status_code >= 500 and attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            print(f"  [DEBUG] yahoo history {code}: HTTP {res.status_code}")
            return None, None, []
        except Exception as e:
            if attempt == 2:
                print(f"  [DEBUG] yahoo history {code} error: {e}")
                return None, None, []
            time.sleep(2.0 * (attempt + 1))

    if res is None or res.status_code != 200:
        return None, None, []

    try:
        soup = BeautifulSoup(res.text, "html.parser")

        nav_idx = 1
        diff_idx = 2
        # ヘッダー行から「基準価額」「前日比」の列インデックスを探す
        for tr in soup.find_all("tr"):
            ths = [th.get_text(" ", strip=True) for th in tr.find_all("th")]
            if not ths:
                continue
            for i, text in enumerate(ths):
                if "基準価額" in text:
                    nav_idx = i
                elif "前日比" in text:
                    diff_idx = i

        rows_history = []
        latest_nav = None
        latest_change = 0

        # テーブル行から日付・基準価額・前日比をすべて抽出
        for tr in soup.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if len(cells) < 2:
                continue
            dm = re.search(r"(\d{4})[/-年](\d{1,2})[/-月](\d{1,2})", cells[0])
            if not dm:
                continue

            date_str = f"{int(dm.group(1)):04d}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"
            if nav_idx < len(cells):
                raw_nav = re.sub(r"[^\d]", "", cells[nav_idx])
                if raw_nav:
                    nav_val = int(raw_nav)
                    if 1000 <= nav_val <= 200000:
                        rows_history.append({"date": date_str, "value": nav_val})
                        if latest_nav is None:
                            latest_nav = nav_val
                            if diff_idx < len(cells):
                                diff_m = re.search(r"([+\-−]?[\d,]+)", cells[diff_idx])
                                if diff_m:
                                    latest_change = int(
                                        diff_m.group(1).replace(",", "").replace("−", "-")
                                    )

        if latest_nav is not None:
            print(f"  [DEBUG] yahoo history {code}: fetched {len(rows_history)} rows (latest={latest_nav})")
            return latest_nav, latest_change, rows_history
        print(f"  [DEBUG] yahoo history {code}: table not found in SSR HTML")
    except Exception as e:
        print(f"  [DEBUG] yahoo history {code} parse error: {e}")
    return None, None, []


def fetch_fund_nav_with_fallback(code):
    """
    Yahoo!ファイナンスの履歴ページ（/history）を優先して取得し、
    取得できない場合のみ quote ページを試みる。
    """
    nav, change, rows_history = fetch_yahoo_history_nav(code)
    if nav is not None:
        return nav, change, "yahoo-history", rows_history

    nav, change = fetch_yahoo_fund_nav(code)
    if nav is not None:
        return nav, change, "yahoo", []

    return None, None, "none", []


def main():
    existing = load_existing_funds()
    updated_funds = []

    for cfg in FUNDS_CONFIG:
        fid = cfg["id"]
        prev = existing.get(fid, {})

        nav, change, source, fetched_history = fetch_fund_nav_with_fallback(cfg["code"])
        # Yahoo!ファイナンスへの連続アクセスによる500エラー回避のため少し待機
        time.sleep(1.5)
        if nav is None:
            # 取得に失敗した場合は前回値（初回はデフォルト値）を使用
            nav = prev.get("nav", cfg["default_nav"])
            change = prev.get("change", 0)
            print(f"[FALLBACK] {cfg['shortName']}: {nav} (change: {change})")
        else:
            print(f"[OK:{source}] {cfg['shortName']}: {nav} (change: {change})")

        # 既存履歴に、取得した複数日分の履歴を上書きマージ（古い異常値も正しい値で更新）
        history = list(prev.get("history", []))
        history_map = {}
        for p in history:
            if isinstance(p, dict) and p.get("date") and p.get("value") is not None:
                try:
                    history_map[str(p["date"])] = int(round(float(p["value"])))
                except (ValueError, TypeError):
                    continue
        for p in fetched_history:
            history_map[p["date"]] = p["value"]
        history_map[TODAY_STR] = nav

        # 日付順にソートし、履歴が増えすぎないよう直近約3年分(1100件)に制限
        history = [{"date": d, "value": history_map[d]} for d in sorted(history_map.keys())][-1100:]
        print(f"  [DEBUG] {cfg['shortName']} history count: {len(history)} (fetched={len(fetched_history)})")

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
