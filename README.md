# PC Status Link

Turn a Windows PC on from anywhere, see its CPU and RAM use, and lock, sleep, restart or shut it down from a phone. It uses one ESP8266 board and needs no wiring to the PC.

The ESP8266 stays on all the time and wakes the PC with a Wake-on-LAN packet. While the PC is running, a small Python agent exchanges signed messages with the ESP over the home network.

> **Status:** the firmware builds and the PC agent passes a test against a simulated ESP. Testing on the real board is next.

## How it works

```mermaid
flowchart LR
    phone["Phone<br/>Blynk app"]
    cloud["Blynk cloud"]
    subgraph home["Home network"]
        esp["ESP8266<br/>always on"]
        pc["Windows PC<br/>Python agent"]
    end
    phone <-->|"buttons and status"| cloud
    cloud <-->|"Wi-Fi"| esp
    esp -->|"Wake-on-LAN packet"| pc
    pc <-->|"signed sync every 2 s"| esp
```

A command from the phone travels like this:

```mermaid
sequenceDiagram
    participant Phone
    participant ESP as ESP8266
    participant PC as PC agent
    Phone->>ESP: Lock (through Blynk)
    PC->>ESP: CPU, RAM, sequence number + signature
    ESP->>ESP: Check signature and sequence number
    ESP-->>PC: Command 1 (lock) + signature
    PC->>PC: Check signature, then lock
    PC->>ESP: Next sync: "lock OK"
    ESP->>Phone: Status: "PC on: lock OK"
```

The PC always starts the connection, so it needs no open port or firewall rule. If it stops syncing for 15 seconds, the ESP reports it as off.

## Features

- Wake the PC with Wake-on-LAN
- Lock, sleep, shut down, restart, or cancel a shutdown
- CPU, RAM and on/off status on the phone
- Shutdown and restart wait 30 seconds, so they can be cancelled
- Dry-run mode that logs commands without running them
- Starts by itself when you log in to Windows

## Security

- **Fixed command list:** the phone sends a number from 1 to 6. The agent can't be sent arbitrary commands to run.
- **Signed messages:** both directions use HMAC-SHA256 with a shared secret.
- **Replay protection:** the ESP rejects old sequence numbers, and each reply is signed for one specific request.
- **Expiry:** a command the PC doesn't collect within 10 seconds is dropped.

Known limits: messages on the home network are signed but not encrypted, and the ESP connects to Blynk without TLS. Anyone with access to the Blynk account can send the listed commands.

## Setup

You need an ESP8266 board, a Windows PC with Python 3 and Wake-on-LAN enabled, a [Blynk](https://blynk.io) account and [PlatformIO](https://platformio.org).

### 1. Blynk

Create a template and a device for the ESP8266, with these virtual pin datastreams:

| Name | Pin | Type | Range | Widget |
|---|---|---|---|---|
| Power | V0 | Integer | 0-1 | Button (push) |
| Status | V10 | String | | Value display |
| CPU | V11 | Integer | 0-100 | Gauge |
| RAM | V12 | Integer | 0-100 | Gauge |
| Cmd | V13 | Integer | 0-6 | Menu |

Power can use any pin outside V10-V13. The menu values for Cmd are 1 lock, 2 sleep, 3 shut down, 4 restart, 5 cancel and 6 refresh.

Blynk's own online badge shows the ESP. The PC's state is in Status.

### 2. Settings

Copy the two example files and fill them in:

| Copy | To |
|---|---|
| `config.example.ini` | `config.ini` |
| `firmware/include/settings.example.h` | `firmware/include/settings.h` |

Both files need the same secret. Generate one with:

```
python -c "import secrets; print(secrets.token_hex(24))"
```

Git ignores the filled-in copies. Never commit them.

### 3. ESP8266

Connect the board by USB, then run:

```
cd firmware
pio run -e nodemcuv2 -t upload
```

Use `nodemcuv2` for a NodeMCU or Wemos D1 mini, and `esp01_1m` for an ESP-01.

### 4. PC

```
powershell -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe agent.py --dry-run
```

Press the buttons on the phone and check that the commands appear. Then stop the agent with Ctrl+C and make it start at login:

```
powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1
```

The log is in `agent.log`. The agent starts after you log in, so Status stays "PC off" at the Windows lock screen after a boot.

## Project layout

| Path | Contents |
|---|---|
| `agent.py` | PC agent |
| `firmware/` | ESP8266 firmware (PlatformIO) |
| `setup.ps1` | Creates the Python environment |
| `install_autostart.ps1` | Starts the agent at login |
| `old/` | First version, which connected the PC straight to Blynk |
