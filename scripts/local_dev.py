"""Run Windows development servers against the local BiSheng Docker installation."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

SRC = Path(__file__).resolve().parents[1] / "src"
APPS = ["bisheng-backend", "bisheng-frontend"]
HOST = "127.0.0.1"


def backend_env(container, folder):
    mounts = {m["Destination"]: Path(m["Source"]) for m in container["Mounts"]}
    env = dict(item.split("=", 1) for item in container["Config"]["Env"]
               if item.startswith(("BS_", "BISHENG_")))
    keys = mounts[env["BS_SECRET_KEYS_FILE"]]
    if not keys.is_file():
        raise FileNotFoundError(keys)
    raw = mounts["/app/bisheng/config.yaml"].read_text(encoding="utf-8")
    for old, new in {
        "@mysql:3306/": "@127.0.0.1:13306/",
        "@redis:6379/": "@127.0.0.1:6379/",
        "http://openfga:8080": "http://127.0.0.1:8080",
        "host: milvus": "host: 127.0.0.1",
        "http://elasticsearch:9200": "http://127.0.0.1:9200",
    }.items():
        if old not in raw:
            raise ValueError(f"Unexpected Docker config, missing {old}")
        raw = raw.replace(old, new)
    env.update(BS_MINIO_ENDPOINT=HOST + ":9100", BS_MINIO_SHAREPOINT=HOST + ":9100")
    keyfile = folder / "keys.json"
    keyfile.write_bytes(keys.read_bytes())
    config = folder / "config.yaml"
    logs = Path(os.environ["LOCALAPPDATA"]) / "BiSheng" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    config.write_text(raw.replace("/app/data/", logs.as_posix() + "/"), encoding="utf-8")
    env.update(config=str(config), BS_SECRET_KEYS_FILE=str(keyfile), PYTHONUTF8="1")
    return {**os.environ, **env}


def run(check, folder):
    containers = json.loads(subprocess.check_output(["docker", "inspect", *APPS]))
    running = [c["Name"].lstrip("/") for c in containers if c["State"]["Running"]]
    env = backend_env(containers[0], folder)
    api, platform, client = (17860, 13001, 14001) if check else (7860, 3001, 4001)
    ui = dict(os.environ, VITE_API_PROXY_TARGET=f"http://{HOST}:{api}",
              VITE_MINIO_PROXY_TARGET=f"http://{HOST}:9100",
              VITE_WORKSPACE_PROXY_TARGET=f"http://{HOST}:{client}")
    processes = []
    try:
        if running and not check:
            subprocess.run(["docker", "stop", *running], check=True)
        cmd = [sys.executable, "-m", "uvicorn", "bisheng.main:app", "--host", HOST, "--port", str(api)]
        cmd.extend(["--reload", "--reload-dir", "bisheng", "--reload-dir", "bisheng_langchain"])
        processes.append(subprocess.Popen(cmd, cwd=SRC / "backend", env=env))
        for app, port in [("platform", platform), ("client", client)]:
            processes.append(subprocess.Popen(
                ["node", "node_modules/vite/bin/vite.js", "--host", HOST, "--strictPort", "--port", str(port)],
                cwd=SRC / "frontend" / app, env=ui))
        pending = [f"http://{HOST}:{api}/health", f"http://{HOST}:{platform}/",
                   f"http://{HOST}:{client}/workspace/", f"http://{HOST}:{platform}/health"]
        deadline = time.monotonic() + 360
        while True:
            if any(p.poll() is not None for p in processes):
                raise RuntimeError("A development server exited")
            if pending:
                if time.monotonic() > deadline:
                    raise TimeoutError(pending)
                try:
                    with urlopen(pending[0], timeout=3) as response:
                        if pending[0].endswith("/health") and json.load(response) != {"status": "OK"}:
                            raise RuntimeError(f"Unexpected health response from {pending[0]}")
                        if response.status == 200:
                            print("OK", pending.pop(0), flush=True)
                except (URLError, TimeoutError, ConnectionError):
                    pass
            elif check:
                return
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(processes):
            if p.poll() is None:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], check=False)
                p.wait(timeout=10)
        if running and not check:
            subprocess.run(["docker", "start", *running], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bisheng-") as tmp:
        run(sys.argv[1] == "check", Path(tmp))
