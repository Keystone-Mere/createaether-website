#!/usr/bin/env python3
"""Loopback-only Royal Albert Dock V1.5 evidence recorder (stdlib only)."""
import argparse
import datetime as dt
import hashlib
import hmac
import http.server
import json
import math
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import statistics
import subprocess
import threading
import time
from urllib.parse import urlsplit

APPROVED_ASSET = "8db7e6a69c1b619da7791b7956013c26667bacf3d4cb5b353810357ad164e32f"
SCENE = "scene-lab/royal-albert-dock/index.html"
ASSET = "scene-lab/royal-albert-dock/royal-albert-dock-background.webp"
MAX_BODY = 16384
EXPECTED_INTERVAL = 5
MAX_GAP = 15

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()

def read_text(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None

def system_sample(output):
    mem = {}
    text = read_text("/proc/meminfo")
    if text:
        for line in text.splitlines():
            match = re.match(r"^(MemTotal|MemAvailable|SwapTotal|SwapFree):\s+(\d+) kB", line)
            if match:
                mem[match[1]] = int(match[2])
    temp = read_text("/sys/class/thermal/thermal_zone0/temp")
    try:
        temp = int(temp) / 1000
    except (ValueError, TypeError):
        temp = None
    try:
        load = list(os.getloadavg())
    except (OSError, AttributeError):
        load = None
    throttled = None
    if shutil.which("vcgencmd"):
        try:
            result = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True, text=True, timeout=2, check=True)
            match = re.fullmatch(r"throttled=(0x[0-9a-fA-F]+)", result.stdout.strip())
            if match:
                throttled = int(match[1], 16)
        except (OSError, subprocess.SubprocessError):
            pass
    return {"receivedUtc": utc(), "platform": platform.system(), "tempC": temp,
            "throttled": throttled, "loadAvg": load, "memAvailableKiB": mem.get("MemAvailable"),
            "memTotalKiB": mem.get("MemTotal"),
            "swapUsedKiB": mem["SwapTotal"]-mem["SwapFree"] if "SwapTotal" in mem and "SwapFree" in mem else None,
            "diskFreeBytes": shutil.disk_usage(output).free,
            "bootId": read_text("/proc/sys/kernel/random/boot_id")}

def valid_sample(s):
    if not isinstance(s, dict) or s.get("schema") != 1 or s.get("scene") != "royal-albert-dock" or s.get("version") != "1.5":
        raise ValueError("wrong schema, scene or version")
    sid = s.get("sessionId")
    if not isinstance(sid, str) or not re.fullmatch(r"[a-zA-Z0-9-]{1,100}", sid):
        raise ValueError("invalid session id")
    timestamp = s.get("timestamp")
    if not isinstance(timestamp, str) or len(timestamp) > 48:
        raise ValueError("invalid timestamp")
    stamp = dt.datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    integer_bounds = {
        "sequence": (1, 10**9), "windowMs": (1, 10**10), "frames": (1, 10**7),
        "completedFrames": (0, 10**10), "canvasWidth": (1, 850), "canvasHeight": (1, 480),
        "rain": (0, 100), "rainStrokes": (0, 380), "ripples": (0, 1000),
        "rippleIntensity": (0, 100), "vapour": (0, 25), "vapourIntensity": (0, 100),
        "time": (0, 100), "overcast": (0, 100), "wind": (-100, 100),
        "lights": (0, 30), "reflections": (0, 6)}
    numeric_bounds = {"fps": (0, 2000), "frameP95Ms": (0, 10**10), "worstGapMs": (0, 10**10),
                      "drawMeanMs": (0, 10**7), "drawP95Ms": (0, 10**7)}
    for key, (lo, hi) in integer_bounds.items():
        val = s.get(key)
        if type(val) is not int or not lo <= val <= hi:
            raise ValueError("invalid " + key)
    for key, (lo, hi) in numeric_bounds.items():
        val = s.get(key)
        if type(val) not in (int, float) or not math.isfinite(val) or not lo <= val <= hi:
            raise ValueError("invalid " + key)
    heap = s.get("heapMiB")
    if heap is not None and (type(heap) not in (int, float) or not math.isfinite(heap) or not 0 <= heap <= 10**7):
        raise ValueError("invalid heapMiB")
    if type(s.get("showcase")) is not bool or type(s.get("inspection")) is not bool:
        raise ValueError("invalid state")
    if s["showcase"]:
        if type(s.get("cycle")) is not int or not 1 <= s["cycle"] <= 10**8 or type(s.get("phase")) is not int or not 0 <= s["phase"] < 90:
            raise ValueError("invalid showcase cycle or phase")
    elif s.get("cycle") is not None or s.get("phase") is not None:
        raise ValueError("manual mode has a cycle or phase")
    if s.get("visibility") not in ("visible", "hidden", "prerender", None):
        raise ValueError("invalid visibility")
    if not isinstance(s.get("label"), str) or len(s["label"]) > 100:
        raise ValueError("invalid label")
    expected = {"schema", "scene", "version", "sessionId", "timestamp", "heapMiB", "showcase", "inspection",
                "cycle", "phase", "visibility", "label"} | set(integer_bounds) | set(numeric_bounds)
    if set(s) != expected:
        raise ValueError("unexpected sample fields")
    return s

