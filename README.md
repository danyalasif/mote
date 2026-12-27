# Mote

Local history for a Xiaomi Smart Air Purifier 4 Lite.

Xiaomi does not give a tool for long-term air data, and the official app is clunky for looking back over days or weeks. Mote reads the purifier on your local network, stores the readings on this computer, and shows a simple page with recent history.

## What it records

Every poll it saves:

- PM2.5
- Humidity and temperature
- Filter life and days left
- Power, mode, fault, and fan speed

The page shows the latest reading plus charts for 24 hours, 7 days, and 30 days.

## Download

Get the latest source from [Releases](https://github.com/danyalasif/mote/releases). Extract it, then follow the setup steps below.

## Requirements

- Python 3.11 or newer
- The purifier and this computer on the same Wi-Fi
- The purifier's local token

Mote talks to the device directly. It does not need the Xiaomi cloud after you have the token.

## Setup

```powershell
cd Z:\MyProjects\mote
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
pip install --pre "python-miio>=0.6.0.dev0"
copy config.example.toml config.toml
```

On Linux or macOS, use `source .venv/bin/activate` and `cp config.example.toml config.toml`.

Edit `config.toml`:

```toml
mac = "12:34:56:78:9A:BC"
ip = "192.168.1.50"
token = "0123456789abcdef0123456789abcdef"
poll_seconds = 60
port = 8080
```

- `token` is required. It is a 32-character hex string.
- Set `mac` if you want Mote to find the purifier when its address changes. `ip` is then optional.
- If you do not know the MAC, set `ip` instead.

`config.toml` and `mote.db` stay on this machine. They are gitignored.

## Get the token

The token is the device's local control key. Keep it private. Anyone on the same network who has it can talk to the purifier.

List the devices on your Xiaomi account:

```powershell
miiocli cloud --username YOUR_ACCOUNT list
```

If password login fails with a captcha, scan a QR code in the Xiaomi Home app instead:

```powershell
miiocli cloud --qr list
```

Copy the purifier token into `config.toml`. To find the current address on the LAN:

```powershell
miiocli discover
```

## Run

Start Mote from the project folder so it can find `config.toml` and write `mote.db` there:

```powershell
cd Z:\MyProjects\mote
.\.venv\Scripts\python.exe -m mote
```

Then open:

- This computer: http://127.0.0.1:8080
- Another device on the same Wi-Fi: the address Mote prints, such as `http://192.168.1.20:8080`

Stop it with Ctrl+C. History stays in `mote.db`.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_mote
```

## Notes

- The page is meant for the local network. It has no login.
- While the fan is off, the purifier can stop reporting PM2.5. Mote asks it to keep sending those readings.
- This build is for the Smart Air Purifier 4 Lite (`zhimi.airp.rmb1`).
