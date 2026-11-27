#!/usr/bin/env python3
"""Manually run real Chromium layout checks on the public portfolio checkout."""
import base64
import functools
import http.server
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import threading
import time
from urllib.request import Request, build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ["PORTFOLIO_SCREENSHOT_DIR"])
OUT.mkdir(parents=True, exist_ok=True)
WIDTHS = [(1440, 900), (768, 1024), (390, 844), (320, 640)]
chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
driver = shutil.which("chromedriver")
if not driver and os.environ.get("CHROMEWEBDRIVER"):
    candidate = Path(os.environ["CHROMEWEBDRIVER"])
    candidate = candidate / "chromedriver" if candidate.is_dir() else candidate
    if candidate.is_file():
        driver = str(candidate)
if not chrome or not driver:
    raise RuntimeError("The hosted runner needs preinstalled Chrome and ChromeDriver.")

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

server = http.server.ThreadingHTTPServer(
    ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT))
)
threading.Thread(target=server.serve_forever, daemon=True).start()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    driver_port = sock.getsockname()[1]
proc = subprocess.Popen(
    [driver, f"--port={driver_port}", "--allowed-ips=127.0.0.1"],
    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT
)
opener = build_opener(ProxyHandler({}))
base = f"http://127.0.0.1:{driver_port}"

def request(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    with opener.open(Request(base + path, data=data, method=method,
                            headers={"Content-Type": "application/json"}), timeout=30) as r:
        return json.load(r)["value"]

session = None
try:
    for _ in range(60):
        try:
            if request("GET", "/status").get("ready"):
                break
        except OSError:
            pass
        if proc.poll() is not None:
            raise RuntimeError("ChromeDriver exited before startup.")
        time.sleep(0.25)
    else:
        raise RuntimeError("ChromeDriver did not become ready.")
    result = request("POST", "/session", {"capabilities": {"alwaysMatch": {
        "browserName": "chrome",
        "goog:chromeOptions": {"binary": chrome, "args": [
            "--headless=new", "--disable-dev-shm-usage", "--no-sandbox",
            "--disable-background-networking", "--disable-extensions"
        ]}
    }}})
    session = result["sessionId"]
    print("Chrome:", result.get("capabilities", {}).get("browserVersion"), flush=True)
    prefix = "/session/" + session
    def cdp(cmd, params):
        return request("POST", prefix + "/goog/cdp/execute", {"cmd": cmd, "params": params})
    def js(code):
        return request("POST", prefix + "/execute/sync", {"script": code, "args": []})
    cdp("Network.enable", {})
    cdp("Network.setBlockedURLs", {"urls": ["https://*"]})
    for width, height in WIDTHS:
        cdp("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False
        })
        request("POST", prefix + "/url", {"url": f"http://127.0.0.1:{server.server_port}/index.html"})
        request("POST", prefix + "/execute/async", {"script": """
            const done=arguments[arguments.length-1];
            for (const img of document.images) img.loading='eager';
            Promise.all([...document.images].map(img=>img.decode().catch(()=>null)))
              .then(()=>document.fonts.ready).then(()=>done(true));
        """, "args": []})
        info = js("""
            const covers=[...document.querySelectorAll('.project-cover')];
            const rect=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
            return {
              viewport:innerWidth, clientWidth:document.documentElement.clientWidth, scrollWidth:document.documentElement.scrollWidth,
              cards:document.querySelectorAll('.project').length,
              images:[...document.images].map(i=>({src:i.getAttribute('src'),
                loaded:i.complete && i.naturalWidth>0,
                natural:[i.naturalWidth,i.naturalHeight],rect:rect(i),
                fit:getComputedStyle(i).objectFit})),
              covers:covers.map(e=>rect(e)),
              missingAnchors:[...document.querySelectorAll('a[href^="#"]')].filter(a=>
                !document.getElementById(a.getAttribute('href').slice(1))).length
            };
        """)
        print(json.dumps({"width":width, **info}), flush=True)
        assert info["viewport"] == width and info["scrollWidth"] <= info["clientWidth"] + 1, "Horizontal overflow"
        assert info["cards"] == 8 and len(info["images"]) == 4, "Missing cards or images"
        assert all(i["loaded"] for i in info["images"]), "Image did not load"
        assert info["missingAnchors"] == 0, "Missing navigation target"
        assert len(info["covers"]) == 3, "Missing mod cover"
        for r in info["covers"]:
            assert r[2] > 0 and abs(r[2]/r[3] - 4/3) < 0.015, "Wrong cover aspect ratio"
        for i in info["images"][1:]:
            assert i["natural"] == [960,720] and i["fit"] == "contain", "Wrong image or crop"
            assert abs(i["rect"][2]/i["rect"][3] - 4/3) < 0.015, "Distorted displayed cover"
        if width == 1440:
            assert max(r[1] for r in info["covers"])-min(r[1] for r in info["covers"]) < 1, "Desktop covers are not aligned"
        metrics = cdp("Page.getLayoutMetrics", {})["cssContentSize"]
        png = cdp("Page.captureScreenshot", {
            "format":"png", "fromSurface":True, "captureBeyondViewport":True,
            "clip":{"x":0,"y":0,"width":width,"height":math.ceil(metrics["height"]),"scale":1}
        })
        (OUT/f"portfolio-{width}px.png").write_bytes(base64.b64decode(png["data"]))
        print(f"PASS: {width}px responsive layout and screenshot", flush=True)
finally:
    if session:
        try:
            request("DELETE", "/session/" + session)
        except Exception:
            pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    server.shutdown()