def append_record(path, record):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n")
        f.flush()
        os.fsync(f.fileno())

def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)

class Recorder:
    def __init__(self, output, seconds):
        self.output, self.seconds = output, seconds
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.Lock()
        self.start = None
        self.start_utc = None
        self.sessions = {}
        self.accepted = self.duplicates = self.invalid = 0
        self.sequence_gaps = 0
        self.system_write_failures = 0
        self.finished = False
        self.browser_file = output / "browser.ndjson"
        self.system_file = output / "system.ndjson"
        self.browser_file.touch(exist_ok=False)
        self.system_file.touch(exist_ok=False)

    def add(self, sample, dropped):
        valid_sample(sample)
        if type(dropped) is not int or not 0 <= dropped <= 10**9:
            raise ValueError("invalid dropped count")
        with self.lock:
            if self.finished:
                raise RuntimeError("recording is complete")
            now = time.monotonic()
            if self.start is not None and now - self.start >= self.seconds:
                raise RuntimeError("recording is complete")
            sid, seq = sample["sessionId"], sample["sequence"]
            previous = self.sessions.get(sid)
            digest = hashlib.sha256(json.dumps(sample, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            if previous:
                prev_seq, prev_hash = previous
                if seq == prev_seq and hmac.compare_digest(digest, prev_hash):
                    self.duplicates += 1
                    return "duplicate"
                if seq <= prev_seq:
                    raise ValueError("out-of-order or conflicting sample")
            elif len(self.sessions) >= 100:
                raise ValueError("too many renderer sessions")
            first = self.start is None
            started = now if first else self.start
            received = utc()
            record = {"receivedUtc": received, "elapsedSeconds": round(now-started, 3),
                      "clientDropped": dropped, "sample": sample}
            append_record(self.browser_file, record)
            if first:
                self.start = now
                self.start_utc = received
            self.sequence_gaps += seq - (previous[0] if previous else 0) - 1
            self.sessions[sid] = (seq, digest)
            self.accepted += 1
            return "accepted"

    def remaining(self):
        with self.lock:
            return None if self.start is None else max(0, self.seconds-(time.monotonic()-self.start))

    def mark_invalid(self):
        with self.lock:
            self.invalid += 1

    def status(self):
        with self.lock:
            elapsed = 0 if self.start is None else min(self.seconds,time.monotonic()-self.start)
            return {"accepted": self.accepted, "sessions": len(self.sessions), "elapsedSeconds": round(elapsed, 1),
                    "durationSeconds": self.seconds, "started": self.start is not None, "finished": self.finished}

def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered)*p)-1)]

