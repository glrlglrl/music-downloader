# -*- coding: utf-8 -*-
"""
AAC音乐网 (www.aac.cx) 批量下载引擎

被两个入口共用:
  - MusicDownloader.py  (图形界面, 调 run_batch())
  - 命令行              (见下面的用法)

流程: 搜索歌名 -> 选最匹配结果 -> 获取夸克网盘链接 / 尝试直链下载MP3
用法:
  python aac_engine.py                # 全流程: 搜索+匹配+收集夸克链接+尝试直链下载
  python aac_engine.py --links-only   # 只收集夸克链接, 不消耗直链配额
  python aac_engine.py --flac         # 直链下载时下 FLAC 而不是 MP3(320k)
  python aac_engine.py --pwd <口令>    # 用口令解锁无限下载(约24h)
AAC_DEBUG=1 前缀可打印每首的匹配分支, 排查用
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import http.cookiejar

BASE = "https://www.aac.cx"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# 代码在 程序/ 下, 但歌单/下载产物/口令属于用户要碰的东西, 一律放项目根目录;
# 状态文件这类运行时数据放 数据/。
BASE_DIR = os.path.dirname(os.path.abspath(__file__))        # 程序/
ROOT_DIR = os.path.dirname(BASE_DIR)                          # 项目根
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    ROOT_DIR = BASE_DIR
DATA_DIR = os.path.join(ROOT_DIR, "数据")
PLAYLIST = os.path.join(ROOT_DIR, "歌单.txt")
OUT_DIR = os.path.join(ROOT_DIR, "音乐下载")
STATE_FILE = os.path.join(DATA_DIR, "aac_state.json")

BAD_WORDS = ["live", "remix", "instrumental", "cover", "翻唱", "伴奏", "karaoke",
             "acoustic", "铃声", "试听", "dj版", "抖音版", " Estranged", "reprise",
             "edit", "demo", " rehearsal", "session", "mix"]

# 320k MP3 正常在 3-12MB, 低于此值一定不是音频(站点出错时会返回带 audio
# content-type 的短页面)。宁可报错, 也不要把一张错误页写成 .mp3 骗自己。
MIN_AUDIO_BYTES = 20 * 1024


def norm(s):
    s = s.lower()
    s = re.sub(r"[\s\-–—_（）()【】\[\]''""]+", "", s)
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]", "", s)
    return s


class AACClient:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", UA)]

    def get(self, url, referer=None, max_retry=3):
        req = urllib.request.Request(url)
        if referer:
            req.add_header("Referer", referer)
        for i in range(max_retry):
            try:
                with self.opener.open(req, timeout=60) as r:
                    return r.status, r.read(), dict(r.headers)
            except urllib.error.HTTPError as e:
                if e.code in (403, 302) and i < max_retry - 1:
                    time.sleep(1)
                    continue
                return e.code, e.read(), dict(e.headers)
            except Exception as ex:
                if i == max_retry - 1:
                    return 0, str(ex).encode(), {}
                time.sleep(2)
        return 0, b"", {}

    def verify(self):
        """过人机验证: GET 拿 csrf_token -> POST human_check"""
        st, body, _ = self.get(BASE + "/")
        html = body.decode("utf-8", "ignore")
        m = re.search(r'csrf_token" value="([a-f0-9]+)"', html)
        if not m:
            return "ok" if "安全验证" not in html else "unknown"
        token = m.group(1)
        data = urllib.parse.urlencode(
            {"csrf_token": token, "human_check": "on"}).encode()
        req = urllib.request.Request(BASE + "/", data=data)
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            self.opener.open(req, timeout=60)
        except Exception:
            pass
        return "ok"

    def reset_session(self, pwd=None):
        """被限速/踢回验证页时: 丢弃 cookie 建全新会话并重新验证+登录"""
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.opener.addheaders = [("User-Agent", UA)]
        self.verify()
        if pwd:
            self.login_pwd(pwd)
        return True

    def login_pwd(self, pwd):
        """提交下载口令 -> 解锁无限下载(通常24小时)
        站点表单: POST /plug/login.php  lkpwd=<口令>"""
        data = urllib.parse.urlencode({"lkpwd": pwd}).encode()
        req = urllib.request.Request(BASE + "/plug/login.php", data=data)
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        req.add_header("Referer", BASE + "/")
        try:
            with self.opener.open(req, timeout=30) as r:
                txt = r.read().decode("utf-8", "ignore")
        except Exception as e:
            return False, str(e)
        try:
            j = json.loads(txt)
            return j.get("code") == 1, j.get("msg", txt[:120])
        except Exception:
            return "成功" in txt or "无限" in txt, txt[:120]

    def load_cookies(self, path):
        """载入浏览器导出的 cookies.txt (Netscape 格式)"""
        try:
            mj = http.cookiejar.MozillaCookieJar(path)
            mj.load(ignore_discard=True, ignore_expires=True)
            for ck in mj:
                self.jar.set_cookie(ck)
            return True, len(mj)
        except Exception as e:
            return False, str(e)

    def search(self, query, pwd=None):
        q = urllib.parse.quote(query)
        for attempt in range(4):
            st, body, _ = self.get(f"{BASE}/so/{q}/1.html", referer=BASE + "/")
            html = body.decode("utf-8", "ignore")
            if "安全验证" in html or not self._parse_search(html):
                time.sleep(3)
                # 前两次原地重新验证, 之后直接重建全新会话(绕过限速)
                if attempt >= 1:
                    self.reset_session(pwd)
                else:
                    self.verify()
                    if pwd:
                        self.login_pwd(pwd)
                continue
            return self._parse_search(html)
        return []

    @staticmethod
    def _parse_search(html):
        results = []
        # 每个 <li> 块: /mp3/<id>.html + 标题 span.sname + 歌手 span.sname
        for li in re.findall(r"<li>(.*?)</li>", html, re.S):
            m = re.search(r'href="/mp3/([A-Za-z0-9]+)\.html"', li)
            if not m:
                continue
            sid = m.group(1)
            titles = re.findall(r'<span class="sname">(.*?)</span>', li, re.S)
            title = re.sub(r"<[^>]+>", "", titles[0]).strip() if titles else ""
            # 歌手: class="singer" 链接里的 sname
            sm = re.search(r'class="singer"[^>]*>.*?<span class="sname">(.*?)</span>',
                           li, re.S)
            singer = re.sub(r"<[^>]+>", "", sm.group(1)).strip() if sm else ""
            if sid and title:
                results.append({"id": sid, "title": title, "singer": singer})
        return results


def score_candidate(item, q_title, q_artists):
    t = norm(item["title"])
    s = norm(item["singer"])
    qt = norm(q_title)
    score = 0
    if t == qt:
        score += 60
    elif t.startswith(qt) or qt in t:
        score += 30
    else:
        score -= 20
    for a in q_artists:
        an = norm(a)
        if an and an in s:
            score += 25
        else:
            score -= 8
    low = item["title"].lower()
    for w in BAD_WORDS:
        if w in low and w not in q_title.lower():
            score -= 45
            break
    return score


def get_song_page_kid(client, sid):
    st, body, _ = client.get(f"{BASE}/mp3/{sid}.html", referer=BASE + "/")
    html = body.decode("utf-8", "ignore")
    m = re.search(r"downloads\('(\d+)'\)", html)
    return (m.group(1) if m else None), html


def get_quark_link(kid):
    """调 open.5bb3.com 接口拿夸克分享链接"""
    api = f"https://open.5bb3.com/k2/api.php?kid={kid}"
    req = urllib.request.Request(api)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", BASE + "/")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as e:
        return None, f"api_error:{e}"
    if data.get("code") == 200 and data.get("list"):
        return data["list"][0].get("url"), "ok"
    # 未就绪 -> 触发转存再查
    try:
        req2 = urllib.request.Request(
            "https://open.5bb3.com/k2/upload.php",
            data=urllib.parse.urlencode({"kid": kid}).encode())
        req2.add_header("User-Agent", UA)
        req2.add_header("Referer", BASE + "/")
        with urllib.request.urlopen(req2, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8", "ignore"))
        if data.get("code") == 200 and data.get("list"):
            return data["list"][0].get("url"), "ok"
        return None, data.get("msg", "not_ready")
    except Exception as e:
        return None, f"upload_error:{e}"


def try_direct_download(client, sid, out_path, k="320"):
    """直链下载: /plug/down.php?ac=music&id=<sid>&k=320|flac
    特征: 配额内首次 403(JS探测) 重试即 200音频 或 302->CDN; 配额尽则一直 403"""
    url = f"{BASE}/plug/down.php?ac=music&id={sid}&k={k}"
    ref = f"{BASE}/down.php?ac=music&id={sid}"
    for attempt in range(4):
        st, body, headers = client.get(url, referer=ref, max_retry=1)
        ctype = headers.get("Content-Type", "")
        if st == 200 and "audio" in ctype:
            if len(body) < MIN_AUDIO_BYTES:
                return False, f"suspicious_small_body({len(body)}B)"
            with open(out_path, "wb") as f:
                f.write(body)
            return True, f"saved {len(body)} bytes"
        if st == 302 or "Location" in headers:
            loc = headers.get("Location")
            if loc:
                st2, body2, h2 = client.get(loc, max_retry=2)
                if st2 == 200 and ("audio" in h2.get("Content-Type", "")
                                   or body2[:3] == b"ID3"
                                   or body2[:1] == b"\xff"):
                    if len(body2) < MIN_AUDIO_BYTES:
                        return False, f"suspicious_small_body({len(body2)}B)"
                    with open(out_path, "wb") as f:
                        f.write(body2)
                    return True, f"saved {len(body2)} bytes via CDN"
        # 403 / json错误 / 提示页 -> 判断是否配额尽
        text = body.decode("utf-8", "ignore")[:400]
        if "下载次数已用完" in text or "已用完" in text:
            return False, "quota_exhausted"
        if "window.location.href" in text:
            time.sleep(1)
            continue
        try:
            j = json.loads(text)
            return False, j.get("msg", text[:100])
        except Exception:
            pass
        if st == 403 and attempt >= 1:
            return False, "quota_exhausted_or_blocked"
        time.sleep(1)
    return False, "retries_failed"


def sanitize_filename(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s).strip()[:120]


def load_state(path=None):
    """读断点续跑状态。文件不存在/损坏一律返回 {}, 不让坏状态文件把整轮跑崩。"""
    path = path or STATE_FILE
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(state, path=None):
    """原子写状态: 先写 .tmp 再替换, 避免中途崩溃把整轮进度(100首)写坏。"""
    path = path or STATE_FILE
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)  # 数据目录可能还不存在(比如技能副本首次运行)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def parse_playlist(path):
    with open(path, encoding="utf-8") as f:
        return parse_playlist_text(f.read())


# 分隔符: 两侧有空格的任意 - – —; 或两侧无空格的长破折号(网页歌单常见 `歌名—歌手`)
# 普通连字符无空格时(如 Wake-Me-Up)不拆分, 避免把歌名切开
SEP_RE = re.compile(r"\s+[-–—]\s+|(?<=\S)[–—](?=\S)")


def parse_playlist_text(text):
    """从界面粘贴的文本解析歌单, 每行 `歌名 - 歌手` 或只有歌名"""
    entries = []
    for line in text.replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = SEP_RE.split(line, maxsplit=1)
        if len(parts) == 2:
            entries.append({"title": parts[0].strip(), "artist": parts[1].strip()})
        else:
            entries.append({"title": line, "artist": ""})
    return entries


def _emit_record(opts, key, rec, entry):
    cb = opts.get("record")
    if cb:
        try:
            cb(key, rec, entry)
        except Exception:
            pass


def run_batch(entries, opts):
    """批量下载主流程(CLI 与 GUI 共用)

    opts 键:
      pwd         下载口令(可空)
      quality     '320' | 'flac'
      links_only  True 则只收夸克链接, 不消耗直链配额
      out_dir     输出目录
      state_file  断点续跑状态文件
      log         日志回调 log(str)
      progress    进度回调 progress(done, total, title)
      should_stop 取消回调, 返回 True 则中断
    返回 (state, summary_dict)
    """
    log = opts.get("log") or (lambda m: print(m))
    progress = opts.get("progress") or (lambda d, t, x: None)
    should_stop = opts.get("should_stop") or (lambda: False)
    pwd = opts.get("pwd") or None
    k = opts.get("quality") or "320"
    links_only = bool(opts.get("links_only"))

    out_dir = opts.get("out_dir") or OUT_DIR
    state_file = opts.get("state_file") or STATE_FILE
    os.makedirs(out_dir, exist_ok=True)

    log(f"歌单共 {len(entries)} 首")
    client = AACClient()
    log("过人机验证...")
    client.verify()

    cookie_file = os.path.join(ROOT_DIR, "cookies.txt")
    if os.path.exists(cookie_file):
        ok, n = client.load_cookies(cookie_file)
        log(f"载入浏览器 cookie: {ok} ({n} 条)")

    if pwd:
        ok, msg = client.login_pwd(pwd)
        log(f"口令登录: {'成功' if ok else '失败'} {msg}")
        if not ok:
            log("提示: 口令无效时仍可走夸克网盘链接, 只是直链有限额。")

    state = load_state(state_file)
    quota_alive = not links_only  # 直链还能不能用(碰到配额尽就不再试)
    quota_note = ("当前是「只要网盘链接」模式, 未尝试直链下载"
                  if links_only else None)

    def persist():
        save_state(state, state_file)

    total = len(entries)
    for i, e in enumerate(entries, 1):
        if should_stop():
            log("已手动停止。")
            break

        key = f'{e["title"]} - {e["artist"]}'
        rec = state.get(key, {})
        progress(i - 1, total, e["title"])
        # 不做「已完成就跳过」的闸门: 每次运行都重新走一遍, 想重复下载随时可以。
        # (状态文件仍然记录历史结果, 只用于省搜索请求和展示, 不再决定要不要下)

        # 1. 搜索。缓存条目复用旧结果(省请求、避免连续跑100首时触发站点限速);
        #    但缓存必须完整(有 song_id + 匹配结果 + 网盘链接), 缺链接的重新搜,
        #    否则上次没拿到链接的条目会永远卡在那儿。
        cache_ok = (rec.get("song_id") and rec.get("matched")
                    and rec.get("quark"))
        if not cache_ok:
            query = f'{e["title"]} {e["artist"]}'.strip()
            results = client.search(query, pwd=pwd)
            time.sleep(1.2)
        else:
            results = None
        if os.environ.get("AAC_DEBUG"):
            log(f"    [dbg] song_id={rec.get('song_id')} "
                f"matched={'Y' if rec.get('matched') else 'N'} "
                f"results={'None' if results is None else len(results)}")
        if results is not None and not results:
            log(f"[{i}/{total}] 搜索无结果: {e['title']} {e['artist']}")
            rec["status"] = "no_search_result"
            state[key] = rec
            persist()
            _emit_record(opts, key, rec, e)
            continue

        if results is not None:
            # 2. 匹配
            q_artists = (re.split(r"[,，&、]| and ", e["artist"])
                         if e["artist"] else [])
            q_artists = [a.strip() for a in q_artists if a.strip()]
            best, best_s = None, -999
            for c in results:
                sc = score_candidate(c, e["title"], q_artists)
                if sc > best_s:
                    best, best_s = c, sc
            if best_s < 30:
                log(f'[{i}/{total}] 匹配置信度低({best_s}): '
                    f'{key} -> {best["title"]} / {best["singer"]}')
            # 注意: 无论置信度高低都要落库, 否则后面拿不到 song_id
            rec.update({"status": "low_confidence" if best_s < 30 else "matched",
                        "score": best_s, "matched": best,
                        "song_id": best["id"]})

            # 3. 歌曲页 -> kid -> 夸克链接
            kid, _ = get_song_page_kid(client, best["id"])
            time.sleep(1.0)
            if kid:
                qurl, qmsg = get_quark_link(kid)
                rec["kid"] = kid
                rec["quark"] = qurl
                if not qurl:
                    rec["quark_msg"] = qmsg
            time.sleep(1.0)

        best = rec.get("matched", {})

        # 4. 直链下载(配额允许时)。不看历史 downloaded, 每次都真的去下一遍
        if quota_alive and rec.get("song_id"):
            fname = sanitize_filename(f'{e["artist"]} - {e["title"]}')
            ext = "flac" if k == "flac" else "mp3"
            out_path = os.path.join(out_dir, f"{fname}.{ext}")
            ok, msg = try_direct_download(client, rec["song_id"], out_path, k)
            if ok:
                rec["downloaded"] = out_path
                log(f"    直链下载成功: {os.path.basename(out_path)} ({msg})")
            else:
                log(f"    直链下载失败: {msg}")
                if msg.startswith("quota_exhausted"):
                    quota_alive = False
                    if not quota_note:
                        quota_note = (f"直链额度已用完(第 {i} 首起), 剩余全部改为网盘链接"
                                      f" — 填口令可解锁, 或等次日额度重置")
                    log("直链配额已用尽, 剩余歌曲改为收集夸克网盘链接。")
            time.sleep(1.5)

        state[key] = rec
        persist()
        _emit_record(opts, key, rec, e)
        log(f'[{i}/{total}] {key} -> {best.get("title", "?")} / '
            f'{best.get("singer", "?")} '
            f'(score={rec.get("score", "-")}, '
            f'quark={"OK" if rec.get("quark") else "无"})')

    progress(total, total, "完成")
    matched = sum(1 for r in state.values() if r.get("quark"))
    downloaded = sum(1 for r in state.values() if r.get("downloaded"))
    log(f"\n完成: 匹配到夸克链接 {matched}/{total}, 直链已下载 {downloaded}/{total}")
    persist()
    write_html_report(state, entries, out_dir)
    log(f"夸克链接清单: {os.path.join(out_dir, '夸克网盘链接.html')}")
    return state, {"total": total, "matched": matched, "downloaded": downloaded,
                   "out_dir": out_dir, "quota_note": quota_note,
                   "quota_alive": quota_alive}


def main():
    links_only = "--links-only" in sys.argv
    k = "flac" if "--flac" in sys.argv else "320"
    pwd = None
    if "--pwd" in sys.argv:
        pwd = sys.argv[sys.argv.index("--pwd") + 1]
    pwd_file = os.path.join(ROOT_DIR, "口令.txt")
    if not pwd and os.path.exists(pwd_file):
        pwd = open(pwd_file, encoding="utf-8").read().strip()
    entries = parse_playlist(PLAYLIST) if os.path.exists(PLAYLIST) else []
    if not entries:
        print("请把歌单写进 歌单.txt (每行 `歌名 - 歌手`)")
        return
    run_batch(entries, {"pwd": pwd, "quality": k, "links_only": links_only})


def write_html_report(state, entries, out_dir=None):
    rows = []

    def esc(x):
        # 歌名/歌手里可能有 & < >(实测歌单里就有 "Runaway (U & I)"), 不转义会破坏清单页
        return html.escape(str(x or ""), quote=True)

    for e in entries:
        key = f'{e["title"]} - {e["artist"]}'
        rec = state.get(key, {})
        m = rec.get("matched", {})
        quark = rec.get("quark") or ""
        status = ""
        if rec.get("downloaded"):
            status = "✅已下载"
        elif quark:
            status = "🔗网盘"
        elif rec.get("status") == "low_confidence":
            status = "⚠️待确认"
        else:
            status = "❌未匹配"
        link = (f'<a href="{esc(quark)}" target="_blank">夸克下载</a>'
                if quark else "-")
        rows.append(
            f'<tr><td>{esc(e["title"])}</td><td>{esc(e["artist"])}</td>'
            f'<td>{esc(m.get("title", ""))}</td><td>{esc(m.get("singer", ""))}</td>'
            f'<td>{status}</td><td>{link}</td></tr>')
    # 注意: 局部变量不能叫 html, 会遮蔽模块顶部的 import html(转义要用它)
    html_doc = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>AAC音乐网 批量下载清单</title>
<style>
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:24px;background:#f7f8fa;color:#222}}
h1{{font-size:20px}}
table{{border-collapse:collapse;width:100%;background:#fff;box-shadow:0 1px 6px #0001}}
th,td{{border:1px solid #e3e6ea;padding:7px 10px;text-align:left;font-size:13.5px}}
th{{background:#1a73e8;color:#fff;position:sticky;top:0}}
tr:hover{{background:#f0f6ff}}
a{{color:#1a73e8;text-decoration:none}}
a:hover{{text-decoration:underline}}
.stats{{margin:10px 0 16px;color:#555;font-size:14px}}
</style></head><body>
<h1>AAC音乐网 批量下载清单</h1>
<div class="stats">共 {len(entries)} 首 · 点击"夸克下载"打开对应网盘分享页，登录夸克后点"保存并下载"即可</div>
<table><thead><tr><th>歌名</th><th>歌手</th><th>网站匹配标题</th><th>网站匹配歌手</th><th>状态</th><th>链接</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></body></html>"""
    out_dir = out_dir or OUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "夸克网盘链接.html"), "w", encoding="utf-8") as f:
        f.write(html_doc)


if __name__ == "__main__":
    main()
