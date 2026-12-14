"""Print the Yahoo login cookie header (A1, A3, T, Y) from a running Chrome.

Chrome must be started with --remote-debugging-port (default 9333) and be
signed in to Yahoo. The output is a secret: pipe it, never display it.

    python3 scripts/tokens/yahoo_cookies_from_chrome.py [port]

Needs the `websockets` package.
"""
import asyncio
import json
import sys
import urllib.request

import websockets

WANTED = ("A1", "A3", "T", "Y")


async def _cookies(port: int):
    info = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version"))
    async with websockets.connect(info["webSocketDebuggerUrl"], max_size=50_000_000) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Storage.getCookies"}))
        while True:
            msg = json.loads(await ws.recv())
            if msg.get("id") == 1:
                return msg["result"]["cookies"]


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9333
    found = {c["name"]: c["value"] for c in asyncio.run(_cookies(port))
             if c["domain"] in (".yahoo.com", "yahoo.com") and c["name"] in WANTED}
    missing = [n for n in WANTED if n not in found]
    if missing:
        sys.exit(f"Missing Yahoo cookies {missing}; is this Chrome signed in to Yahoo?")
    sys.stdout.write("; ".join(f"{n}={found[n]}" for n in WANTED))


if __name__ == "__main__":
    main()
