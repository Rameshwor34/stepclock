"""Stepclock in a window of its own, on Windows. It is the same page, without a browser around it.

The window is drawn by WebView2, which belongs to Windows 11 and to most of Windows 10. The page
gets no more rights here than in a browser.
"""
import importlib.util
import sys
from pathlib import Path

WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
ICON = Path(__file__).parent / "static" / "stepclock.ico"
STILL = "Stepclock is still working. If you close it now, that work is lost. Close it anyway?"


def possible() -> bool:
    """Without WebView2, pywebview would fall back to Internet Explorer. That shows no page."""
    if sys.platform != "win32" or not importlib.util.find_spec("webview"):
        return False
    import winreg
    for root, folder in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"),
                         (winreg.HKEY_CURRENT_USER, "SOFTWARE")):
        try:
            with winreg.OpenKey(root, rf"{folder}\{WEBVIEW2}") as key:
                version = winreg.QueryValueEx(key, "pv")[0]
        except OSError:
            continue
        if version and version != "0.0.0.0":        # noqa: S104, a version and not an address
            return True
    return False


def show(url: str, folder: Path, busy=lambda: False):
    """Returns when the person closes the window. busy: does something still run?"""
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True      # the Excel sheet and the PDF
    w = webview.create_window("Stepclock", url, width=1320, height=880, min_size=(520, 560),
                              text_select=True, zoomable=True)

    def closing():
        w.confirm_close = busy()
    w.events.closing += closing
    # The page remembers the initials of the person. They stay in the data folder.
    webview.start(private_mode=False, storage_path=str(folder / "window"), icon=str(ICON),
                  localization={"global.quitConfirmation": STILL})
