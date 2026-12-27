# -*- coding: utf-8 -*-
"""
夸克网盘自动下载 (Selenium + Edge)
打开每条分享链接 -> 自动点下载按钮 -> 等下载完成
自动点击失败时进入"手动辅助": 窗口保持打开, 你点一下下载, 脚本监测到新文件即算成功

用法:
  python quark_browser_dl.py links.txt                 # 每行一条 https://pan.quark.cn/s/xxx
  python quark_browser_dl.py --from-state aac_state.json --out-dir 网盘下载
  python quark_browser_dl.py --inspect <url>           # 只打开页面打印元素诊断, 不下载
"""
import glob
import json
import os
import sys
import time
import traceback
from datetime import datetime

# 本地回环不走代理(容器/公司代理环境下 chromedriver<->browser 本地通信会被劫持)
proxy = os.environ.get("NO_PROXY", "")
if "127.0.0.1" not in proxy:
    os.environ["NO_PROXY"] = (proxy + "," if proxy else "") + "127.0.0.1,localhost"
    os.environ["no_proxy"] = os.environ["NO_PROXY"]

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.support.ui import WebDriverWait

# 代码在 程序/, 浏览器档案在 数据/, 下载产物在项目根目录。
APP_DIR = os.path.dirname(os.path.abspath(__file__))        # 程序/
ROOT_DIR = os.path.dirname(APP_DIR)                          # 项目根
if getattr(sys, "frozen", False):
    ROOT_DIR = os.environ.get("MUSICDL_ROOT") or os.path.dirname(os.path.abspath(sys.executable))
DATA_DIR = os.path.join(ROOT_DIR, "数据")
PROFILE_DIR = os.path.join(DATA_DIR, "浏览器档案")
DEFAULT_OUT = os.path.join(ROOT_DIR, "音乐下载", "网盘下载")

