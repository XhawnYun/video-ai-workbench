"""诊断：测试 type=general 搜索页的 /general/search/single/ API"""
import sys, time, json, socket

# Check CDP
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(3)
if s.connect_ex(("127.0.0.1", 9222)) != 0:
    print("ERROR: Chrome CDP port 9222 not available!")
    print("Start Chrome with: & \"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe\" --remote-debugging-port=9222 --user-data-dir=\"C:\\temp\\chrome_dy\"")
    sys.exit(1)
s.close()

from playwright.sync_api import sync_playwright

PW = sync_playwright().start()
browser = PW.chromium.connect_over_cdp("http://127.0.0.1:9222")
print("Connected to Chrome via CDP")

if browser.contexts:
    context = browser.contexts[0]
else:
    context = browser.new_context()
page = context.new_page()
page.set_default_timeout(30000)

# Collect all API responses
api_calls = []
def on_response(resp):
    url = resp.url
    if "douyin.com/aweme" not in url:
        return
    try:
        ct = resp.headers.get("content-type", "")
        status = resp.status
        body_size = len(resp.body()) if resp.status == 200 else 0
        api_calls.append({"url": url[:200], "status": status, "content_type": ct[:80], "body_size": body_size})
        print(f"  [API] {status} size={body_size} ct={ct[:60]} url={url[:150]}")
    except Exception as e:
        api_calls.append({"url": url[:200], "status": resp.status, "error": str(e)[:100]})
        print(f"  [API] {resp.status} ERROR: {e} url={url[:150]}")

page.on("response", on_response)

# Navigate to type=general search
keyword = "AI工具"
from urllib.parse import quote
search_url = f"https://www.douyin.com/search/{quote(keyword)}?type=general"
print(f"\nNavigating to: {search_url}")
try:
    page.goto(search_url, wait_until="domcontentloaded", timeout=30000)
except Exception as e:
    print(f"Navigation timeout (expected): {e}")

print("\nWaiting 12 seconds for async API calls...")
time.sleep(12)

# Check what APIs were called
print(f"\n=== Summary: {len(api_calls)} API calls intercepted ===")
search_apis = [c for c in api_calls if "search" in c.get("url", "")]
general_apis = [c for c in api_calls if "general" in c.get("url", "")]
single_apis = [c for c in api_calls if "single" in c.get("url", "")]

print(f"Search APIs: {len(search_apis)}")
for c in search_apis:
    print(f"  {c}")
print(f"General search APIs: {len(general_apis)}")
for c in general_apis:
    print(f"  {c}")
print(f"'single' APIs: {len(single_apis)}")
for c in single_apis:
    print(f"  {c}")

# Try direct browser fetch to /general/search/single/
print("\n=== Testing direct browser fetch to /general/search/single/ ===")
api_url = "https://www.douyin.com/aweme/v1/web/general/search/single/"
params = {
    "device_platform": "webapp",
    "aid": "6383",
    "channel": "channel_pc_web",
    "search_channel": "aweme_general",
    "search_source": "normal_search",
    "keyword": keyword,
    "offset": "0",
    "count": "15",
    "cookie_enabled": "true",
    "browser_language": "zh-CN",
    "browser_platform": "Win32",
    "browser_name": "Chrome",
    "browser_online": "true",
    "engine_type": "search_result",
}
param_str = "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
full_url = f"{api_url}?{param_str}"
print(f"URL: {full_url[:200]}...")

try:
    result_json = page.evaluate(f"""
        async () => {{
            try {{
                const resp = await fetch('{full_url}', {{
                    method: 'GET',
                    credentials: 'include',
                    referrer: 'https://www.douyin.com/search/{quote(keyword)}?type=general',
                }});
                const text = await resp.text();
                return JSON.stringify({{status: resp.status, size: text.length, preview: text.slice(0, 500)}});
            }} catch(e) {{
                return JSON.stringify({{error: e.message}});
            }}
        }}
    """)
    result = json.loads(result_json)
    print(f"Result: {json.dumps(result, ensure_ascii=False, indent=2)[:2000]}")
except Exception as e:
    print(f"ERROR: {e}")

page.close()
browser.close()
PW.stop()
print("\nDone.")
