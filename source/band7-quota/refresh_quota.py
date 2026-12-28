#!/usr/bin/env python3
"""Refresh the Band 7 quota face from the dashboard collectors and push over Mac BLE.

The band has no network. When quota values change (or --force is given), this
repacks assets/quota.json inside dist/band7-quota.bin and pushes the updated
watchface directly from macOS over Bluetooth Low Energy via ble_push.py,
syncing the band's wall-clock time on every connection.
"""

import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIVE_QUOTA_PATH = ROOT / "dist" / "quota.json"
SENT_PATH = ROOT / "dist" / "last-sent.json"
PACKAGE_PATH = ROOT / "dist" / "band7-quota.bin"
BLE_PUSH = ROOT / "ble_push.py"
APP_SUPPORT = Path.home() / "Library" / "Application Support" / "RemoteEinkDashboard"
BLE_PYTHON = APP_SUPPORT / "band7-ble-venv" / "bin" / "python"
BLE_CONFIG = Path(os.environ.get("BAND7_BLE_CONFIG", str(APP_SUPPORT / "band7-ble.json")))
COLLECTOR = Path("/Users/sep/Developer/应用Apps/远程墨水看板RemoteEinkDashboard/collector")
NODE = "/opt/homebrew/bin/node"
SSH = "/usr/bin/ssh"
SSH_KEY = Path.home() / ".ssh" / "grok2api_server_ed25519"
SSH_HOST = "root@172.245.112.73"


def run(args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs)


def remaining(account, key):
    metric = account.get(key)
    if not isinstance(metric, dict):
        return None
    if isinstance(metric.get("remaining"), int):
        return max(0, min(100, metric["remaining"]))
    if isinstance(metric.get("used"), int):
        return max(0, min(100, 100 - metric["used"]))
    return None


def collect_local(script, extra_env=None):
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    completed = run([NODE, str(COLLECTOR / script), "--json"], env=env)
    payload = json.loads(completed.stdout)
    accounts = payload.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        raise RuntimeError(f"{script} returned no accounts")
    return accounts


def collect_deepseek():
    remote = r'''PYTHONIOENCODING=utf-8 python3 -c 'import json;s=json.load(open("/www/wwwroot/ai.hpqq.fun/.dashboard-data/state.json",encoding="utf-8"));a=(s.get("quota",{}).get("sources",{}).get("deepseek",{}).get("accounts") or [{}])[0];print(a.get("summary",""))' '''
    completed = run([
        SSH, "-i", str(SSH_KEY), "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=12",
        SSH_HOST, remote,
    ])
    summary = completed.stdout.strip()
    if summary.lower().startswith("balance "):
        summary = summary[8:].strip()
    while summary.startswith(("¥", "￥")):
        summary = summary[1:].strip()
    if not summary or summary == "--":
        raise RuntimeError("DeepSeek balance is empty")
    return summary


def collect_quota():
    claude = collect_local("push_cockpit_claude.mjs")[0]
    codex = collect_local("push_cockpit_codex.mjs")
    antigravity = collect_local("push_cockpit_antigravity.mjs")
    if len(codex) < 2:
        raise RuntimeError("Codex needs two accounts")
    ag_gemini = next((item for item in antigravity if item.get("name") == "AG Gemini"), antigravity[0])
    ag_five = remaining(ag_gemini, "five_hour")
    ag_seven = remaining(ag_gemini, "seven_day")
    if ag_five is None and ag_seven is None:
        raise RuntimeError("Antigravity Gemini quota is missing")
    return {
        "sample": False,
        "deepseek": collect_deepseek(),
        "claude": {"five_hour": remaining(claude, "five_hour"), "seven_day": remaining(claude, "seven_day")},
        "codex_s": {"five_hour": remaining(codex[0], "five_hour"), "seven_day": remaining(codex[0], "seven_day")},
        "codex_c": {"five_hour": remaining(codex[1], "five_hour"), "seven_day": remaining(codex[1], "seven_day")},
        "ag_gemini": {"five_hour": ag_five, "seven_day": ag_seven},
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def body(quota):
    return {key: value for key, value in quota.items() if key != "updated"}


def write_quota(quota):
    LIVE_QUOTA_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(quota, ensure_ascii=False, indent=2) + "\n"
    LIVE_QUOTA_PATH.write_text(text, encoding="utf-8")
    return text.encode("utf-8")


def pack(payload):
    if not PACKAGE_PATH.exists():
        raise RuntimeError("existing face package is missing")
    PACKAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = PACKAGE_PATH.with_suffix(".tmp")
    with zipfile.ZipFile(PACKAGE_PATH) as source, zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as output:
        replaced = False
        for info in source.infolist():
            data = payload if info.filename == "assets/quota.json" else source.read(info.filename)
            output.writestr(info, data)
            replaced = replaced or info.filename == "assets/quota.json"
    if not replaced:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("face package has no quota file")
    temporary.replace(PACKAGE_PATH)


def install_ble():
    if not BLE_CONFIG.is_file():
        return {"status": "unconfigured", "detail": f"missing {BLE_CONFIG}"}
    python_bin = str(BLE_PYTHON) if BLE_PYTHON.is_file() else sys.executable
    completed = subprocess.run(
        [python_bin, str(BLE_PUSH), str(PACKAGE_PATH)],
        text=True,
        capture_output=True,
        timeout=90,
    )
    stdout = completed.stdout.strip()
    if completed.returncode != 0:
        detail = completed.stderr.strip() or stdout or "ble_push failed"
        raise RuntimeError(detail)
    lines = [line for line in stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("ble_push returned empty output")
    return json.loads(lines[-1])


def main():
    force = "--force" in sys.argv
    quota = collect_quota()
    previous = {}
    if SENT_PATH.exists():
        previous = json.loads(SENT_PATH.read_text(encoding="utf-8"))
    changed = body(quota) != body(previous)
    if not changed and not force:
        print("unchanged")
        return 0
    payload = write_quota(quota)
    pack(payload)
    outcome = install_ble()
    status = outcome.get("status", "failed")
    if status == "installed":
        SENT_PATH.write_text(json.dumps(quota, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(status)
    print(json.dumps(outcome, ensure_ascii=False))
    print(json.dumps(body(quota), ensure_ascii=False))
    return 0 if status in {"installed", "away", "unconfigured"} else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.TimeoutExpired:
        print("ble push timed out")
        raise SystemExit(1)
    except Exception as error:
        print(f"refresh failed: {error}")
        raise SystemExit(1)
