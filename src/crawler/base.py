"""
爬虫基类 — 反检测、限速、重试、Cookie、浏览器生命周期管理。

CDP优先策略：
  1. 如果 CDP 可用 → 连接已有 Chrome（保留登录态）
  2. CDP 不可用 + headless=True + (user_data_dir 或 cookie_file) → 启动独立 Chromium
  3. CDP 不可用 + headless=True + 无登录态 → 报错退出
  4. CDP 不可用 + headless=False → 报错退出（提示启动 CDP Chrome）
"""

import hashlib
import json
import random
import socket
import sys
import time
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from src.config import get_config

# ── Playwright lazy import ──────────────────────────────────────
try:
    from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False
    sync_playwright = None  # type: ignore
    Browser = None  # type: ignore
    BrowserContext = None  # type: ignore
    Page = None  # type: ignore


class BaseCrawler(ABC):
    """所有平台爬虫的抽象基类。"""

    def __init__(
        self,
        platform: str,
        remote_debugging_port: int = 9222,
        headless: bool = False,
        user_data_dir: Optional[str] = None,
        cookie_file: Optional[str] = None,
        config: Any = None,
    ):
        self.platform = platform
        self._port = remote_debugging_port
        self.headless = headless
        self.user_data_dir = user_data_dir
        self.cookie_file = cookie_file
        self._cdp_endpoint = f"http://127.0.0.1:{remote_debugging_port}"

        self.cfg = config or get_config()
        self.anti = self.cfg.crawler.anti_detect
        self.request_interval: float = 3.0
        self.max_retries: int = 3
        self.retry_backoff: float = 10.0
        self._last_request_time: float = 0.0
        self._cookie_str: str = ""

        # Playwright handles — set by _connect_browser()
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None

    # ═══════════════════════════════════════════════════════════════
    # Browser Lifecycle (CDP-first)
    # ═══════════════════════════════════════════════════════════════

    def _connect_browser(self) -> None:
        """连接浏览器 — CDP优先，回退到独立Chromium。

        Raises:
            SystemExit: 无法连接且无可用回退方案时。
        """
        if not HAS_PLAYWRIGHT:
            sys.exit("请安装 Playwright: pip install playwright && playwright install chromium")

        self._pw = sync_playwright().start()

        # ── 策略1: CDP 连接已有 Chrome ──
        cdp_ok = self._is_cdp_available()
        logger.info(f"[{self.platform}] CDP检测: 端口{self._port}={'可用' if cdp_ok else '不可用'}")
        if cdp_ok:
            try:
                self._browser = self._pw.chromium.connect_over_cdp(
                    self._cdp_endpoint, timeout=30_000,
                )
                logger.info(f"[{self.platform}] CDP 已连接 (端口 {self._port})")
                self._context = (
                    self._browser.contexts[0]
                    if self._browser.contexts
                    else self._browser.new_context()
                )
                pages = self._context.pages
                self._page = pages[0] if pages else self._context.new_page()
                self._page.set_default_timeout(45_000)
                logger.info(f"[{self.platform}] 浏览器就绪 — CDP模式")
                return
            except Exception as e:
                logger.warning(f"[{self.platform}] CDP连接失败: {e}")

        # ── 策略2: 独立 Chromium ──
        if not self.headless:
            logger.error("=" * 55)
            logger.error(f"[{self.platform}] 无法连接Chrome调试端口！")
            logger.error("")
            logger.error("方案1: 用调试模式启动Chrome:")
            logger.error(f'  chrome --remote-debugging-port={self._port}')
            logger.error("")
            logger.error("方案2: 使用无头模式:")
            logger.error(f"  python -m src.crawler.{self.platform} --headless --user-data-dir <path>")
            logger.error("=" * 55)
            sys.exit(1)

        # headless=True — 检查登录态
        if not self.user_data_dir and not self.cookie_file:
            logger.error("=" * 55)
            logger.error(f"[{self.platform}] 无头模式需要登录态！")
            logger.error("")
            logger.error("请提供以下之一:")
            logger.error("  --user-data-dir <Chrome用户数据目录>")
            logger.error("  --cookie <Cookie字符串>")
            logger.error("")
            logger.error("或先用调试模式启动Chrome手动登录:")
            logger.error(f'  chrome --remote-debugging-port={self._port} --user-data-dir=C:\\temp\\chrome_{self.platform}')
            logger.error("=" * 55)
            sys.exit(1)

        # 启动独立 Chromium
        logger.info(f"[{self.platform}] 启动独立Chromium (headless={self.headless})")
        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox", "--disable-setuid-sandbox",
            "--disable-infobars", "--disable-dev-shm-usage",
            "--disable-gpu", "--disable-extensions",
            f"--window-size=390,844",
        ]

        launch_kwargs: dict = {"headless": self.headless, "args": launch_args}
        if self.user_data_dir:
            Path(self.user_data_dir).mkdir(parents=True, exist_ok=True)
            launch_args.append(f"--user-data-dir={self.user_data_dir}")
            # user_data_dir 通常包含登录态，不需要 headless 也能工作
            # 但用户明确要求 headless 时保持 headless

        self._browser = self._pw.chromium.launch(**launch_kwargs)

        self._context = self._browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=3, is_mobile=True, has_touch=True,
            locale="zh-CN", timezone_id="Asia/Shanghai",
            user_agent=(
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/17.4.1 Mobile/15E148 Safari/604.1"
            ),
        )

        # 如果提供了 cookie_file，加载 Cookie
        if self.cookie_file:
            self._load_cookies_from_file(self.cookie_file)

        self._page = self._context.new_page()
        self._page.set_default_timeout(45_000)
        logger.info(f"[{self.platform}] 浏览器就绪 — 独立Chromium模式")

    def _is_cdp_available(self) -> bool:
        """检测 CDP 端口是否可用。重试 2 次，每次超时 2 秒。"""
        for attempt in (1, 2):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2)
            try:
                if s.connect_ex(("127.0.0.1", self._port)) == 0:
                    return True
            except Exception:
                pass
            finally:
                try: s.close()
                except Exception: pass
            if attempt == 1:
                time.sleep(0.5)  # brief pause before retry
        return False

    def _load_cookies_from_file(self, path: str) -> None:
        """从 JSON 文件加载 Cookie 到当前 context。"""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            cookies = data if isinstance(data, list) else data.get("cookies", [])
            if cookies:
                self._context.add_cookies(cookies)
                logger.info(f"[{self.platform}] 已加载 {len(cookies)} 条Cookie")
        except Exception as e:
            logger.warning(f"[{self.platform}] Cookie加载失败: {e}")

    def close(self) -> None:
        """关闭浏览器连接。"""
        for obj in [self._page, self._context]:
            if obj:
                try: obj.close()
                except Exception: pass
        if self._browser and not self._is_cdp_available():
            # 独立模式 — 关闭浏览器
            try: self._browser.close()
            except Exception: pass
        if self._pw:
            try: self._pw.stop()
            except Exception: pass
        self._page = self._context = self._browser = None
        self._pw = None
        logger.debug(f"[{self.platform}] 浏览器已关闭")

    # ═══════════════════════════════════════════════════════════════
    # Common utilities
    # ═══════════════════════════════════════════════════════════════

    def set_cookie(self, cookie_str: str) -> None:
        self._cookie_str = cookie_str
        logger.info(f"[{self.platform}] Cookie已更新")

    def get_cookie(self) -> str:
        return self._cookie_str

    def _rate_limit(self) -> None:
        elapsed = time.time() - self._last_request_time
        if elapsed < self.request_interval:
            jitter = random.uniform(0, self.request_interval * 0.5)
            time.sleep(self.request_interval - elapsed + jitter)
        self._last_request_time = time.time()

    def _retry_sleep(self, attempt: int) -> None:
        wait = self.retry_backoff * (2 ** (attempt - 1))
        time.sleep(wait + random.uniform(0, wait * 0.3))

    def _random_ua(self) -> str:
        ua_list = self.anti.get("user_agents", [
            "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
        ])
        return random.choice(ua_list)

    def _get_proxy(self) -> Optional[dict]:
        proxy_url = self.anti.get("proxy")
        return {"server": proxy_url} if proxy_url else None

    @staticmethod
    def url_hash(url: str) -> str:
        return hashlib.md5(url.encode()).hexdigest()

    @staticmethod
    def make_discovery_dict(
        platform: str, video_id: str, video_url: str,
        title: str = "", author_id: str = "", author_name: str = "",
        follower_count: int = 0, like_count: int = 0,
        comment_count: int = 0, share_count: int = 0,
        play_count: int = 0, duration_sec: float = 0.0,
        publish_time: Optional[datetime] = None,
        tags: Optional[list] = None,
    ) -> dict:
        return {
            "source_platform": platform, "video_id": str(video_id),
            "video_url": video_url, "title": title,
            "author_id": str(author_id), "author_name": author_name,
            "follower_count": follower_count, "like_count": like_count,
            "comment_count": comment_count, "share_count": share_count,
            "play_count": play_count, "duration_sec": duration_sec,
            "publish_time": publish_time, "tags": tags or [],
            "crawled_at": datetime.now(),
            "md5_hash": BaseCrawler.url_hash(video_url),
            "downloaded": 0, "local_path": "",
        }

    # ── 抽象方法 ────────────────────────────────────────────────

    @abstractmethod
    def search(self, keyword: str, days: int = 7, max_results: int = 50) -> list[dict]:
        ...

    @abstractmethod
    def get_video_info(self, video_url: str) -> dict:
        ...
