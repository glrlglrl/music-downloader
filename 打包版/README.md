# 音乐搜索工具 · 目录结构与版本说明

本目录已按 **「成品使用」** 与 **「开发源码」** 拆分为两个主文件夹，互不干扰。

---

## 一、目录结构总览

```text
打包版/
├── README.md                          # 本说明文档
│
├── 完整版/                             # 【直接使用的成品安装包/程序】
│   ├── 电脑版 1.0 (极简版)/
│   │   ├── 音乐搜索工具.exe             # Windows 单文件程序（快搜 + 歌手主页 + 歌词 + 下载）
│   │   └── data/state.json            # 1.0 个人设置、收藏、历史与下载目录记录
│   │
│   ├── 电脑版 2.0 (听澜音乐)/
│   │   ├── 音乐搜索工具 2.0.exe         # Windows 2.0 完整播放器版（歌单/队列/本地曲库/音质展示）
│   │   ├── 使用说明.txt                # 2.0 快捷键与功能说明
│   │   ├── 界面预览/                   # 2.0 界面参考截图
│   │   └── data/state.json            # 2.0 个人歌单、收藏、队列与设置记录
│   │
│   └── 安卓手机版/
│       └── 音乐搜索-安卓版.apk          # Android 手机独立安装包（已正式签名，支持 Android 7.0–15+）
│
└── 工程源码/                           # 【开发、调试与重新打包源码】
    ├── 电脑版-1.0/                     # 电脑 1.0 源码（Flask + pywebview + PyInstaller）
    │   ├── app.py / music_*.py        # 后端接口、快搜曲库、歌词与下载服务
    │   ├── static/                    # 单页前端（index.html / style.css / app.js）
    │   ├── tests/                     # 离线单元测试
    │   ├── build_exe.spec             # PyInstaller 打包配置
    │   └── 音乐搜索诊断-2026-12-13.md   # 多音源耗时诊断与优化记录
    │
    ├── 电脑版-2.0/                     # 电脑 2.0 源码（模块化前后端 + 本地音频解析）
    │   ├── app.py / music_*.py        # 后端服务（新增 music_quality / music_library / music_local）
    │   ├── static/                    # 8 个原生 ES Module 前端脚本与样式
    │   ├── tests/                     # 搜索与播放器回归测试
    │   └── build_exe.spec             # PyInstaller 2.0 打包配置
    │
    └── 安卓版/                         # Android 原生外壳 + Chaquopy 内置 Python 引擎工程
        ├── settings.gradle.kts / build.gradle.kts / gradle.properties
        ├── tests/test_mobile.py       # 移动端后端单元测试
        └── app/
            ├── build.gradle.kts       # Gradle 与 Chaquopy Python 3.12 依赖配置（自动读取本地 keystore.properties 签名）
            └── src/main/
                ├── AndroidManifest.xml
                ├── java/com/tinglan/music/
                │   ├── MainActivity.kt      # WebView 容器、启动页与 JS 原生桥接
                │   ├── StorageHelper.kt     # 安卓 SAF 任意文件夹选择与 MediaStore 落盘
                │   └── KeepAliveService.kt  # 息屏/后台播放与下载前台保活服务
                └── python/
                    ├── mobile_server.py     # 本机线程化 Flask 服务入口
                    ├── mobile_service.py    # 2.0 缩略图双级缓存封面代理、按需解析与下载写标签
                    ├── mobile_catalog.py    # 无原生依赖的多线程连接池快搜（咪咕/酷我/网易云/QQ/酷狗）
                    ├── musicdl/             # 精简版 musicdl 2.14.2 核心解析包
                    └── static/              # 手机端极简双按钮（播放 / 下载 + 选文件夹）前端界面
```

---

## 二、三个成品版本对比与使用方式

| 版本 | 位置 | 特点说明 |
|---|---|---|
| **电脑版 1.0（极简版）** | `完整版/电脑版 1.0 (极简版)/音乐搜索工具.exe` | 界面清爽，支持多音源快搜、四平台歌手主页、歌词展示、在线试听与下载。移动文件夹时请把同级的 `data` 一起带上。 |
| **电脑版 2.0（听澜音乐）** | `完整版/电脑版 2.0 (听澜音乐)/音乐搜索工具 2.0.exe` | 完整桌面播放器形态，带自定义歌单、播放队列、本地音乐导入、深浅色切换及曲库音质/大小参考信息。同样需保留同级的 `data` 文件夹。 |
| **安卓手机版** | `完整版/安卓手机版/音乐搜索-安卓版.apk` | 专为手机端精简定制：直接发给手机安装即可独立运行；采用 2.0 缩略图并发限流方案极速出封面；每首歌右侧直接就是 **「播放」** 与 **「下载」** 两个按钮，顶部可自由选择保存到手机哪个文件夹，支持息屏后台播放。 |

---

## 三、开发与打包常用命令（供后续维护参考）

### 1. 电脑版（1.0 / 2.0）
在 `工程源码/电脑版-1.0` 或 `工程源码/电脑版-2.0` 目录下：
```powershell
# 直接从源码启动
python app.py

# 运行离线单元测试
python -m unittest discover -s tests -v

# 重新打包单文件 EXE（需安装 pyinstaller）
pyinstaller build_exe.spec --clean
```

### 2. 安卓版
在 `工程源码/安卓版` 目录下：
```powershell
# 运行安卓端 Python 后端单元测试（在电脑上即可直接跑）
python -m unittest discover -s tests -v

# 本地浏览器预览手机端界面
python app/src/main/python/mobile_server.py

# 编译并签名 Release APK（需配置 JAVA_HOME=JDK17 与 ANDROID_HOME）
gradle assembleRelease
```
