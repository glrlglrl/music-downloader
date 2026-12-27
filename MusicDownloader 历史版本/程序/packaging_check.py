"""Offline smoke check for the actual frozen GUI and embedded worker."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import traceback


def run(app_module, report_path):
    report = {"ok": False}
    root = None
    try:
        m = app_module
        root = m.tk.Tk()
        root.withdraw()
        app = m.App(root)
        root.update_idletasks()
        assert m.ROOT_DIR == m.aac_engine.ROOT_DIR
        assert Path(m.DATA_DIR).parent == Path(m.ROOT_DIR)
        worker = app.find_py_with_selenium()
        assert worker and Path(worker).is_file()
        env = os.environ.copy()
        env["MUSICDL_ROOT"] = m.ROOT_DIR
        result = subprocess.run([worker, "--self-test"], stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8",
                                env=env, timeout=60, check=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        worker_info = json.loads(result.stdout)
        assert worker_info["root"] == m.ROOT_DIR
        with tempfile.TemporaryDirectory(prefix="musicdl-check-") as directory:
            state = Path(directory) / "empty.json"
            state.write_text("{}", encoding="utf-8")
            app.quark_worker([worker, "--from-state", str(state)])
            events = []
            while not app.q.empty():
                events.append(app.q.get_nowait())
            assert any(kind == "qlog" and "没有待下载" in value for kind, value in events), events
            assert not any(kind == "qlog" and "异常退出" in value for kind, value in events), events
        assert (Path(m.APP_DIR) / "开启Edge调试模式.bat").is_file()
        report.update(ok=True, root=m.ROOT_DIR, gui_title=root.title(),
                      worker=worker_info, checks=["tk_gui", "portable_paths",
                      "selenium_manager", "worker_process_utf8", "embedded_edge_script"])
    except Exception:
        report["error"] = traceback.format_exc()
    finally:
        if root is not None:
            root.destroy()
        Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1
