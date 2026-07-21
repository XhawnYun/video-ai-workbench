r"""
抖音短视频采集器 — 纯 DOM 提取 + BaseCrawler 浏览器管理。

使用前准备：
  1. pip install playwright && playwright install chromium
  2. 用调试模式启动Chrome并登录抖音（CDP模式，推荐）
  3. 或使用 --headless --user-data-dir <已登录的Chrome用户目录>

运行示例：
  python -m src.crawler.douyin --keyword "AI工具" --min-likes 100
  python -m src.crawler.douyin --keyword "科普" --headless --user-data-dir "C:\temp\chrome_dy"
  python -m src.crawler.douyin --keyword "干货" --headless --cookie "sessionid=..."
"""

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import random
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from loguru import logger

from .base import BaseCrawler

# ── Playwright types (lazy) ──
try:
    from playwright.sync_api import Browser, BrowserContext, Page
except ImportError:
    Browser = None  # type: ignore
    BrowserContext = None  # type: ignore
    Page = None  # type: ignore


# ═══════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════

NOTE_URL_PREFIX = "https://www.douyin.com/video/"
SCROLL_DISTANCE_MIN, SCROLL_DISTANCE_MAX = 300, 800
SCROLL_DELAY_MIN, SCROLL_DELAY_MAX = 2.0, 6.0
CONSECUTIVE_EMPTY_LIMIT = 3
HUMAN_DELAY_MIN, HUMAN_DELAY_MAX = 0.3, 1.5
PAGE_LOAD_WAIT_MIN, PAGE_LOAD_WAIT_MAX = 3.0, 6.0
PAGE_TIMEOUT = 45_000
ELEMENT_TIMEOUT = 15_000
CAPTCHA_WAIT = 90

CSV_FIELDS = [
    "source_platform", "video_id", "video_url", "title",
    "author_id", "author_name", "follower_count",
    "like_count", "comment_count", "share_count", "play_count",
    "duration_sec", "publish_time", "tags", "crawled_at", "md5_hash",
]

SPINNER_SELECTORS = ['[class*="loading"]', '[class*="spinner"]', '[class*="spin"]']
CAPTCHA_SELECTORS = ['[class*="captcha"]', '[class*="verify"]', '#captcha']


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def parse_count(text: str) -> int:
    if not text: return 0
    text = str(text).strip().lower().replace(",", "").replace(" ", "")
    if not text: return 0
    try:
        if "万" in text or "w" in text: return int(float(text.replace("万","").replace("w","")) * 10_000)
        if "亿" in text: return int(float(text.replace("亿","")) * 100_000_000)
        return int(float(text))
    except (ValueError, TypeError): return 0


def extract_video_id(url_or_text: str) -> str:
    m = re.search(r"/(?:video|note)/(\d{15,20})", url_or_text)
    if m: return m.group(1)
    m = re.search(r"^(\d{15,20})$", url_or_text.strip())
    return m.group(1) if m else ""


def url_md5(url: str) -> str: return hashlib.md5(url.encode("utf-8")).hexdigest()


def parse_relative_time(text: str) -> Optional[datetime]:
    if not text: return None
    text = str(text).strip().lstrip("·").strip()
    now = datetime.now()
    try:
        if "刚刚" in text or "刚才" in text: return now
        m = re.search(r'(\d+)\s*天前', text)
        if m: return now - timedelta(days=int(m.group(1)))
        m = re.search(r'(\d+)\s*小时前', text)
        if m: return now - timedelta(hours=int(m.group(1)))
        m = re.search(r'(\d+)\s*分钟前', text)
        if m: return now - timedelta(minutes=int(m.group(1)))
        m = re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*日', text)
        if m:
            month, day = int(m.group(1)), int(m.group(2))
            dt = datetime(now.year, month, day)
            return dt if dt <= now else datetime(now.year - 1, month, day)
        m = re.search(r'(\d{4}-\d{2}-\d{2})', text)
        if m: return datetime.strptime(m.group(1), "%Y-%m-%d")
    except Exception: pass
    return None


