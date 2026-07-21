r"""
小红书热门选题爬虫 — BaseCrawler 浏览器管理 + API拦截 + DOM提取 + INITIAL_STATE。

使用前准备：
  1. pip install playwright && playwright install chromium
  2. 用调试模式启动Chrome并登录小红书（推荐）
  3. 或使用 --headless --user-data-dir <已登录的Chrome用户目录>

运行示例：
  python -m src.crawler.xiaohongshu --keyword "科技数码"
  python -m src.crawler.xiaohongshu --keyword "AI工具" --headless --user-data-dir "C:\temp\chrome_xhs"
  python -m src.crawler.xiaohongshu --keyword "AI工具" --debug
"""

import argparse
import csv
import hashlib
import json
import random
import re
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from loguru import logger

from .base import BaseCrawler

try:
    from playwright.sync_api import Browser, BrowserContext, Page, Response
except ImportError:
    Browser = None  # type: ignore
    BrowserContext = None  # type: ignore
    Page = None  # type: ignore
    Response = None  # type: ignore


# ═══════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════

SEARCH_URLS = [
    "https://www.xiaohongshu.com/search_result?keyword={keyword}&source=web_search_result_notes",
    "https://www.xiaohongshu.com/search_result?keyword={keyword}&type=51",
]
NOTE_URL_PREFIX = "https://www.xiaohongshu.com/explore/"
SCROLL_MIN, SCROLL_MAX = 4, 9
PAUSE_MIN, PAUSE_MAX = 2.5, 6.0
PAGE_TIMEOUT = 45_000
CAPTCHA_WAIT = 90

CSV_FIELDS = [
    "source_platform", "video_id", "video_url", "title",
    "author_id", "author_name", "follower_count",
    "like_count", "comment_count", "share_count", "play_count",
    "duration_sec", "publish_time", "tags", "crawled_at", "md5_hash",
]

STEALTH_INIT_SCRIPT = """
Object.defineProperty(navigator,'webdriver',{get:()=>undefined});
window.chrome={runtime:{}};
Object.defineProperty(navigator,'plugins',{get:()=>[].slice.call([1,2,3,4,5])});
Object.defineProperty(navigator,'languages',{get:()=>['zh-CN','zh','en']});
Object.defineProperty(navigator,'platform',{get:()=>'iPhone'});
Object.defineProperty(navigator,'hardwareConcurrency',{get:()=>8});
Object.defineProperty(navigator,'deviceMemory',{get:()=>8});
Object.defineProperty(navigator,'maxTouchPoints',{get:()=>5});
delete window.CDC_ADOQ_STASUK;
window.__stealth_injected=true;
"""

# ── API URL patterns to intercept ──
API_INTERCEPT_PATTERNS = [
    "/api/sns/web/v1/search/notes",
    "/api/sns/web/v1/search",
    "/api/sns/web/v1/feed",
    "/api/sns/web/v1/homefeed",
    "/api/sns/web/v1/note/",
    "search", "feed", "note", "explore", "recommend",
]


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def parse_count(text: str) -> int:
    if not text: return 0
    text = str(text).strip().replace(",", "").replace(" ", "")
    if not text: return 0
    try:
        if "万" in text: return int(float(text.replace("万", "")) * 10_000)
        if "w" in text.lower(): return int(float(text.lower().replace("w", "")) * 10_000)
        return int(float(text))
    except ValueError: return 0


def extract_note_id(url: str) -> str:
    m = re.search(r"/explore/([a-f0-9]{24})", url)
    return m.group(1) if m else ""


def url_md5(url: str) -> str: return hashlib.md5(url.encode("utf-8")).hexdigest()


def load_existing_ids(csv_path: Path) -> set[str]:
    ids: set[str] = set()
    if csv_path.exists():
        try:
            with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    h = row.get("md5_hash", "").strip()
                    if h: ids.add(h)
            logger.info(f"已加载 {len(ids)} 条去重记录")
        except Exception as e: logger.warning(f"读取CSV失败: {e}")
    return ids


# ═══════════════════════════════════════════════════════════════
# XiaohongshuCrawler
# ═══════════════════════════════════════════════════════════════

