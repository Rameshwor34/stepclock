"""The errors that people meet most often, as a cause and a next step.

The text of an error is written for programmers. Somebody who only wants to time a job cannot act
on "database is locked".
"""
import re

from ..words import Said, say

KNOWN = [(re.compile(pattern, re.I), text) for pattern, text in [
    (r"No space left|not enough space|disk is full|WinError 112|database or disk is full",
     say("The disk is full. Free some space, or choose a folder on another disk, and start "
         "again.")),
    (r"database is locked",
     say("Another program holds the study open, perhaps a second Stepclock or a program that "
         "copies files. Close it and start again.")),
    (r"database disk image is malformed|file is not a database",
     say("The file with the labels is damaged. Close Stepclock and put the newest copy from "
         "labels/backup in its place.")),
    (r"Permission ?Error|Permission denied|Access is denied|WinError 5\b",
     say("Stepclock may not write into this folder. Open the study in a folder of your own, and "
         "see whether another program has the file open.")),
    (r"CUDA out of memory|OutOfMemoryError|out of memory|MemoryError|Unable to allocate",
     say("There was too little memory. Close other programs and start again. What was finished is "
         "kept.")),
    (r"WinError 126|WinError 127|WinError 1114|DLL load failed",
     say("A part of PyTorch cannot be loaded. Install the Microsoft Visual C++ Redistributable, "
         "restart the computer and start again.")),
    (r"port \d+ is (taken|used)|WinError 10048|address already in use",
     say("Another program uses the same port. Close it, or restart the computer.")),
    (r"No module named|ModuleNotFoundError|cannot import name",
     say("A part of the installation is missing. Install Stepclock again. Your videos and labels "
         "stay.")),
    (r"WebView2|webview",
     say("Windows could not open the window. Install the Microsoft Edge WebView2 Runtime, or "
         "start Stepclock with --open for the browser.")),
    (r"\bffmpeg\b.*(not found|No such file)|No such file.*\bff(mpeg|probe)\b|WinError 2\b",
     say("ffmpeg is missing. It reads the videos. Open This computer on the page and get it "
         "there.")),
    (r"getaddrinfo|ConnectError|Connection (refused|reset)|timed out|CERTIFICATE_VERIFY_FAILED",
     say("The connection did not work. Check the internet. In a firm, a proxy may stand in "
         "between: see docs/WINDOWS.md.")),
]]


def explain(text) -> Said | None:
    """Cause and next step, or None if this error is not on the list."""
    return next((said for pattern, said in KNOWN if pattern.search(str(text))), None)


def of_log(text: str) -> tuple[Said | None, str]:
    """(what to do, the last line) from what the program wrote before it stopped."""
    lines = [line for line in text.strip().splitlines() if line.strip()]
    end = "\n".join(lines[-12:])
    return explain(end), lines[-1] if lines else ""
