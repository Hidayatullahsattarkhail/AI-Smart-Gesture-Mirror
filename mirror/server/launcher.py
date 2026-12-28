"""Open the kiosk UI in a full-screen browser window on the PC."""

from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import webbrowser

log = logging.getLogger(__name__)

_CANDIDATES = {
    "Windows": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Chromium\Application\chrome.exe",
    ],
    "Darwin": [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ],
    "Linux": ["chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge"],
}


def find_browser() -> str | None:
    env = os.environ.get("MIRROR_BROWSER")
    if env and (os.path.exists(env) or shutil.which(env)):
        return env
    for candidate in _CANDIDATES.get(platform.system(), []):
        if os.path.exists(candidate):
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def open_kiosk(url: str, kiosk: bool = True) -> subprocess.Popen[bytes] | None:
    """Launch Chromium/Chrome/Edge in kiosk mode; fall back to the default browser."""
    browser = find_browser()
    if browser:
        args = [
            browser, f"--app={url}", "--noerrdialogs", "--disable-infobars", "--disable-session-crashed-bubble",
            "--autoplay-policy=no-user-gesture-required", "--disable-features=TranslateUI",
            "--user-data-dir=" + os.path.join(os.path.expanduser("~"), ".smart-mirror-kiosk"),
        ]
        if kiosk:
            args.insert(1, "--kiosk")
        if platform.system() == "Linux":
            args.append("--ozone-platform-hint=auto")
        try:
            log.info("Opening kiosk window with %s", browser)
            return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            log.warning("Could not start %s: %s", browser, e)
    log.info("No Chromium-based browser found; opening default browser")
    webbrowser.open(url)
    return None