def summarize(rec, reason):
    fps, intervals, heaps, gaps, temps, memory, throttled, worst_render, sample_windows = [], [], [], [], [], [], [], [], []
    system_count = 0
    previous = None
    inspection = nonshowcase = hidden = client_drops = 0
    phases = set()
    with rec.browser_file.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line); s = row["sample"]
            t = row["elapsedSeconds"]
            fps.append(s["fps"]); intervals.append(s["frameP95Ms"]);worst_render.append(s["worstGapMs"]);sample_windows.append(s["windowMs"])
            if s["heapMiB"] is not None: heaps.append(s["heapMiB"])
            if previous is not None: gaps.append(t-previous)
            previous = t
            inspection += int(s["inspection"]); nonshowcase += int(not s["showcase"])
            hidden += int(s["visibility"] != "visible")
            client_drops += row["clientDropped"]
            if s["phase"] is not None: phases.add(s["phase"])
    with rec.system_file.open(encoding="utf-8") as f:
        for line in f:
            s = json.loads(line);system_count+=1
            if s["tempC"] is not None: temps.append(s["tempC"])
            if s["memAvailableKiB"] is not None: memory.append(s["memAvailableKiB"])
            if s["throttled"] is not None: throttled.append(s["throttled"])
    status = rec.status()
    duration = status["elapsedSeconds"]
    if previous is not None: gaps.append(max(0,duration-previous))
    expected = rec.seconds / EXPECTED_INTERVAL
    gate = (reason == "duration_reached" and rec.accepted >= expected*.90 and len(rec.sessions)==1
            and rec.sequence_gaps==0 and max(gaps,default=MAX_GAP+1)<=MAX_GAP
            and inspection==0 and nonshowcase==0 and hidden==0 and client_drops==0 and rec.invalid==0)
    return {"reason": reason, "durationTargetSeconds": rec.seconds, "elapsedSeconds": duration,
            "startUtc": rec.start_utc, "endUtc": utc(), "accepted": rec.accepted, "sessions": len(rec.sessions),
            "duplicates":rec.duplicates, "invalid":rec.invalid, "sequenceGaps":rec.sequence_gaps,
            "clientDrops":client_drops, "inspectionSamples":inspection, "manualSamples":nonshowcase,
            "notVisibleSamples":hidden, "phasesObserved":sorted(phases), "maxArrivalGapSeconds":max(gaps,default=None),
            "fpsMedian":statistics.median(fps) if fps else None, "fpsP05":percentile(fps,.05),
            "p95OfWindowFrameP95Ms":percentile(intervals,.95),"worstRendererGapMs":max(worst_render,default=None),"maxSampleWindowMs":max(sample_windows,default=None),
            "systemSamples":system_count,"systemWriteFailures":rec.system_write_failures,
            "heapMiBFirst":heaps[0] if heaps else None, "heapMiBLast":heaps[-1] if heaps else None,
            "heapMiBMax":max(heaps,default=None), "tempCMax":max(temps,default=None),
            "memAvailableKiBMin":min(memory,default=None), "throttleValues":sorted(set(throttled)),
            "recordingCoverageGate": bool(gate),
            "note":"Coverage gate is not a hardware performance or commercial acceptance decision."}