# 页面元素候选选择器(夸克分享页是 antd 表格, 站点改版时按优先级试)
SEL_FILE_ITEM = [
    ".ant-table-row", "[class*='share-file-item']", "tr[class*='row']",
]
SEL_ROW_DOWNLOAD = [
    "[title='下载']", ".hoitem-down", "[class*='btn-download']",
    "[class*='icon-download']", "i[class*='download']", "[aria-label='下载']",
]
SEL_CHECKBOX = [
    ".ant-table-selection-column input[type='checkbox']", "[class*='checkbox'] input",
    "input[type='checkbox']", "[class*='Checkbox']",
]
# 工具栏"下载"按钮(实测: antd 分享页上是 span.share-download-text, 父级不是 button)
SEL_TOOLBAR_DL_XPATH = ("//span[contains(@class,'share-download-text')]"
                        "|//button[.//span[normalize-space(text())='下载']]"
                        "|//a[.//span[normalize-space(text())='下载']]")


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def debug_port_up(port=9222):
    """用户是否已用 --remote-debugging-port 打开了 Edge(可接管其登录态)"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",
                                    timeout=3) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        return None


def make_driver_attach(port=9222):
    """接管已经打开的 Edge(复用其夸克登录态, 不需要再登录一次)"""
    opts = EdgeOptions()
    opts.add_experimental_option("debuggerAddress", f"127.0.0.1:{port}")
    return webdriver.Edge(options=opts)


def make_driver(out_dir, headless=False):
    opts = EdgeOptions()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument("--no-first-run")
    opts.add_argument("--disable-features=msEdgeSidebarV2")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("prefs", {
        "download.default_directory": os.path.abspath(out_dir),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": False,
        "profile.default_content_settings.popups": 0,
    })
    return webdriver.Edge(options=opts)


def find_first(driver, selectors, timeout=8, visible_only=True):
    """按优先级试一组选择器, 返回第一个命中的元素(可能为 None)"""
    end = time.time() + timeout
    while time.time() < end:
        for sel in selectors:
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                for el in els:
                    if not visible_only or el.is_displayed():
                        return el
            except Exception:
                pass
        time.sleep(0.5)
    return None


def wait_file_list(driver, timeout=20):
    item = find_first(driver, SEL_FILE_ITEM, timeout)
    if item:
        return True
    # 兜底: 页面正文出现 .flac/.mp3 即认为列表已渲染
    end = time.time() + 5
    while time.time() < end:
        try:
            if driver.find_element(By.XPATH,
                                   "//*[contains(text(),'.flac') or contains(text(),'.mp3')]"):
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def need_login(driver):
    """页面是否处于未登录状态(顶部有'登录账号'类按钮)"""
    try:
        els = driver.find_elements(
            By.XPATH, "//button[contains(., '登录')] | //a[contains(@class,'login')] "
                      "| //*[@class and contains(@class,'btn-login')]")
        for el in els:
            if not el.is_displayed():
                continue
            txt = el.text or ""
            cls = el.get_attribute("class") or ""
            if "APP" in txt or "客户端" in txt:
                continue
            if "login" in cls or "登录" in txt:
                return True
    except Exception:
        pass
    return False


def wait_manual_login(driver, max_wait=240):
    log(">>> 检测到未登录。请在弹出的浏览器窗口里登录夸克账号(最长等 4 分钟)…")
    end = time.time() + max_wait
    while time.time() < end:
        if not need_login(driver):
            log("登录成功, 继续自动下载。")
            time.sleep(2)
            driver.refresh()
            time.sleep(3)
            return True
        time.sleep(2)
    return False


def _stable(f, wait=1.5):
    """文件大小不再变化即认为下载完成"""
    try:
        s1 = os.path.getsize(f)
        time.sleep(wait)
        return os.path.getsize(f) == s1 and s1 > 0
    except Exception:
        return False


def clicked_download_started(driver, out_dir, before, timeout=180,
                              watch_dir=None, watch_before=None):
    """监测下载目录出现新完成的文件; watch_dir 里出现的新文件会被移入 out_dir

    重复下载时浏览器可能直接覆盖同名旧文件, 所以除了「新出现的文件」,
    也要认「本次被改写过的旧文件」(mtime 变新), 否则会白白等到超时。
    """
    import shutil
    watch_before = watch_before or set()
    since = time.time()
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(1)
        # 弹窗拦截: "需要客户端" / "要求登录"
        try:
            for d in driver.find_elements(By.CSS_SELECTOR, "[class*='dialog'],[role='dialog']"):
                txt = (d.text or "")
                if d.is_displayed():
                    if "客户端" in txt or "PC端" in txt:
                        return None, "needs_client"
                    if ("登录" in txt or "扫码" in txt) and "文件" not in txt:
                        return None, "need_login"
        except Exception:
            pass
        done = [f for f in glob.glob(os.path.join(out_dir, "*"))
                if os.path.isfile(f) and not f.endswith((".crdownload", ".tmp"))
                and os.path.getsize(f) > 10000
                and (f not in before or os.path.getmtime(f) >= since)]
        if not done and watch_dir:
            # 接管模式: 文件落到浏览器默认下载目录, 稳定后移入输出目录
            for f in glob.glob(os.path.join(watch_dir, "*")):
                if (os.path.isfile(f) and not f.endswith((".crdownload", ".tmp"))
                        and os.path.getsize(f) > 10000 and _stable(f)
                        and (f not in watch_before
                             or os.path.getmtime(f) >= since)):
                    dst = os.path.join(out_dir, os.path.basename(f))
                    try:
                        if os.path.exists(dst):
                            # 重复下载: 同名旧文件直接覆盖, 免得堆出 "xxx (1).mp3"
                            os.replace(f, dst)
                            log(f"  已覆盖: {os.path.basename(dst)}")
                        else:
                            shutil.move(f, dst)
                            log(f"  已移入: {os.path.basename(dst)}")
                    except Exception as e:
                        log(f"  移动失败: {e}")
                        dst = f
                    done.append(dst)
        if done:
            return done, "ok"
    return None, "timeout"


def safe_click(driver, el):
    """普通点击被浮层遮挡时用 JS 点击兜底"""
    try:
        el.click()
    except Exception:
        driver.execute_script("arguments[0].click()", el)


def login_modal_up(driver):
    """未登录时分享页会自动弹 antd Modal, 挡住一切点击"""
    try:
        m = driver.find_element(By.CSS_SELECTOR, ".ant-modal-wrap[role='dialog']")
        return m.is_displayed()
    except Exception:
        return False


def download_one(driver, url, out_dir, watch_dir=None):
    os.makedirs(out_dir, exist_ok=True)
    before = set(glob.glob(os.path.join(out_dir, "*")))
    watch_before = set(glob.glob(os.path.join(watch_dir, "*"))) if watch_dir else set()
    log(f"打开: {url}")
    driver.get(url)
    if not wait_file_list(driver, 25):
        return False, "页面未加载出文件列表(可能链接失效)"
    time.sleep(1.5)
    if need_login(driver) or login_modal_up(driver):
        if not wait_manual_login(driver):
            return False, "等待登录超时"
        if not wait_file_list(driver, 20):
            return False, "登录后页面未加载出文件列表"

    # 显示文件名供核对
    try:
        names = driver.find_elements(
            By.XPATH, "//*[contains(text(),'.flac') or contains(text(),'.mp3') or contains(text(),'.wav')]")
        for n in names[:3]:
            if n.is_displayed():
                log(f"  文件: {n.text.strip()[:80]}")
                break
    except Exception:
        pass

    def _click_actions():
        """方案A: hover行 -> 点行内下载icon; 方案B: 勾选+工具栏下载按钮。返回 (files, how)"""
        item = find_first(driver, SEL_FILE_ITEM, 5)
        if item:
            try:
                ActionChains(driver).move_to_element(item).perform()
                time.sleep(1.5)
                btn = find_first(driver, SEL_ROW_DOWNLOAD, 4)
                if btn:
                    safe_click(driver, btn)
                    log("  已点击行内下载按钮")
                    files, how = clicked_download_started(driver, out_dir, before, timeout=25,
                                              watch_dir=watch_dir,
                                              watch_before=watch_before)
                    if files:
                        return files, how
                    log(f"  行内下载未出文件({how})")
                    if how in ("needs_client", "need_login"):
                        _close_dialog(driver)
                        if how == "needs_client":
                            return None, how
                else:
                    log("  行内没找到下载按钮(hover 后)")
            except Exception as e:
                log(f"  行内下载按钮点击失败: {e}")
        try:
            # 文件可能默认已勾选; 若没有则勾上
            cbs = driver.find_elements(By.CSS_SELECTOR,
                                       ".ant-table-row input[type='checkbox']")
            if cbs and not cbs[0].is_selected():
                cbs[0].click()
                time.sleep(1)
            btns = driver.find_elements(By.XPATH, SEL_TOOLBAR_DL_XPATH)
            for b in btns:
                if b.is_displayed():
                    safe_click(driver, b)
                    log("  已点击工具栏下载按钮")
                    files, how = clicked_download_started(driver, out_dir, before, timeout=25,
                                              watch_dir=watch_dir,
                                              watch_before=watch_before)
                    if files:
                        return files, how
                    log(f"  工具栏下载未出文件({how})")
                    break
            else:
                log("  没找到可见的工具栏下载按钮")
        except Exception as e:
            log(f"  工具栏下载失败: {e}")
        return None, "no_button"

    def _close_dialog(driver):
        for sel in ("[class*='dialog'] [class*='close']", "button[aria-label='Close']"):
            try:
                el = driver.find_element(By.CSS_SELECTOR, sel)
                if el.is_displayed():
                    el.click()
                    time.sleep(0.5)
                    return
            except Exception:
                pass

    files, how = _click_actions()
    if how == "need_login":
        if wait_manual_login(driver) and wait_file_list(driver, 15):
            files, how = _click_actions()
    if files:
        return True, f"{how}: {', '.join(os.path.basename(f) for f in files)}"

    # 兜底: 手动辅助 —— 窗口已开, 用户点一下, 脚本监测下载
    log("  >>> 自动点击未生效: 请在浏览器窗口里手动点一下那个下载图标, "
        "脚本会监测下载完成(最长等 3 分钟)…")
    files, how = clicked_download_started(driver, out_dir, before, timeout=180,
                                              watch_dir=watch_dir,
                                              watch_before=watch_before)
    if how == "need_login" or login_modal_up(driver):
        if wait_manual_login(driver) and wait_file_list(driver, 15):
            files, how = _click_actions()
            if not files:
                files, how = clicked_download_started(driver, out_dir, before, timeout=180,
                                              watch_dir=watch_dir,
                                              watch_before=watch_before)
    if files:
        return True, f"{how}: {', '.join(os.path.basename(f) for f in files)}"
    return False, f"未监测到下载({how})"


def collect_from_state(state_file):
    with open(state_file, encoding="utf-8") as f:
        state = json.load(f)
    tasks = []  # (key, url)
    # 不做「已下载过就跳过」的过滤, 每次调用都把链接全部重取一遍
    for key, rec in state.items():
        if rec.get("quark"):
            tasks.append((key, rec["quark"]))
    return tasks


def main():
    args = sys.argv[1:]
    out_dir = DEFAULT_OUT
    tasks = []
    if "--inspect" in args:
        url = args[args.index("--inspect") + 1]
        d = make_driver(out_dir, headless="--headless" in args)
        d.get(url)
        time.sleep(6)
        print("title:", d.title)
        print("url:", d.current_url)
        for sel in SEL_FILE_ITEM:
            els = d.find_elements(By.CSS_SELECTOR, sel)
            if els:
                print(f"file-item matched: {sel} x{len(els)}")
        for el in d.find_elements(By.XPATH,
                                  "//*[contains(text(),'.flac') or contains(text(),'.mp3')]"):
            print("  text:", el.text.strip()[:80])
        print("need_login:", need_login(d))
        d.quit()
        return

    if "--from-state" in args:
        state_file = args[args.index("--from-state") + 1]
        if "--out-dir" in args:
            out_dir = args[args.index("--out-dir") + 1]
        tasks = collect_from_state(state_file)
    elif args:
        src = args[0]
        if "--out-dir" in args:
            out_dir = args[args.index("--out-dir") + 1]
        with open(src, encoding="utf-8") as f:
            tasks = [("link", ln.strip()) for ln in f
                     if ln.strip().startswith("http")]
    if not tasks:
        log("没有待下载的网盘链接(全部已下载或列表为空)。")
        return

    log(f"待下载 {len(tasks)} 条, 保存到: {out_dir}")
    os.makedirs(out_dir, exist_ok=True)

    port = 9222
    if "--port" in args:
        port = int(args[args.index("--port") + 1])
    info = debug_port_up(port)
    watch_dir = None
    if info:
        log(f"接管已打开的 Edge({info.get('Browser', '')}) — 复用现有登录态, 无需重新登录")
        driver = make_driver_attach(port)
        watch_dir = os.path.expanduser("~/Downloads")
        log(f"浏览器下载目录 {watch_dir} 的新文件会自动移入 {out_dir}")
    else:
        log("未检测到带调试端口的 Edge, 使用独立窗口(首次需在窗口里登录一次夸克)")
        driver = make_driver(out_dir)
    results = []
    try:
        for i, (key, url) in enumerate(tasks, 1):
            log(f"== [{i}/{len(tasks)}] {key}")
            try:
                ok, msg = download_one(driver, url, out_dir, watch_dir)
            except Exception as e:
                ok, msg = False, f"异常: {e}\n{traceback.format_exc(limit=2)}"
            log(f"   {'✅成功' if ok else '❌失败'}: {msg}")
            results.append((key, url, ok, msg))
            print(f"@@DL\t{url}\t{'OK' if ok else 'FAIL'}\t{msg}", flush=True)
            time.sleep(2)
    finally:
        if info:
            # 接管的是用户自己的浏览器, 绝不能关掉
            log("接管模式: 保留你的 Edge 窗口不关闭。")
        else:
            # 独立窗口跑完保持 30 秒供查看, 然后退出
            time.sleep(30 if results else 1)
            driver.quit()

    ok_n = sum(1 for r in results if r[2])
    log(f"完成: {ok_n}/{len(results)} 成功。文件在: {out_dir}")


if __name__ == "__main__":
    main()