def load_existing_md5s(csv_path: Path) -> set[str]:
    ids: set[str] = set()
    if csv_path.exists():
        try:
            with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                if "md5_hash" in (reader.fieldnames or []):
                    for row in reader:
                        h = row.get("md5_hash", "").strip()
                        if h: ids.add(h)
            logger.info(f"已加载 {len(ids)} 条去重记录")
        except Exception as e:
            logger.warning(f"读取已有CSV失败: {e}")
    return ids


# ═══════════════════════════════════════════════════════════════
# DouyinCrawler
# ═══════════════════════════════════════════════════════════════

class DouyinCrawler(BaseCrawler):
    """抖音视频采集器 — 纯DOM提取 + BaseCrawler浏览器管理。"""

    def __init__(
        self,
        remote_debugging_port: int = 9222,
        min_likes: int = 100,
        headless: bool = False,
        user_data_dir: Optional[str] = None,
        cookie_file: Optional[str] = None,
        debug: bool = False,
    ):
        super().__init__(
            platform="douyin",
            remote_debugging_port=remote_debugging_port,
            headless=headless,
            user_data_dir=user_data_dir,
            cookie_file=cookie_file,
        )
        self.min_likes = min_likes
        self.debug = debug
        self._seen_md5s: set[str] = set()
        self._screenshot_seq = 0

    # ── Browser ──────────────────────────────────────────────
    # _connect_browser() inherited from BaseCrawler (CDP-first)

    # ── Screenshot ───────────────────────────────────────────
    def _screenshot(self, label: str):
        if not self.debug or not self._page: return
        self._screenshot_seq += 1
        d = Path("data/debug"); d.mkdir(parents=True, exist_ok=True)
        try: self._page.screenshot(path=str(d / f"dy_{self._screenshot_seq:03d}_{label}.png"))
        except Exception: pass

    # ── Human behavior ───────────────────────────────────────
    def _human_delay(self, min_s=None, max_s=None):
        time.sleep(random.uniform(min_s or HUMAN_DELAY_MIN, max_s or HUMAN_DELAY_MAX))

    def _random_mouse_move(self):
        try:
            self._page.mouse.move(random.randint(100, 800), random.randint(100, 600))
            self._human_delay(0.1, 0.3)
        except Exception: pass

    def _scroll_page(self) -> bool:
        try:
            info = self._page.evaluate("""
                () => ({scrollY: window.scrollY||window.pageYOffset,
                        scrollHeight: document.body.scrollHeight,
                        innerHeight: window.innerHeight})""")
            if info["scrollY"] + info["innerHeight"] >= info["scrollHeight"] - 50:
                return False
            self._page.mouse.wheel(0, random.randint(SCROLL_DISTANCE_MIN, SCROLL_DISTANCE_MAX))
            return True
        except Exception: return False

    # ── Page checks ──────────────────────────────────────────
    def _check_page_ok(self) -> tuple[bool, str]:
        try:
            s = self._page.evaluate("""
                () => ({url:location.href, title:document.title,
                        body:(document.body?.innerText||'').slice(0,500),
                        vids:document.querySelectorAll('a[href*=\"/video/\"]').length})""")
            if "/login" in s.get("url",""): return False, "跳转登录页"
            title, body = s.get("title",""), s.get("body","")
            for kw in ["页面不见了","出错了","访问异常","请求过于频繁","休息一下"]:
                if kw in title or kw in body: return False, f"错误: '{kw}'"
            for kw in ["验证码","滑块验证","安全校验","captcha","verify"]:
                if kw in title or kw in body[:300]: return False, f"验证码: '{kw}'"
            if len(body) < 150 and s.get("vids",0) == 0: return False, "页面无内容"
            return True, f"OK ({s.get('vids',0)}个视频链接)"
        except Exception as e: return False, str(e)

    def _is_spinner_visible(self) -> bool:
        try:
            for sel in SPINNER_SELECTORS:
                el = self._page.query_selector(sel)
                if el and el.is_visible(): return True
        except Exception: pass
        return False

    def _wait_for_spinner_gone(self, timeout_s=15):
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            if not self._is_spinner_visible(): return
            self._human_delay(0.5, 1.0)

    def _check_captcha(self) -> bool:
        try:
            for sel in CAPTCHA_SELECTORS:
                el = self._page.query_selector(sel)
                if el and el.is_visible(): return True
            body = self._page.evaluate("() => document.body?.innerText || ''")
            for kw in ["验证码","滑块验证","请完成验证","captcha","verify"]:
                if kw in body: return True
        except Exception: pass
        return False

    def _wait_for_video_cards(self, timeout_s=15) -> bool:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                n = self._page.evaluate("()=>document.querySelectorAll('.search-result-card').length")
                if n > 0:
                    logger.info(f"  检测到 {n} 个视频卡片")
                    return True
            except Exception: pass
            self._human_delay(0.5, 1.0)
        logger.warning("  等待视频卡片超时")
        return False

    def _count_video_cards(self) -> int:
        try: return self._page.evaluate("()=>document.querySelectorAll('.search-result-card').length")
        except Exception: return 0

    # ── DOM extraction ───────────────────────────────────────
    def _extract_cards_from_dom(self) -> list[dict]:
        cards: list[dict] = []
        try:
            extracted = self._page.evaluate("""
                () => {
                    const cards = document.querySelectorAll('.search-result-card');
                    const results = [];
                    cards.forEach(card => {
                        const fiberKey = Object.keys(card).find(k => k.startsWith('__reactFiber'));
                        let awemeId = '';
                        if (fiberKey) {
                            let fiber = card[fiberKey];
                            function dfs(f, d) {
                                if (!f || d <= 0) return '';
                                const p = f.memoizedProps || f.pendingProps || {};
                                const inf = p.awemeInfo || p.aweme_info;
                                if (inf && (inf.aweme_id || inf.awemeId)) return inf.aweme_id || inf.awemeId;
                                if (p.aweme_id || p.awemeId) return p.aweme_id || p.awemeId;
                                let c = f.child; while(c) { const r=dfs(c,d-1); if(r) return r; c=c.sibling; }
                                return '';
                            }
                            awemeId = dfs(fiber, 30) || dfs(fiber.return, 15) || '';
                        }
                        if (!awemeId) return;
                        const fullText = (card.innerText || '').trim();
                        const lines = fullText.split('\\n').filter(l => l.trim());
                        let title='', author='';
                        for (const l of lines) {
                            const c=l.trim();
                            if (c.length > title.length && !/^[\\d,.万w赞]+$/.test(c) && !/^\\d{1,2}:\\d{2}$/.test(c) && !c.startsWith('@') && !/\\d+天前|\\d+小时前|刚刚|\\d+月\\d+日/.test(c)) title=c;
                        }
                        for (const l of lines) { if (l.trim().startsWith('@')) { author=l.trim().replace(/^@/,''); break; } }
                        let likeText='', durationText='', timeText='';
                        for (const l of lines) { if (/^[\\d,.]+\\s*[万w]?$/.test(l.trim())) { likeText=l.trim(); break; } }
                        for (const l of lines) { if (/^\\d{1,2}:\\d{2}$/.test(l.trim())) { durationText=l.trim(); break; } }
                        for (const l of lines) { if (/\\d+天前|\\d+小时前|\\d+分钟前|昨天|前天|刚刚|\\d+月\\d+日/.test(l.trim())) { timeText=l.trim(); break; } }
                        const tags=[];
                        (fullText.match(/#([一-鿿\\w]+)/g)||[]).forEach(t=>{const tag=t.replace('#','').trim(); if(tag&&!tags.includes(tag))tags.push(tag)});
                        results.push({video_id:awemeId, url:'https://www.douyin.com/video/'+awemeId, title, author_name:author, author_id:'', follower_count:0, like_text:likeText, like_count:0, comment_count:0, share_count:0, play_count:0, duration_text:durationText, duration_sec:0, time_text:timeText, publish_time:null, tags});
                    });
                    return results;
                }
            """)
            if not extracted: return cards
            for item in extracted:
                if not item.get("video_id"): continue
                item["like_count"] = parse_count(item.get("like_text",""))
                dur = item.get("duration_text","")
                if dur and ":" in dur:
                    try: item["duration_sec"] = int(dur.split(":")[0])*60 + int(dur.split(":")[1])
                    except Exception: pass
                tt = item.get("time_text","")
                if tt: item["publish_time"] = parse_relative_time(tt)
                cards.append(item)
        except Exception as e: logger.warning(f"  DOM提取异常: {e}")
        return cards

    # ── CSV ──────────────────────────────────────────────────
    def _to_csv_row(self, card: dict) -> dict:
        pub = card.get("publish_time")
        return {
            "source_platform": "douyin", "video_id": card.get("video_id",""),
            "video_url": card.get("url",""), "title": card.get("title",""),
            "author_id": card.get("author_id",""), "author_name": card.get("author_name",""),
            "follower_count": card.get("follower_count",0), "like_count": card.get("like_count",0),
            "comment_count": card.get("comment_count",0), "share_count": card.get("share_count",0),
            "play_count": card.get("play_count",0), "duration_sec": float(card.get("duration_sec",0)),
            "publish_time": pub.isoformat() if hasattr(pub,'isoformat') else str(pub) if pub else "",
            "tags": json.dumps(card.get("tags",[]), ensure_ascii=False),
            "crawled_at": datetime.now().isoformat(), "md5_hash": url_md5(card.get("url","")),
        }

    def _append_to_csv(self, row: dict, csv_path: Path):
        exists = csv_path.exists() and csv_path.stat().st_size > 0
        try:
            with open(csv_path, "a", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
                if not exists: w.writeheader()
                w.writerow(row)
        except Exception as e: logger.error(f"写入CSV失败: {e}")

    # ── Abstract methods ─────────────────────────────────────
    def get_video_info(self, video_url: str) -> dict:
        raise NotImplementedError("get_video_info not implemented for douyin")

    # ── Main search ──────────────────────────────────────────
    def search(
        self, keyword: str = "", days: int = 0, max_results: int = 50,
        output_csv: str = "data/crawler/douyin_results.csv",
    ) -> list[dict]:
        logger.info("=" * 55)
        logger.info(f"抖音爬虫启动 (headless={self.headless})")
        logger.info(f"  关键词: '{keyword}', 目标: {max_results}条, 最低点赞: {self.min_likes}")
        logger.info("=" * 55)

        csv_path = Path(output_csv); csv_path.parent.mkdir(parents=True, exist_ok=True)
        existing_hashes = load_existing_md5s(csv_path)
        self._seen_md5s = set()

        self._connect_browser()
        results: list[dict] = []
        effective_keyword = keyword.strip()
        if not effective_keyword:
            logger.error("必须提供搜索关键词"); self.close(); return []

        try:
            search_url = f"https://www.douyin.com/search/{quote(effective_keyword)}?type=general"
            logger.info(f"Step 1: 访问搜索页 {search_url}")
            try: self._page.goto(search_url, wait_until="load", timeout=PAGE_TIMEOUT)
            except Exception: logger.warning("搜索页加载超时，继续...")
            self._screenshot("01_search_page")

            cards_ready = self._wait_for_video_cards(20)
            if not cards_ready:
                try: self._page.reload(wait_until="load", timeout=PAGE_TIMEOUT)
                except Exception: pass
                cards_ready = self._wait_for_video_cards(25)
            if not cards_ready:
                ok, msg = self._check_page_ok()
                logger.warning(f"  卡片未出现，页面状态: {msg}")
                if "验证码" in msg:
                    logger.warning(f"检测到验证码！等待 {CAPTCHA_WAIT} 秒...")
                    time.sleep(CAPTCHA_WAIT)
                    try: self._page.goto(search_url, wait_until="load", timeout=PAGE_TIMEOUT)
                    except Exception: pass
                    self._wait_for_video_cards(25)
            self._screenshot("02_initial_cards")

            logger.info("Step 2: 开始滚动采集...")
            consecutive_empty, scroll_round, prev_count = 0, 0, 0
            while len(results) < max_results and consecutive_empty < CONSECUTIVE_EMPTY_LIMIT:
                scroll_round += 1
                before = len(results)
                for card in self._extract_cards_from_dom():
                    if len(results) >= max_results: break
                    md5 = url_md5(card["url"])
                    if md5 in self._seen_md5s or md5 in existing_hashes: continue
                    self._seen_md5s.add(md5)
                    if card.get("like_count",0) < self.min_likes: continue
                    if days > 0 and card.get("publish_time"):
                        if card["publish_time"] < datetime.now() - timedelta(days=days): continue
                    record = self._to_csv_row(card)
                    results.append(record); existing_hashes.add(md5)
                    self._append_to_csv(record, csv_path)

                added = len(results) - before
                cur_count = self._count_video_cards()
                if added > 0 or cur_count > prev_count:
                    logger.info(f"  第{scroll_round}轮: +{added}条, 累计 {len(results)}/{max_results}")
                    consecutive_empty = 0
                else: consecutive_empty += 1
                prev_count = max(prev_count, cur_count)
                if len(results) >= max_results: break
                if consecutive_empty >= CONSECUTIVE_EMPTY_LIMIT: break
                if self._check_captcha():
                    logger.warning(f"验证码！等待 {CAPTCHA_WAIT} 秒..."); time.sleep(CAPTCHA_WAIT)
                    try: self._page.goto(search_url, wait_until="load", timeout=PAGE_TIMEOUT)
                    except Exception: pass
                    consecutive_empty = 0; prev_count = 0; continue
                if not self._scroll_page():
                    self._human_delay(SCROLL_DELAY_MIN, SCROLL_DELAY_MAX)
                    if not self._scroll_page(): break
                self._human_delay(SCROLL_DELAY_MIN, SCROLL_DELAY_MAX)
                if self._is_spinner_visible(): self._wait_for_spinner_gone()
                if random.random() < 0.4: self._random_mouse_move()
                if random.random() < 0.15: time.sleep(random.uniform(1.5, 3.5))

        except KeyboardInterrupt: logger.info("用户中断")
        except Exception as e: logger.error(f"采集异常: {e}\n{traceback.format_exc()}")
        finally:
            self._screenshot("99_final"); self.close()

        logger.info(f"采集完成: {len(results)} 条 (≥{self.min_likes}赞), 保存到 {csv_path}")
        return results


# ═══════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════

def main():
    p = argparse.ArgumentParser(description="抖音短视频采集器")
    p.add_argument("--keyword", "-k", default="", help="搜索关键词")
    p.add_argument("--days", "-d", type=int, default=0, help="时间范围（天）")
    p.add_argument("--output", "-o", default="data/crawler/douyin_results.csv")
    p.add_argument("--max-results", "-n", type=int, default=50)
    p.add_argument("--min-likes", "-l", type=int, default=100)
    p.add_argument("--port", "-p", type=int, default=9222, help="Chrome调试端口")
    p.add_argument("--headless", action="store_true", help="无头模式")
    p.add_argument("--user-data-dir", default=None, help="Chrome用户数据目录（无头模式登录态）")
    p.add_argument("--cookie", default="", help="Cookie字符串（无头模式登录态）")
    p.add_argument("--debug", action="store_true")
    p.add_argument("--verbose", "-v", action="store_true")
    args = p.parse_args()

    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if args.verbose else "INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>", colorize=True)

    crawler = DouyinCrawler(
        remote_debugging_port=args.port, min_likes=args.min_likes,
        headless=args.headless, user_data_dir=args.user_data_dir,
        cookie_file=args.cookie if args.cookie else None, debug=args.debug,
    )
    crawler.search(keyword=args.keyword, days=args.days, max_results=args.max_results, output_csv=args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