WRAPPER = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Aether Royal Albert Dock validation</title><style>html,body{margin:0;background:#05090e;color:white;overflow:hidden;font:14px system-ui}iframe{position:fixed;inset:0;width:100%;height:100%;border:0}#status{position:fixed;right:12px;top:12px;padding:8px 12px;border-radius:6px;background:#101820dc;color:#dce9d6;z-index:1;max-width:70vw}</style></head><body><iframe id="scene" title="Royal Albert Dock validation scene"></iframe><div id="status" role="status">Waiting for first sample…</div><script src="/__aether_recorder.js"></script></body></html>"""

def wrapper_js(token, debug):
    source = "/scene-lab/royal-albert-dock/?player=1&quality=pi4&showcase=1&metrics=1" + ("&debug=1" if debug else "")
    return f"const TOKEN={json.dumps(token)}, SOURCE={json.dumps(source)};\n" + """
const scene=document.querySelector('#scene'),status=document.querySelector('#status');
const queue=[];let running=false,dropped=0,done=false,lastAck=0,accepted=0;
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function drain(){
 if(running||done)return;running=true;
 try{
  while(queue.length&&!done){
   const item=queue[0];let saved=false;
   for(let attempt=0;attempt<3;attempt++){
    try{
     const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),7000);
     let response;try{response=await fetch('/__aether_sample',{method:'POST',headers:{'Content-Type':'application/json','X-Aether-Token':TOKEN},body:JSON.stringify(item),signal:controller.signal});}finally{clearTimeout(timer);}
     if(response.status===410){done=true;status.textContent='Recording complete. Evidence is on disk.';scene.remove();return;}
     if(!response.ok)throw Error('HTTP '+response.status);
     const reply=await response.json();accepted=reply.accepted;lastAck=Date.now();
     status.textContent='Recording '+accepted+' samples · cycle '+item.sample.cycle+' · '+item.sample.label;
     saved=true;break;
    }catch(e){status.textContent='Recorder retry '+(attempt+1)+' · '+String(e);await pause(500*(attempt+1));}
   }
   queue.shift();if(!saved)dropped+=1+(item.dropped||0);
  }
 }finally{running=false;}
}
window.addEventListener('message',event=>{
 if(done||event.origin!==location.origin||event.source!==scene.contentWindow||event.data?.type!=='aether:research:sample')return;
 if(queue.length>=24){dropped++;return;}
 queue.push({sample:event.data.sample,dropped});dropped=0;void drain();
});
setInterval(()=>{if(!done&&lastAck&&Date.now()-lastAck>15000)status.textContent='No acknowledged sample for '+Math.round((Date.now()-lastAck)/1000)+' s';},3000);
scene.src=SOURCE;
"""

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(args[2].dist),**kwargs)
    def setup(self):
        self.request.settimeout(10)
        super().setup()
    def valid_host(self):
        return self.headers.get("Host") == self.server.origin.removeprefix("http://")
    def log_message(self, fmt, *args):
        # Static access logs would dominate evidence size; errors remain visible.
        if len(args)>1 and str(args[1]).startswith(("4","5")):
            super().log_message(fmt,*args)
    def send_bytes(self, status, content, mime, csp=None):
        self.send_response(status);self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(content)));self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        if csp:self.send_header("Content-Security-Policy",csp)
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(content)
    def do_GET(self):
        if not self.valid_host():self.send_error(403);return
        path=urlsplit(self.path).path
        if path=="/":
            self.send_bytes(200,WRAPPER.encode(),"text/html; charset=utf-8",
                "default-src 'self'; script-src 'self'; style-src 'unsafe-inline'; frame-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        elif path=="/__aether_recorder.js":
            self.send_bytes(200,wrapper_js(self.server.rec.token,self.server.debug).encode(),"text/javascript; charset=utf-8")
        else:
            target=Path(self.translate_path(self.path)).resolve()
            if target.is_dir():target=(target/"index.html").resolve()
            if not target.is_relative_to(self.server.dist) or not target.is_file():
                self.send_error(404);return
            if self.command=="HEAD":super().do_HEAD()
            else:super().do_GET()
    do_HEAD=do_GET
    def do_POST(self):
        if not self.valid_host() or self.path!="/__aether_sample" or self.headers.get("Origin")!=self.server.origin or not hmac.compare_digest(self.headers.get("X-Aether-Token","").encode(),self.server.rec.token.encode()):
            self.send_error(403);return
        try:
            if self.headers.get_content_type()!="application/json":raise ValueError("expected JSON")
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=MAX_BODY:raise ValueError("invalid length")
            def reject(_):raise ValueError("non-finite JSON")
            body=json.loads(self.rfile.read(size),parse_constant=reject)
            if not isinstance(body,dict) or set(body)!={"sample","dropped"}:raise ValueError("invalid envelope")
            disposition=self.server.rec.add(body["sample"],body["dropped"])
            response={"disposition":disposition,"accepted":self.server.rec.status()["accepted"]}
            self.send_bytes(200,json.dumps(response).encode(),"application/json")
        except RuntimeError:self.send_error(410)
        except (ValueError,TypeError,UnicodeError,OverflowError):
            self.server.rec.mark_invalid();self.send_error(400)
        except OSError:
            self.send_error(507)

class Server(http.server.ThreadingHTTPServer):
    daemon_threads=False
    def __init__(self, port, dist, rec, debug=False):
        self.dist=dist.resolve();self.rec=rec;self.debug=debug
        super().__init__(("127.0.0.1",port),Handler)
        self.origin=f"http://127.0.0.1:{self.server_port}"
        self.timeout=.5

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True,help="new evidence directory, must not exist")
    parser.add_argument("--seconds",type=int,default=3600)
    parser.add_argument("--port",type=int,default=8391)
    parser.add_argument("--debug",action="store_true")
    parser.add_argument("--commit",help="optional full source commit SHA for a separately copied build")
    args=parser.parse_args()
    if not 30<=args.seconds<=604800 or not 1024<=args.port<=65535:parser.error("seconds 30..604800; port 1024..65535")
    if args.commit and not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}",args.commit):parser.error("--commit must be a full commit SHA")
    dist=args.dist.resolve();output=args.output.resolve()
    if output.is_relative_to(dist):parser.error("evidence must be outside the served dist")
    if not (dist/SCENE).is_file() or not (dist/ASSET).is_file():parser.error("build scene and copy approved master image first")
    asset_hash=sha256(dist/ASSET)
    if asset_hash!=APPROVED_ASSET:parser.error("approved background SHA-256 mismatch: "+asset_hash)
    if shutil.disk_usage(output.parent if output.parent.exists() else Path.cwd()).free<512*1024*1024:
        parser.error("at least 512 MiB free required for evidence")
    output.mkdir(parents=True,exist_ok=False)
    rec=Recorder(output,args.seconds)
    try:
        commit=subprocess.run(["git","-C",str(Path(__file__).resolve().parent),"rev-parse","HEAD"],capture_output=True,text=True,check=True,timeout=3).stdout.strip()
    except (OSError,subprocess.SubprocessError):commit=None
    manifest=[]
    for item in sorted(dist.rglob("*")):
        if item.is_file():
            if not item.resolve().is_relative_to(dist):parser.error("build contains an external symlink")
            manifest.append({"path":item.relative_to(dist).as_posix(),"bytes":item.stat().st_size,"sha256":sha256(item)})
    write_json(output/"dist-manifest.json",manifest)
    with Server(args.port,dist,rec,args.debug) as server:
        write_json(output/"run.json",{"createdUtc":utc(),"commit":args.commit or commit,"localCommit":commit,"dist":str(dist),"assetSha256":asset_hash,"distManifestSha256":sha256(output/"dist-manifest.json"),
            "sceneHtmlSha256":sha256(dist/SCENE),"durationSeconds":args.seconds,"platform":platform.platform(),
            "hostname":platform.node(),"origin":server.origin,"debug":args.debug,"recorderVersion":"1.0",
            "quality":"pi4","showcase":True})
        stop=threading.Event()
        def system_worker():
            while not stop.is_set():
                try:append_record(rec.system_file,system_sample(output))
                except OSError as exc:
                    rec.system_write_failures+=1;print("System sample write failed:",exc,flush=True)
                stop.wait(30)
        worker=threading.Thread(target=system_worker,name="system-recorder");worker.start()
        print("Aether Dock recorder ready:",server.origin,flush=True)
        print("Evidence:",output,flush=True)
        print("Timer starts on first valid browser sample. Ctrl+C stops without claiming completion.",flush=True)
        reason="interrupted"
        try:
            while True:
                remaining=rec.remaining()
                if remaining is not None and remaining<=0:reason="duration_reached";break
                server.handle_request()
        except KeyboardInterrupt:pass
        finally:
            with rec.lock:rec.finished=True
            stop.set();worker.join()
    summary=summarize(rec,reason);write_json(output/"summary.json",summary)
    print(json.dumps(summary,indent=2),flush=True)

if __name__=="__main__":
    main()
