"""PC Status Link: connects this PC to the ESP8266 over the home network.

Sends CPU, RAM and GPU use and accepts a fixed list of commands only.
Run:  python agent.py            (normal)
      python agent.py --dry-run  (commands are logged, not executed)
      python agent.py --boot     (from Windows startup until someone logs in)
"""
import configparser
import hashlib
import hmac
import http.client
import logging
import logging.handlers
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from gpu import Gpu

HERE = Path(__file__).resolve().parent
DRY_RUN = "--dry-run" in sys.argv
BOOT = "--boot" in sys.argv
SYNC_EVERY = 2  # seconds; stays on the home network, so no Blynk messages are used

# Value of the "Cmd" datastream -> (name, Windows command). 6 (refresh) is handled by the ESP.
COMMANDS = {
    1: ("lock", ["rundll32.exe", "user32.dll,LockWorkStation"]),
    2: ("sleep", ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]),
    3: ("shutdown in 30s", ["shutdown", "/s", "/t", "30"]),
    4: ("restart in 30s", ["shutdown", "/r", "/t", "30"]),
    5: ("cancel shutdown", ["shutdown", "/a"]),
}

log = logging.getLogger("pc-status-link")


def setup_logging():
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    log.setLevel(logging.INFO)
    handlers = [logging.handlers.RotatingFileHandler(
        HERE / "agent.log", maxBytes=500_000, backupCount=2, encoding="utf-8")]
    if sys.stderr:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(fmt)
        log.addHandler(handler)


def load_config():
    cfg = configparser.ConfigParser()
    cfg.read(HERE / "config.ini", encoding="utf-8-sig")
    host = cfg.get("esp", "host", fallback="").strip()
    secret = cfg.get("esp", "secret", fallback="").strip()
    if not host or not secret or secret.startswith("PUT_"):
        log.error("Set host and secret in the [esp] part of config.ini first.")
        sys.exit(1)
    return host, secret


class Agent:
    def __init__(self, host, secret):
        self.host, self.secret = host, secret.encode()
        self.seq = 0
        self.note = "at login screen" if BOOT else "logged in"  # reported once
        self.gpu = Gpu()
        self.connected = None

    def sign(self, text):
        return hmac.new(self.secret, text.encode(), hashlib.sha256).hexdigest()

    def sync(self):
        """Send the status and return the waiting command code (0 = none)."""
        self.seq = max(self.seq + 1, int(time.time() * 1000))
        note = self.note
        stats = [round(psutil.cpu_percent()), round(psutil.virtual_memory().percent), *self.gpu.read()]
        text = "|".join(map(str, [self.seq, *stats, note]))
        conn = http.client.HTTPConnection(self.host, 80, timeout=4)
        try:
            conn.request("POST", "/sync", f"{text}|{self.sign(text)}", {"Content-Type": "text/plain"})
            response = conn.getresponse()
            body = response.read(200).decode(errors="replace")
        finally:
            conn.close()
        if response.status != 200:
            raise OSError(f"ESP answered {response.status}: {body}")
        command, _, signature = body.partition("|")
        if not hmac.compare_digest(signature.encode(), self.sign(f"{self.seq}|{command}").encode()):
            raise OSError("the reply has a wrong signature (secrets differ?)")
        if self.note == note:
            self.note = ""
        return int(command)

    def run_command(self, code):
        if code not in COMMANDS:
            return
        name, argv = COMMANDS[code]
        log.info("Command: %s%s", name, " (dry run)" if DRY_RUN else "")
        self.note = f"{name} OK"
        if not DRY_RUN:
            # The delay lets the next sync report the command before the PC sleeps.
            threading.Timer(SYNC_EVERY + 1, self.execute, args=(name, argv)).start()

    def execute(self, name, argv):
        result = subprocess.run(argv, capture_output=True, text=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            log.error("%s failed: %s", name, result.stderr.strip())
            self.note = f"{name} failed"

    def run(self):
        while not (BOOT and psutil.users()):  # the login agent takes over
            try:
                code = self.sync()
                if self.connected is not True:
                    log.info("Connected to the ESP at %s", self.host)
                    self.connected = True
                self.run_command(code)
            except (OSError, ValueError, http.client.HTTPException) as error:
                if self.connected is not False:
                    log.warning("No connection to the ESP: %s (will keep trying)", error)
                    self.connected = False
            time.sleep(SYNC_EVERY)


def main():
    setup_logging()
    lock = socket.socket()  # allows only one copy to run
    for attempt in range(15):  # the boot agent needs a moment to stop after a login
        try:
            lock.bind(("127.0.0.1", 47653))
            break
        except OSError:
            time.sleep(1)
    else:
        log.error("The agent is already running.")
        sys.exit(1)
    Agent(*load_config()).run()


if __name__ == "__main__":
    main()
