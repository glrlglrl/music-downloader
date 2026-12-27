"""Console worker bundled inside the windowed application."""
import sys

if sys.stdout is not None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
if sys.stderr is not None:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

from quark_browser_dl import main

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        import json
        import subprocess
        from selenium.webdriver.common.selenium_manager import SeleniumManager
        import quark_browser_dl

        manager = SeleniumManager._get_binary()
        result = subprocess.run([str(manager), "--version"], capture_output=True,
                                text=True, check=True, timeout=30,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        print(json.dumps({"root": quark_browser_dl.ROOT_DIR,
                          "manager": result.stdout.strip()}, ensure_ascii=False))
    else:
        main()
