"""Native Windows DPI support; call before importing or initializing Tk."""
import os

_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4


def enable_windows_dpi_awareness():
    """Prevent Windows from bitmap-scaling the application on high-DPI displays."""
    if os.name != "nt":
        return False
    import ctypes
    try:
        # This must run before Tk creates its first window.
        return bool(ctypes.windll.user32.SetProcessDpiAwarenessContext(
            ctypes.c_void_p(_DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)))
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor, Windows 8.1+
            return True
        except (AttributeError, OSError):
            try:
                return bool(ctypes.windll.user32.SetProcessDPIAware())
            except (AttributeError, OSError):
                return False


def window_dpi(root):
    if os.name != "nt":
        return 96
    import ctypes
    try:
        return int(ctypes.windll.user32.GetDpiForWindow(root.winfo_id()))
    except (AttributeError, OSError):
        return round(float(root.winfo_fpixels("1i")))


def configure_tk(root):
    """Synchronize Tk's point-to-pixel font conversion with the real window DPI."""
    dpi = window_dpi(root)
    root.tk.call("tk", "scaling", dpi / 72.0)
    return dpi