class XiaohongshuCrawler(BaseCrawler):
    """小红书笔记采集器 — CDP优先 + API拦截 + INITIAL_STATE + DOM提取。"""

    def __init__(
        self,
        remote_debugging_port: int = 9222,
        min_likes: int = 1000,
        headless: bool = False,
        user_data_dir: Optional[str] = None,
        cookie_file: Optional[str] = None,
        debug: bool = False,
    ):
        super().__init__(
            platform="xiaohongshu",
            remote_debugging_port=remote_debugging_port,
            headless=headless,
            user_data_dir=user_data_dir,
            cookie_file=cookie_file,
        )
        self.min_likes = min_likes
        self.debug = debug
        self._intercepted: list[dict] = []
        self._seen_ids: set[str] = set()
        self._screenshot_seq = 0

    # ═══════════════════════════════════════════════════════════════
    # Browser (CDP-first — single check in base.py, no pre-check here)
    # ═══════════════════════════════════════════════════════════════

    def _connect_browser(self) -> None:
        """连接浏览器 — CDP优先策略。

        不执行独立的 CDP 预检——完全委托给基类 _connect_browser()，
        避免重复调用 _is_cdp_available() 导致 socket 时序不一致。

        基类在 sync_playwright().start() 之后只调用一次 _is_cdp_available()，
        保证 debug=True 和 debug=False 下行为完全相同。

        --headless 和 --debug 不影响 CDP 优先策略。
        """
        logger.info(
            f"[{self.platform}] 浏览器连接: headless={self.headless}, debug={self.debug}"
        )

        # 委托基类处理 CDP 连接或 headless 回退 (内部只调一次 _is_cdp_available)
        super()._connect_browser()

        if self._page:
            self._page.add_init_script(STEALTH_INIT_SCRIPT)
            self._page.on("response", self._on_api_response)
            self._intercepted = []
            logger.info(f"[{self.platform}] 反检测脚本已注入 + API拦截已启用")

    # ═══════════════════════════════════════════════════════════════
    # API Response Interception
    # ═══════════════════════════════════════════════════════════════

    def _on_api_response(self, response: "Response") -> None:
        """拦截搜索/推荐 API 响应并提取结构化数据。"""
        try:
            url = response.url
            if not any(kw in url for kw in API_INTERCEPT_PATTERNS):
                return
            if response.status != 200:
                return

            body = response.json()
            if not body or not isinstance(body, dict):
                return

            # Debug: save intercepted response
            if self.debug:
                self._save_intercepted_debug(url, body)

            # Extract items from multiple possible paths
            extracted = self._extract_items_from_api_body(body)
            if extracted:
                for note in extracted:
                    card = self._parse_api_note(note)
                    if card:
                        self._intercepted.append(card)
                        if self.debug:
                            logger.debug(
                                f"  [API] {card.get('title','')[:40]} | "
                                f"赞={card.get('like_count',0)} | "
                                f"作者={card.get('author_name','')}"
                            )

        except Exception:
            pass

    def _extract_items_from_api_body(self, body: dict) -> list[dict]:
        """从 API 响应体中提取 items 列表。多路径兼容。"""
        items: list[dict] = []

        # Path 1: data.items (most common for search)
        data = body.get("data", {})
        if isinstance(data, dict):
            candidates = data.get("items") or data.get("notes") or data.get("feeds") or \
                         data.get("cards") or data.get("note_list") or []
            if isinstance(candidates, list):
                items = candidates

        # Path 2: data itself is a list
        if not items and isinstance(data, list):
            items = data

        # Path 3: Top-level items
        if not items:
            candidates = body.get("items") or body.get("notes") or body.get("feeds") or []
            if isinstance(candidates, list):
                items = candidates

        # Path 4: Deeply nested (some API versions)
        if not items:
            # Try data.data.items
            inner = data.get("data", {}) if isinstance(data, dict) else {}
            if isinstance(inner, dict):
                candidates = inner.get("items") or inner.get("notes") or []
                if isinstance(candidates, list):
                    items = candidates

        if items and self.debug:
            logger.debug(f"  [API拦截] {len(items)} 条 from {body.get('code','?')}")

        return items

    def _drain_intercepted(self) -> list[dict]:
        """取出 API 拦截到的数据（去重）。"""
        cards = []
        for item in self._intercepted:
            vid = item.get("video_id") or item.get("note_id", "")
            if vid and vid not in self._seen_ids:
                cards.append(item)
                self._seen_ids.add(vid)
        self._intercepted.clear()
        return cards

    def _save_intercepted_debug(self, url: str, body: dict) -> None:
        """Debug: save intercepted API response to data/debug/xhs_intercepted.json.

        Only saves search/feed related responses.
        """
        if not self.debug:
            return
        # Only save search/feed API responses
        if not any(kw in url for kw in ("/search/notes", "/feed", "/search_result")):
            return
        try:
            d = Path("data/debug")
            d.mkdir(parents=True, exist_ok=True)
            collected_path = d / "xhs_intercepted.json"
            existing: list[dict] = []
            if collected_path.exists():
                try:
                    existing = json.loads(collected_path.read_text(encoding="utf-8"))
                except Exception:
                    pass
            # Extract counts + first item keys for field inspection
            items = self._extract_items_from_api_body(body)
            entry: dict = {"timestamp": datetime.now().strftime("%H:%M:%S"),
                           "url": url[:150], "item_count": len(items)}
            if items:
                first = items[0]
                entry["first_item_top_keys"] = sorted(str(k) for k in first.keys())
                nc = first.get("note_card") or first.get("noteCard") or {}
                if isinstance(nc, dict):
                    entry["note_card_keys"] = sorted(str(k) for k in nc.keys())
                    interact = nc.get("interact_info") or nc.get("interactInfo") or {}
                    if isinstance(interact, dict):
                        entry["interact_keys"] = sorted(str(k) for k in interact.keys())
            existing.append(entry)
            collected_path.write_text(
                json.dumps(existing[-50:], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.debug(f"  [DEBUG] API响应已保存: {len(items)} 条, top_keys={entry.get('first_item_top_keys',[])}")
        except Exception:
            pass

    # ═══════════════════════════════════════════════════════════════
    # API Note Parsing (enhanced field compatibility)
    # ═══════════════════════════════════════════════════════════════

    def _parse_api_note(self, note: dict) -> Optional[dict]:
        """解析 API 返回的单条笔记 → 标准 card dict。

        三层回退:
        1. note_card / noteCard 包装
        2. 顶级字段 (id + model_type)
        3. 任意包含 note_id 的子对象
        """
        try:
            # ── Unwrap: note_card or noteCard ──
            nc = note.get("note_card") or note.get("noteCard")

            # 回退: 如果没有 note_card 包装，尝试顶级字段
            if not isinstance(nc, dict):
                # 检查顶级是否有 id + 标题类字段
                if note.get("id") and (note.get("display_title") or note.get("title") or note.get("desc")):
                    nc = note
                else:
                    # 搜索所有子对象找 note_id
                    for _k, _v in note.items():
                        if isinstance(_v, dict) and (_v.get("note_id") or _v.get("noteId")):
                            nc = _v
                            break
                    if not isinstance(nc, dict):
                        nc = note

            # ── note_id ──
            note_id = str(
                nc.get("note_id") or nc.get("noteId") or
                nc.get("id") or note.get("note_id") or
                note.get("noteId") or ""
            )
            if not note_id:
                return None

            # ── User info ──
            user = (nc.get("user") or note.get("user") or
                    note.get("author") or note.get("owner") or {})
            author_name = (
                user.get("nickname") or user.get("nick_name") or
                user.get("name") or user.get("nickName") or ""
            )
            author_id = str(
                user.get("user_id") or user.get("userId") or
                user.get("id") or ""
            )
            follower_count = int(
                user.get("follower_count") or user.get("followerCount") or
                user.get("fans") or user.get("fansCount") or 0
            )

            # ── Interaction data ──
            interact = (nc.get("interact_info") or nc.get("interactInfo") or
                        note.get("interact_info") or note.get("interactInfo") or nc)
            like_count = int(
                interact.get("liked_count") or interact.get("likedCount") or
                interact.get("likes") or nc.get("likes") or
                nc.get("liked_count") or nc.get("likedCount") or 0
            )
            comment_count = int(
                interact.get("comment_count") or interact.get("commentsCount") or
                interact.get("comments") or nc.get("comment_count") or
                nc.get("commentsCount") or 0
            )
            share_count = int(
                interact.get("collected_count") or interact.get("collectedCount") or
                interact.get("shared_count") or interact.get("sharedCount") or
                interact.get("shares") or nc.get("collected_count") or
                nc.get("collectedCount") or 0
            )
            play_count = int(
                nc.get("view_count") or nc.get("viewCount") or
                nc.get("views") or note.get("views") or 0
            )

            # ── Title ──
            title = (
                nc.get("display_title") or nc.get("displayTitle") or
                nc.get("title") or nc.get("desc") or nc.get("description") or
                note.get("display_title") or note.get("displayTitle") or
                note.get("title") or ""
            )

            # ── Duration ──
            video_info = nc.get("video") or {}
            dur = float(
                video_info.get("duration") or
                nc.get("duration") or
                note.get("duration") or 0
            )
            if dur > 10000:
                dur /= 1000.0

            # ── Publish time ──
            pub_time = None
            ts = (nc.get("time") or nc.get("publish_time") or
                  nc.get("create_time") or nc.get("createTime") or
                  nc.get("timestamp") or 0)
            if ts and int(ts) > 1000000000:
                try:
                    ts_int = int(ts)
                    if ts_int > 1000000000000:
                        ts_int //= 1000
                    pub_time = datetime.fromtimestamp(ts_int)
                except (ValueError, OSError):
                    pass

            # ── Tags ──
            tags: list[str] = []
            for t in (nc.get("tag_list") or nc.get("tagList") or
                      nc.get("tags") or note.get("tags") or []):
                if isinstance(t, dict):
                    name = t.get("name") or t.get("tag_name") or t.get("tagName") or ""
                    if name: tags.append(name)
                elif isinstance(t, str):
                    tags.append(t)
            # Extract #hashtags from title
            for m in re.findall(r'#([^#\s]+)', title):
                if m not in tags:
                    tags.append(m)

            return {
                "note_id": note_id,
                "url": f"{NOTE_URL_PREFIX}{note_id}",
                "title": title,
                "author_id": author_id,
                "author_name": author_name,
                "follower_count": follower_count,
                "like_count": like_count,
                "comment_count": comment_count,
                "share_count": share_count,
                "play_count": play_count,
                "duration_sec": dur,
                "publish_time": pub_time,
                "tags": tags,
            }
        except Exception as e:
            logger.debug(f"  _parse_api_note 失败: {e}")
            return None

    # ═══════════════════════════════════════════════════════════════
    # INITIAL_STATE Extraction (SSR data, most reliable)
    # ═══════════════════════════════════════════════════════════════

    def _extract_from_initial_state(self) -> list[dict]:
        """从 window.__INITIAL_STATE__ 提取笔记列表 (JSON.stringify 安全序列化)。

        优先路径:
          - __INITIAL_STATE__.search.notes
          - __INITIAL_STATE__.feed / explore.feeds
        """
        cards: list[dict] = []
        try:
            # 使用 JSON.stringify 只提取需要的部分，避免序列化整个 __INITIAL_STATE__
            raw = self._page.evaluate("""
                () => {
                    const s = window.__INITIAL_STATE__;
                    if (!s) return null;
                    try {
                        if (s.search && s.search.notes) return JSON.stringify(s.search.notes);
                        if (s.feed) return JSON.stringify(s.feed);
                        if (s.explore && s.explore.feeds) return JSON.stringify(s.explore.feeds);
                        if (s.note && s.note.noteDetail) return JSON.stringify(s.note.noteDetail);
                        if (s.note) return JSON.stringify(s.note);
                        return null;
                    } catch(e) { return null; }
                }
            """)

            if not raw:
                return cards

            data = json.loads(raw)

            items: list[dict] = []
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                items = (data.get("items") or data.get("notes") or
                         data.get("noteList") or data.get("feeds") or [])
                # 如果 data 本身是 note 对象而非列表，直接解析
                if not items and (data.get("note_id") or data.get("noteId")):
                    items = [data]

            for item in items:
                card = self._parse_api_note(item)
                if card:
                    vid = card.get("note_id", "")
                    if vid and vid not in self._seen_ids:
                        cards.append(card)
                        self._seen_ids.add(vid)

            if cards:
                logger.info(f"  [INITIAL_STATE] 提取 {len(cards)} 条")
            elif self.debug:
                logger.debug("  [INITIAL_STATE] 无可用数据")

        except json.JSONDecodeError as e:
            logger.debug(f"  INITIAL_STATE JSON解析失败: {e}")
        except Exception as e:
            logger.debug(f"  INITIAL_STATE 提取失败: {e}")

        return cards

    # ═══════════════════════════════════════════════════════════════
    # DOM Extraction (fallback, robust selectors)
    # ═══════════════════════════════════════════════════════════════

    def _extract_from_dom(self) -> list[dict]:
        """从当前页面 DOM 提取可见笔记卡片。多策略降级。

        策略:
          1. section 元素 + a[href*="/explore/"] 提取 note_id
          2. div[class*="note"] 作为卡片容器
          3. span[class*="title"] 提取标题
          4. span[class*="author"] / a[class*="nickname"] 提取作者
          5. 包含 "赞" 或数字的 span 提取点赞
          6. 包含 "天前"/"小时前" 的文本提取时间
        """
        cards: list[dict] = []
        try:
            extracted = self._page.evaluate("""
                () => {
                    const results = [];
                    const seen = new Set();

                    // Find all note links
                    const links = document.querySelectorAll(
                        'a[href*="/explore/"], section a[href*="/explore/"], div[class*="note"] a[href*="/explore/"]'
                    );
                    links.forEach(link => {
                        const href = link.getAttribute('href') || '';
                        const m = href.match(/\\/explore\\/([a-f0-9]{24})/);
                        if (!m) return;
                        const noteId = m[1];
                        if (seen.has(noteId)) return;
                        seen.add(noteId);

                        // Walk up to find card container (up to 6 levels)
                        let container = link;
                        for (let i = 0; i < 6; i++) {
                            const p = container.parentElement;
                            if (!p) break;
                            container = p;
                            const text = (container.innerText || '').trim();
                            if (text.length > 40) break;
                        }

                        const el = container;
                        const fullText = (el.innerText || '').trim();
                        const lines = fullText.split('\\n').filter(l => l.trim());

                        // Title: look for span[class*="title"] or longest non-numeric line
                        let title = '';
                        const titleEl = el.querySelector('span[class*="title"], a[class*="title"], [class*="title"]');
                        if (titleEl) {
                            title = (titleEl.innerText || '').trim();
                        }
                        if (!title) {
                            for (const l of lines) {
                                const c = l.trim();
                                if (c.length > title.length && !/^[\\d,.万w赞收藏评论分享]+$/.test(c) &&
                                    !/^\\d{1,2}:\\d{2}$/.test(c) && !/\\d+天前|\\d+小时前|刚刚|\\d+月\\d+日/.test(c)) {
                                    title = c;
                                }
                            }
                        }

                        // Author: span[class*="author"], a[class*="nickname"], or @ line
                        let author = '';
                        const authorEl = el.querySelector('span[class*="author"], a[class*="nickname"], span[class*="name"], [class*="nickname"]');
                        if (authorEl) {
                            author = (authorEl.innerText || '').trim();
                        }
                        if (!author) {
                            for (const l of lines) {
                                const c = l.trim();
                                if (c.startsWith('@')) { author = c.replace(/^@/, ''); break; }
                            }
                        }

                        // Likes: span containing numbers + "赞" or standalone number
                        let likeCount = 0;
                        const likeEl = el.querySelector('span[class*="like"], span[class*="count"], [class*="likes"], [class*="like"]');
                        if (likeEl) {
                            const t = (likeEl.innerText || '').trim();
                            if (t) {
                                const n = parseFloat(t.replace(/[万w赞]/g, ''));
                                if (n > 0) {
                                    likeCount = (t.includes('万') || t.toLowerCase().includes('w'))
                                        ? Math.round(n * 10000) : Math.round(n);
                                }
                            }
                        }
                        if (likeCount === 0) {
                            for (const l of lines) {
                                const cleaned = l.trim().replace(/赞/g, '').trim();
                                const n = parseFloat(cleaned.replace(/[万w]/g, ''));
                                if (n > 0) {
                                    likeCount = (cleaned.includes('万') || cleaned.toLowerCase().includes('w'))
                                        ? Math.round(n * 10000) : Math.round(n);
                                    break;
                                }
                            }
                        }

                        // Publish time
                        let timeText = '';
                        for (const l of lines) {
                            if (/\\d+天前|\\d+小时前|\\d+分钟前|昨天|前天|刚刚|\\d+月\\d+日/.test(l.trim())) {
                                timeText = l.trim(); break;
                            }
                        }

                        results.push({
                            note_id: noteId,
                            url: 'https://www.xiaohongshu.com/explore/' + noteId,
                            title, author_name: author,
                            author_id: '', follower_count: 0,
                            like_count: likeCount, comment_count: 0,
                            share_count: 0, play_count: 0,
                            duration_sec: 0, time_text: timeText,
                            publish_time: null, tags: [],
                        });
                    });
                    return results;
                }
            """)

            for c in (extracted or []):
                vid = c.get("note_id", "")
                if vid and vid not in self._seen_ids:
                    # Parse relative time
                    tt = c.get("time_text", "")
                    if tt:
                        try:
                            now = datetime.now()
                            m = re.search(r'(\d+)\s*天前', tt)
                            if m: c["publish_time"] = now - timedelta(days=int(m.group(1)))
                            m = re.search(r'(\d+)\s*小时前', tt)
                            if m: c["publish_time"] = now - timedelta(hours=int(m.group(1)))
                            m = re.search(r'(\d+)\s*分钟前', tt)
                            if m: c["publish_time"] = now - timedelta(minutes=int(m.group(1)))
                            if "昨天" in tt: c["publish_time"] = now - timedelta(days=1)
                            if "刚刚" in tt or "刚才" in tt: c["publish_time"] = now
                        except Exception: pass
                    cards.append(c)
                    self._seen_ids.add(vid)

            if cards:
                logger.info(f"  [DOM] 提取 {len(cards)} 条")
            elif self.debug:
                logger.debug("  [DOM] 未提取到卡片")

        except Exception as e:
            logger.warning(f"  DOM 提取异常: {e}")

        return cards

    # ═══════════════════════════════════════════════════════════════
    # Debug Utilities
    # ═══════════════════════════════════════════════════════════════

    def _screenshot(self, label: str):
        if not self.debug or not self._page: return
        self._screenshot_seq += 1
        d = Path("data/debug"); d.mkdir(parents=True, exist_ok=True)
        try: self._page.screenshot(path=str(d / f"xhs_{self._screenshot_seq:03d}_{label}.png"))
        except Exception: pass

    def _save_page_html(self) -> None:
        """Debug: save current page HTML to data/debug/page.html."""
        if not self.debug or not self._page: return
        try:
            d = Path("data/debug"); d.mkdir(parents=True, exist_ok=True)
            html = self._page.content()
            (d / "page.html").write_text(html, encoding="utf-8")
            logger.debug(f"  页面HTML已保存: {d / 'page.html'} ({len(html)} 字符)")
        except Exception as e:
            logger.debug(f"  保存HTML失败: {e}")

    # ═══════════════════════════════════════════════════════════════
    # Human Behavior
    # ═══════════════════════════════════════════════════════════════

    def _human_delay(self, min_s=0.3, max_s=1.5):
        time.sleep(random.uniform(min_s, max_s))

    def _random_scroll(self):
        distance = max(150, min(900, int(random.gauss(450, 200))))
        self._page.evaluate(f"""
            const d={distance}; const t=document.elementFromPoint(200,600)||document.body;
            t.dispatchEvent(new TouchEvent('touchstart',{{touches:[new Touch({{identifier:0,target:t,clientX:200,clientY:600}})],bubbles:true}}));
            for(let i=1;i<=15;i++){{const y=600-d*Math.pow(i/15,2.5);
                setTimeout(()=>t.dispatchEvent(new TouchEvent('touchmove',{{touches:[new Touch({{identifier:0,target:t,clientX:200,clientY:y}})],bubbles:true}})),i*8)}}
            setTimeout(()=>t.dispatchEvent(new TouchEvent('touchend',{{touches:[],bubbles:true}})),128)
        """)
        self._human_delay(0.2, 0.5)

    def _dump_page_state(self) -> dict:
        if not self._page: return {}
        try:
            return self._page.evaluate("""
                () => ({url:location.href, title:document.title,
                        body:(document.body?.innerText||'').slice(0,500),
                        notes:document.querySelectorAll('a[href*=\"/explore/\"]').length,
                        hasInitState:!!window.__INITIAL_STATE__})""")
        except Exception: return {}

    def _check_page_ok(self) -> tuple[bool, str]:
        try:
            s = self._dump_page_state()
            if "/login" in s.get("url",""): return False, "跳转登录页"
            body = s.get("body","")
            for kw in ["页面不见了","出错了","访问异常","请求过于频繁"]:
                if kw in body: return False, f"错误: '{kw}'"
            for kw in ["验证码","滑块验证","安全校验","不是机器人"]:
                if kw in body: return False, f"验证码: '{kw}'"
            has_notes = s.get("notes",0) > 0
            has_state = s.get("hasInitState", False)
            if not has_notes and not has_state and len(body) < 150:
                return False, "页面无内容"
            return True, f"OK (notes={s.get('notes',0)}, INITIAL_STATE={'有' if has_state else '无'})"
        except Exception as e: return False, str(e)

    def _wait_for_content(self, timeout_s=20) -> bool:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                if self._page.evaluate(
                    """()=>document.querySelectorAll('a[href*=\"/explore/\"]').length>0||!!window.__INITIAL_STATE__"""
                ):
                    return True
            except Exception: pass
            time.sleep(1)
        return False

    # ═══════════════════════════════════════════════════════════════
    # CSV
    # ═══════════════════════════════════════════════════════════════

    def _to_csv_row(self, card: dict) -> dict:
        pub = card.get("publish_time")
        return {
            "source_platform": "xiaohongshu",
            "video_id": card.get("note_id") or card.get("video_id",""),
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

    # ═══════════════════════════════════════════════════════════════
    # Abstract
    # ═══════════════════════════════════════════════════════════════

    def get_video_info(self, video_url: str) -> dict:
        raise NotImplementedError

    # ═══════════════════════════════════════════════════════════════
    # Main Search
    # ═══════════════════════════════════════════════════════════════

    def search(
        self, keyword: str, days: int = 7, max_results: int = 50,
        output_csv: str = "data/crawler/xhs_results.csv",
    ) -> list[dict]:
        logger.info("=" * 55)
        logger.info(f"小红书爬虫启动 (headless={self.headless}, debug={self.debug})")
        logger.info(f"  关键词: '{keyword}', 目标: {max_results}条, 最低赞: {self.min_likes}")
        logger.info("=" * 55)

        csv_path = Path(output_csv); csv_path.parent.mkdir(parents=True, exist_ok=True)
        existing_hashes = load_existing_ids(csv_path)
        self._seen_ids = set()

        self._connect_browser()
        results: list[dict] = []
        page_loaded = False

        try:
            # ── Navigate ──
            for url_template in SEARCH_URLS:
                target_url = url_template.format(keyword=keyword)
                logger.info(f"访问: {target_url[:80]}...")
                try: self._page.goto(target_url, wait_until="domcontentloaded", timeout=PAGE_TIMEOUT)
                except Exception: logger.warning("加载超时，继续...")
                self._human_delay(3.0, 5.0)
                self._screenshot("after_load")

                # Debug: save page HTML
                self._save_page_html()

                ok, msg = self._check_page_ok()
                logger.info(f"  页面状态: {msg}")
                if ok and self._wait_for_content(15):
                    page_loaded = True; break
                if "验证码" in msg:
                    logger.warning(f"验证码！等待 {CAPTCHA_WAIT} 秒...")
                    time.sleep(CAPTCHA_WAIT)
                    if self._check_page_ok()[0]:
                        page_loaded = True; break

            if not page_loaded:
                logger.error("所有URL尝试失败")
                self._save_page_html()  # Final debug snapshot
                self.close(); return []

            # ── Initial extraction (API + INITIAL_STATE + DOM) ──
            logger.info("提取初始数据...")
            all_initial = (
                self._drain_intercepted() +
                self._extract_from_initial_state() +
                self._extract_from_dom()
            )
            if not all_initial:
                logger.warning("⚠ 初始提取为空 (API+SSR+DOM 均无数据)")
            else:
                # Debug: show sample card data
                sample = all_initial[0]
                logger.info(
                    f"  样本卡片: title='{str(sample.get('title',''))[:40]}' "
                    f"like={sample.get('like_count',0)} "
                    f"author={sample.get('author_name','')}"
                )
            for card in all_initial:
                if len(results) >= max_results: break
                md5 = url_md5(card["url"])
                if md5 in existing_hashes: continue
                if days > 0 and card.get("publish_time"):
                    if card["publish_time"] < datetime.now() - timedelta(days=days): continue
                if card.get("like_count", 0) < self.min_likes: continue
                record = self._to_csv_row(card); results.append(record); existing_hashes.add(md5)
                self._append_to_csv(record, csv_path)
            logger.info(f"初始提取 {len(results)} 条 (API+SSR+DOM)，开始浏览采集...")

            # ── Scroll loop ──
            round_num, no_new = 0, 0
            while len(results) < max_results:
                round_num += 1
                for _ in range(random.randint(SCROLL_MIN, SCROLL_MAX)):
                    self._random_scroll()
                    time.sleep(random.uniform(PAUSE_MIN, PAUSE_MAX))
                self._human_delay(1.0, 2.5)

                # Collect: API first, then INITIAL_STATE, then DOM
                current = (
                    self._drain_intercepted() +
                    self._extract_from_initial_state() +
                    self._extract_from_dom()
                )
                new = 0
                for card in current:
                    if len(results) >= max_results: break
                    if card.get("like_count", 0) < self.min_likes: continue
                    md5 = url_md5(card["url"])
                    if md5 in existing_hashes: continue
                    if days > 0 and card.get("publish_time"):
                        if card["publish_time"] < datetime.now() - timedelta(days=days): continue
                    record = self._to_csv_row(card); results.append(record); existing_hashes.add(md5)
                    new += 1; self._append_to_csv(record, csv_path)
                logger.info(f"  第{round_num}轮: +{new}条, 累计 {len(results)}/{max_results}")
                no_new = 0 if new > 0 else no_new + 1
                if no_new >= 3: logger.info("连续3轮无新数据，结束"); break
                if round_num % 3 == 0:
                    ok, msg = self._check_page_ok()
                    if not ok and "验证码" in msg:
                        logger.warning(f"验证码！等待 {CAPTCHA_WAIT} 秒..."); time.sleep(CAPTCHA_WAIT)
                self._human_delay(1.0, 3.0)

        except KeyboardInterrupt: logger.info("用户中断")
        except Exception as e: logger.error(f"采集异常: {e}\n{traceback.format_exc()}")
        finally:
            self._screenshot("final"); self.close()

        logger.info(f"采集完成: {len(results)} 条, 保存到 {csv_path}")
        return results


# ═══════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════

def main():
    p = argparse.ArgumentParser(description="小红书热门选题爬虫")
    p.add_argument("--keyword", "-k", required=True, help="搜索关键词")
    p.add_argument("--days", "-d", type=int, default=7, help="时间范围（天）")
    p.add_argument("--output", "-o", default="data/crawler/xhs_results.csv")
    p.add_argument("--max-results", "-n", type=int, default=50)
    p.add_argument("--min-likes", "-l", type=int, default=1000)
    p.add_argument("--port", "-p", type=int, default=9222, help="Chrome调试端口")
    p.add_argument("--headless", action="store_true", help="无头模式（需 --user-data-dir 或 --cookie）")
    p.add_argument("--user-data-dir", default=None, help="Chrome用户数据目录（无头模式登录态）")
    p.add_argument("--cookie", default="", help="Cookie字符串（无头模式登录态）")
    p.add_argument("--debug", action="store_true", help="调试模式（保存截图+API响应+HTML）")
    p.add_argument("--verbose", "-v", action="store_true")
    args = p.parse_args()

    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if args.verbose else "INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    crawler = XiaohongshuCrawler(
        remote_debugging_port=args.port, min_likes=args.min_likes,
        headless=args.headless, user_data_dir=args.user_data_dir,
        cookie_file=args.cookie if args.cookie else None, debug=args.debug,
    )
    crawler.search(keyword=args.keyword, days=args.days, max_results=args.max_results, output_csv=args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
