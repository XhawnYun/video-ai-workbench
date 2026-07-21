"""快速验证 API fetch 机制"""
from playwright.sync_api import sync_playwright
import json, time
from urllib.parse import quote

PW = sync_playwright().start()
browser = PW.chromium.connect_over_cdp('http://127.0.0.1:9222')
ctx = browser.contexts[0] if browser.contexts else browser.new_context()
page = ctx.new_page()
page.set_default_timeout(15000)

keyword = 'AI工具'
page.goto(f'https://www.douyin.com/search/{quote(keyword)}?type=general',
          wait_until='domcontentloaded', timeout=20000)
time.sleep(3)

params = {
    "device_platform": "webapp", "aid": "6383", "channel": "channel_pc_web",
    "search_channel": "aweme_general", "search_source": "normal_search",
    "keyword": keyword, "offset": "0", "count": "5",
    "cookie_enabled": "true", "browser_language": "zh-CN",
    "browser_platform": "Win32", "browser_name": "Chrome",
    "browser_online": "true", "engine_type": "search_result",
}
ref = f"https://www.douyin.com/search/{quote(keyword)}?type=general"

js = """
async () => {
    const LOG = [];
    try {
        let msToken = '';
        try { msToken = localStorage.getItem('xmst') || ''; } catch(e) {}
        if (!msToken) {
            const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
            let r = '';
            for (let i = 0; i < 107; i++) r += chars.charAt(Math.floor(Math.random() * chars.length));
            msToken = r;
        }
        LOG.push('msToken');
        const baseUrl = 'https://www.douyin.com/aweme/v1/web/general/search/single/';
        const params = PARAMS_PLACEHOLDER;
        params.msToken = msToken;
        const qs = Object.entries(params).map(([k,v]) => encodeURIComponent(k)+'='+encodeURIComponent(String(v))).join('&');
        LOG.push('url');
        const resp = await fetch(baseUrl + '?' + qs, {
            method:'GET', credentials:'include',
            referrer: REF_PLACEHOLDER,
            headers: {'Accept':'application/json','Referer': REF_PLACEHOLDER}
        });
        LOG.push('fetch_'+resp.status);
        const text = await resp.text();
        LOG.push('body_'+text.length);
        const data = JSON.parse(text);
        LOG.push('status_code_'+data.status_code);
        LOG.push('data_len_'+(data.data?data.data.length:0));
        const titles = (data.data||[]).slice(0,3).map(d => d.aweme_info?.desc?.slice(0,40)||'N/A');
        return JSON.stringify({ok:true, log:LOG, titles: titles});
    } catch(e) {
        return JSON.stringify({ok:false, error: e.message||e.toString(), log:LOG});
    }
}
"""
js = js.replace('PARAMS_PLACEHOLDER', json.dumps(params))
js = js.replace('REF_PLACEHOLDER', json.dumps(ref))

print('执行JS fetch...')
result_json = page.evaluate(js)
result = json.loads(result_json)
print(json.dumps(result, ensure_ascii=False, indent=2))

page.close()
browser.close()
PW.stop()
print('验证完成')
