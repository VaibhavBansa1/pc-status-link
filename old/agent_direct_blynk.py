"""PC Status Link: connects this PC to Blynk over MQTT (TLS).

Sends CPU and RAM and accepts a fixed list of commands only.
Run:  python agent.py            (normal)
      python agent.py --dry-run  (commands are logged, not executed)
"""
import configparser
import logging
import logging.handlers
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import paho.mqtt.client as mqtt
import psutil

HERE = Path(__file__).resolve().parent
DRY_RUN = "--dry-run" in sys.argv
REPORT_EVERY = 15 * 60  # seconds; the free plan has a monthly message limit

# Value of the "Cmd" datastream -> (name, Windows command)
COMMANDS = {
    1: ("lock", ["rundll32.exe", "user32.dll,LockWorkStation"]),
    2: ("sleep", ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]),
    3: ("shutdown in 30s", ["shutdown", "/s", "/t", "30"]),
    4: ("restart in 30s", ["shutdown", "/r", "/t", "30"]),
    5: ("cancel shutdown", ["shutdown", "/a"]),
    6: ("refresh", None),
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
    token = cfg.get("blynk", "auth_token", fallback="").strip()
    if not token or token.startswith("PUT_"):
        log.error("Put your Blynk auth token in config.ini first.")
        sys.exit(1)
    server = cfg.get("blynk", "server", fallback="blr1.blynk.cloud").strip()
    template = cfg.get("blynk", "template_id", fallback="").strip()
    return token, server, template


class Agent:
    def __init__(self, token, server, template):
        self.token, self.host, self.port = token, server, 8883
        self.template = template
        self.client = None
        self.redirected = False
        self.last_command = 0.0
        self.wake_reporter = threading.Event()

    def send(self, name, value):
        if self.client and self.client.is_connected():
            self.client.publish(f"ds/{name}", str(value), qos=0)

    def reporter(self):
        while True:
            self.wake_reporter.wait(REPORT_EVERY)
            self.wake_reporter.clear()
            try:
                self.send("CPU", round(psutil.cpu_percent(interval=1)))
                self.send("RAM", round(psutil.virtual_memory().percent))
                self.send("Status", time.strftime("Online, seen %d %b %H:%M"))
            except Exception:
                log.exception("Report failed")

    def on_connect(self, client, userdata, flags, reason, props):
        if reason.is_failure:
            log.error("Blynk refused the connection: %s (check the token)", reason)
            return
        log.info("Connected to %s", self.host)
        client.subscribe("downlink/#")
        if self.template:
            client.publish("info/mcu", '{"tmpl":"%s","ver":"1.0.0","type":"%s","rxbuff":1024}'
                           % (self.template, self.template))
        self.send("Cmd", 0)
        self.wake_reporter.set()

    def on_disconnect(self, client, userdata, flags, reason, props):
        log.warning("Disconnected: %s", reason)

    def on_message(self, client, userdata, msg):
        payload = msg.payload.decode(errors="replace")
        if msg.topic == "downlink/redirect":
            url = urlparse(payload)
            # Only follow redirects to Blynk, and only over TLS.
            if url.scheme == "mqtts" and (url.hostname or "").endswith(".blynk.cloud"):
                self.host, self.port = url.hostname, url.port or 8883
                self.redirected = True
                client.disconnect()
        elif msg.topic == "downlink/ds/Cmd":
            self.run_command(payload)

    def run_command(self, payload):
        try:
            code = int(float(payload))
        except (ValueError, OverflowError):
            return
        if code not in COMMANDS:
            return
        name, argv = COMMANDS[code]
        if code != 5 and time.monotonic() - self.last_command < 3:
            return  # ignore double taps
        self.last_command = time.monotonic()
        log.info("Command: %s%s", name, " (dry run)" if DRY_RUN else "")
        self.send("Cmd", 0)
        self.send("Reply", f"OK: {name}")
        if argv is None:
            self.wake_reporter.set()
        elif not DRY_RUN:
            threading.Timer(1.0, self.execute, args=(name, argv)).start()

    def execute(self, name, argv):
        result = subprocess.run(argv, capture_output=True, text=True,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode:
            log.error("%s failed: %s", name, result.stderr.strip())
            self.send("Reply", f"Failed: {name}")

    def run(self):
        threading.Thread(target=self.reporter, daemon=True).start()
        delay = 5
        while True:
            self.redirected = False
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            client.username_pw_set("device", self.token)
            client.tls_set()
            client.reconnect_delay_set(min_delay=2, max_delay=60)
            client.on_connect = self.on_connect
            client.on_disconnect = self.on_disconnect
            client.on_message = self.on_message
            self.client = client
            try:
                client.connect(self.host, self.port, keepalive=45)
                delay = 5
                client.loop_forever()
            except OSError as error:
                log.warning("No connection (%s), retrying in %ss", error, delay)
            if not self.redirected:
                time.sleep(delay)
                delay = min(delay * 2, 60)


def main():
    setup_logging()
    lock = socket.socket()  # allows only one copy to run
    try:
        lock.bind(("127.0.0.1", 47653))
    except OSError:
        log.error("The agent is already running.")
        sys.exit(1)
    Agent(*load_config()).run()


if __name__ == "__main__":
    main()
