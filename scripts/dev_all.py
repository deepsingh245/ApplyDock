"""One terminal for local development: the helper, the Vite dev server (5173) and an ngrok tunnel to 5173.

    py -3 scripts/dev_all.py              # all three
    py -3 scripts/dev_all.py --no-ngrok   # helper + web only

Output from each process is prefixed ([helper] [web] [ngrok]). Press Ctrl+C once to stop everything.
The pairing key line printed by the helper is repeated at the end of startup so it is easy to find.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB_PORT = 5173
# Optional: pin ngrok to one address (override with --ngrok-url or APPLYDOCK_NGROK_URL). It must be the domain
# shown under Domains in your ngrok dashboard (a free account gets exactly one). An address that is not yours is
# refused by ngrok, and if ngrok ends up on any other address this script stops it.
NGROK_URL = os.environ.get("APPLYDOCK_NGROK_URL", "https://uncreeping-yung-superthankfully.ngrok-free.dev")
MIN_PUBLIC_KEY_LENGTH = 24


def stream(name: str, process: subprocess.Popen, on_line=None) -> None:
    for line in process.stdout:  # type: ignore[union-attr]
        text = line.rstrip()
        if text:
            print(f"[{name}] {text}", flush=True)
            if on_line:
                on_line(text)


def start(name: str, command: list[str], on_line=None) -> subprocess.Popen:
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1"})
    threading.Thread(target=stream, args=(name, process, on_line), daemon=True).start()
    return process


def stop(process: subprocess.Popen) -> None:
    # npm and ngrok start child processes; /T ends the whole tree so no port stays busy.
    if process.poll() is None:
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)


def ngrok_url() -> str:
    """The public URL ngrok assigned, read from its local API (up to ~20 s while it connects)."""
    for _ in range(20):
        try:
            with urllib.request.urlopen("http://127.0.0.1:4040/api/tunnels", timeout=2) as reply:
                tunnels = json.load(reply).get("tunnels", [])
            for tunnel in tunnels:
                if tunnel.get("public_url", "").startswith("https://"):
                    return tunnel["public_url"]
        except Exception:
            pass
        time.sleep(1)
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-ngrok", action="store_true", help="do not start the ngrok tunnel")
    parser.add_argument("--ngrok-url", default=NGROK_URL, help="the only public address ngrok may use, taken from your ngrok dashboard > Domains (default: any)")
    args = parser.parse_args()

    npm = shutil.which("npm")
    if not npm:
        print("npm was not found. Install Node.js 22+ first.")
        return 1
    if not (ROOT / "web" / "node_modules").is_dir():
        print("Installing web dependencies (first run only)...", flush=True)
        subprocess.run([npm, "--prefix", "web", "ci", "--no-audit", "--no-fund"], cwd=ROOT, check=True)

    key_line = []
    processes = {
        "helper": start("helper", [sys.executable, "server.py"], lambda text: key_line.append(text) if text.startswith("Pairing key:") else None),
        "web": start("web", [npm, "--prefix", "web", "run", "dev"]),
    }
    ngrok = None if args.no_ngrok else shutil.which("ngrok")
    if not args.no_ngrok and not ngrok:
        print("ngrok was not found on PATH; continuing without a tunnel.", flush=True)
    if ngrok:
        processes["ngrok"] = start("ngrok", [ngrok, "http", str(WEB_PORT), *([f"--url={args.ngrok_url}"] if args.ngrok_url else []), "--log", "stdout", "--log-format", "term"])

    time.sleep(3)
    print("\n" + "=" * 60, flush=True)
    print(f"  Web (dev):  http://localhost:{WEB_PORT}/", flush=True)
    if key_line:
        print(f"  {key_line[0]}", flush=True)
    if ngrok:
        key = key_line[0].split(":", 1)[1].strip() if key_line else ""
        if len(key) < MIN_PUBLIC_KEY_LENGTH:
            print(f"  REFUSING TO PUBLISH: the pairing key is only {len(key)} characters. Anyone who finds the ngrok address could guess it", flush=True)
            print("  and read or change your data. Set a long random pairing_key in data/config.json, restart, then run again.", flush=True)
            print('  Generate one with:  py -3 -c "import secrets; print(secrets.token_urlsafe(32))"', flush=True)
            stop(processes.pop("ngrok"))
            ngrok = None
    if ngrok:
        url = ngrok_url()
        wanted = args.ngrok_url.rstrip("/")
        if wanted and url.rstrip("/") != wanted:
            print(f"  ngrok is NOT on {wanted} (got: {url or 'nothing'}). Stopping so nothing runs on another address.", flush=True)
            print("  Check that the domain is reserved in your ngrok account (dashboard > Domains) and that you are logged in.", flush=True)
            for process in processes.values():
                stop(process)
            return 1
        print(f"  Public:     {url}", flush=True)
    print("  Press Ctrl+C to stop everything.", flush=True)
    print("=" * 60 + "\n", flush=True)

    try:
        while True:
            for name, process in processes.items():
                if process.poll() is not None:
                    print(f"[{name}] exited with code {process.returncode}; stopping the rest.", flush=True)
                    return process.returncode or 1
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping...", flush=True)
        return 0
    finally:
        for process in processes.values():
            stop(process)


if __name__ == "__main__":
    sys.exit(main())
