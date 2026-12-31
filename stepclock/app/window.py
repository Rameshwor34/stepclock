"""Stepclock in a window of its own, on Windows. It is the same page, without a browser around it.

The window is drawn by WebView2, which belongs to Windows 11 and to most of Windows 10. The page
gets no more rights here than in a browser.
"""
import importlib.util
import sys
from pathlib import Path

from ..words import of_computer, say, tell

WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
ICON = Path(__file__).parent / "static" / "stepclock.ico"
STILL = say("Stepclock is still working. If you close it now, that work is lost. Close it anyway?")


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


def show(url: str | None, folder: Path, busy=lambda: False, load=None, closed=None, html=None):
    """Returns when the person closes the window. busy: does something still run?

    html: what the window shows as long as load(window) runs, if there is no address yet.
    closed: called when the window is gone.
    """
    import webview
    webview.settings["ALLOW_DOWNLOADS"] = True      # the Excel sheet and the PDF
    w = webview.create_window("Stepclock", url, html=html, width=1320, height=880,
                              min_size=(520, 560), text_select=True, zoomable=True)
    if w is None:
        raise RuntimeError(say("Windows did not open the window. Use --open for the browser"))

    def closing():
        w.confirm_close = busy()
    w.events.closing += closing
    if closed:
        w.events.closed += closed
    # The page remembers the initials of the person. They stay in the data folder.
    webview.start(load and (lambda: load(w)), private_mode=False,
                  storage_path=str(folder / "window"), icon=str(ICON),
                  localization={"global.quitConfirmation": tell(STILL, of_computer())})
