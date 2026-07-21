"""
快速验证 Chrome CDP 连接 + 页面加载状态（不实际爬取数据）。

用法：
  python test_live_connection.py xiaohongshu
  python test_live_connection.py douyin
  python test_live_connection.py both
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from loguru import logger

logger.remove()
logger.add(sys.stderr, level="DEBUG",
           format="<green>{time:HH:mm:ss}</green> | <level>{message}</level>",
           colorize=True)

CAPTCHA_WAIT = 90


def _handle_captcha(crawler, msg: str):
    """检测到验证码时等待用户手动处理。"""
    logger.warning("=" * 50)
    logger.warning(f"检测到验证码: {msg}")
    logger.warning(f"请在 Chrome 窗口中手动完成验证，等待 {CAPTCHA_WAIT} 秒...")
    logger.warning("=" * 50)
    crawler._screenshot("captcha_detected")
    time.sleep(CAPTCHA_WAIT)
    ok, msg2 = crawler._check_page_ok()
    if ok:
        logger.info("验证码已解除！")
        return True
    logger.error(f"验证码仍未解除: {msg2}")
    return False


def test_xhs():
    from src.crawler.xiaohongshu import XiaohongshuCrawler

    logger.info("=" * 50)
    logger.info("测试小红书爬虫 — 连接 & 页面加载")
    logger.info("=" * 50)

    crawler = XiaohongshuCrawler(min_likes=0, debug=True)
    crawler._connect_browser()

    try:
        url = "https://www.xiaohongshu.com/search_result?keyword=测试&source=web_search_result_notes"
        logger.info(f"打开: {url}")
        crawler._page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        crawler._human_delay(3, 5)

        crawler._screenshot("connection_test")

        has_content = crawler._wait_for_content(timeout_s=15)
        ok, msg = crawler._check_page_ok()
        state = crawler._dump_page_state()

        logger.info(f"  页面状态: {msg}")
        logger.info(f"  内容加载: {'OK' if has_content else '失败'}")
        logger.info(f"  URL: {state.get('url', 'N/A')}")
        logger.info(f"  标题: {state.get('title', 'N/A')}")
        logger.info(f"  笔记链接数: {state.get('noteElements', 0)}")
        logger.info(f"  INITIAL_STATE: {state.get('hasInitialState', False)}")

        if not ok and "验证码" in msg:
            if _handle_captcha(crawler, msg):
                has_content = crawler._wait_for_content(timeout_s=10)
                ok, msg = crawler._check_page_ok()

        if ok and has_content:
            logger.info("[SUCCESS] 小红书页面加载正常，反检测生效！")
        else:
            state2 = crawler._dump_page_state()
            logger.error(f"[FAILED] 页面加载异常: {msg}")
            logger.error(f"  当前标题: {state2.get('title', 'N/A')}")
            logger.error(f"  当前URL: {state2.get('url', 'N/A')}")
            logger.error(f"  截图: data/debug/xhs_001_connection_test.png")
    finally:
        crawler.close()


def test_douyin():
    from src.crawler.douyin import DouyinCrawler, SEARCH_URLS

    logger.info("=" * 50)
    logger.info("测试抖音爬虫 — 连接 & 页面加载")
    logger.info("=" * 50)

    crawler = DouyinCrawler(min_likes=0, debug=True)

    cdp_ok = crawler._is_cdp_available()
    if not cdp_ok:
        logger.error("Chrome 调试端口 9222 不可用！")
        logger.error("")
        logger.error("请先在 PowerShell 中启动 Chrome 调试模式：")
        logger.error('  & "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" \\')
        logger.error('    --remote-debugging-port=9222 \\')
        logger.error('    --user-data-dir="C:\\temp\\chrome_dy"')
        logger.error("")
        logger.error("然后在 Chrome 中打开 https://www.douyin.com 并登录（扫码）")
        logger.error("登录成功后保持 Chrome 运行，再执行本脚本。")
        return

    crawler._connect_browser()

    try:
        url = SEARCH_URLS[0].format(keyword="热门")
        logger.info(f"打开: {url}")
        crawler._page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        crawler._human_delay(3, 5)

        crawler._screenshot("connection_test")

        has_content = crawler._wait_for_content(timeout_s=15)
        ok, msg = crawler._check_page_ok()
        state = crawler._dump_page_state()

        logger.info(f"  页面状态: {msg}")
        logger.info(f"  内容加载: {'OK' if has_content else '失败'}")
        logger.info(f"  URL: {state.get('url', 'N/A')}")
        logger.info(f"  标题: {state.get('title', 'N/A')}")
        logger.info(f"  视频链接数: {state.get('videoElements', 0)}")
        logger.info(f"  INITIAL_STATE: {state.get('hasInitialState', False)}")
        logger.info(f"  RENDER_DATA: {state.get('hasRenderData', False)}")

        if not ok and "验证码" in msg:
            if _handle_captcha(crawler, msg):
                has_content = crawler._wait_for_content(timeout_s=10)
                ok, msg = crawler._check_page_ok()

        if ok and has_content:
            logger.info("[SUCCESS] 抖音页面加载正常，反检测生效！")
        else:
            state2 = crawler._dump_page_state()
            logger.error(f"[FAILED] 页面加载异常: {msg}")
            logger.error(f"  当前标题: {state2.get('title', 'N/A')}")
            logger.error(f"  当前URL: {state2.get('url', 'N/A')}")
            logger.error(f"  截图: data/debug/dy_001_connection_test.png")
    finally:
        crawler.close()


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "both"

    if target in ("xiaohongshu", "xhs", "both"):
        test_xhs()

    print()

    if target in ("douyin", "dy", "both"):
        test_douyin()
