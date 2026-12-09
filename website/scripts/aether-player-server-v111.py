#!/usr/bin/env python3
"""V1.11 isolated loopback player, using V1.10 verified staged configuration."""
import argparse
import importlib.util
from functools import partial
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
from urllib.parse import urlsplit

def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

player = load("player_v17", "aether-player-server-v17.py")
remote = load("remote_v110", "aether-remote-config-v110.py")
validate_v17 = player.validate_batch

def validate_batch(batch):
    if not isinstance(batch, dict) or batch.get("engineVersion") != "1.11":
        raise ValueError("V1.11 required")
    validate_v17({**batch, "engineVersion": "1.7"})
    return batch

# This module instance is private to the V1.11 process; no changes to V1.7 files.
player.validate_batch = validate_batch

class Handler(player.Handler):
    def send_head(self):
        path = urlsplit(self.path).path
        if path != "/__aether/live-config":
            return super().send_head()
        if not self.allowed():
            self.send_error(403, "Local origin required")
            return None
        try:
            config = remote.load_local(self.server.config_path, self.server.device_id)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
            self.send_error(503, "Verified configuration unavailable")
            return None
        self.json_response(config)
        return None

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", type=Path, required=True)
    p.add_argument("--data-directory", type=Path, required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--port", type=int, default=8097)
    a = p.parse_args()
    root, data, config = a.directory.resolve(), a.data_directory.resolve(), a.config.resolve()
    if not (root / "display/enterprise-v111/index.html").is_file():
        p.error("Build the V1.11 page first")
    if data.is_relative_to(root) or root.is_relative_to(data) or config.is_relative_to(root):
        p.error("Keep data and configuration outside the web root")
    if not remote.m.valid_id(a.device) or not 1024 <= a.port <= 65535:
        p.error("Invalid device or port")
    remote.load_local(config, a.device)
    os.umask(0o077)
    with ThreadingHTTPServer(("127.0.0.1", a.port), partial(Handler, directory=str(root))) as server:
        server.config_path = config
        server.device_id = a.device
        server.telemetry_log = player.BoundedLog(data)
        print(f"Aether V1.11: http://127.0.0.1:{a.port}/display/enterprise-v111/", flush=True)
        server.serve_forever()

if __name__ == "__main__":
    main()
