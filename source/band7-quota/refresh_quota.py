#!/usr/bin/env python3
"""Refresh the Band 7 quota face from the dashboard collectors.

The band has no network. A changed quota package is installed only when the
connected phone is already on the Mi Fitness face page. This does not open
menus or draw the lock pattern.
"""

import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
QUOTA_PATH = ROOT / "assets" / "quota.json"
SENT_PATH = ROOT / "dist" / "last-sent.json"
PACKAGE_PATH = ROOT / "dist" / "band7-quota.bin"
COLLECTOR = Path("/Users/sep/Developer/应用Apps/远程墨水看板RemoteEinkDashboard/collector")
LAUNCHER = Path("/Users/sep/Library/Application Support/RemoteEinkDashboard/push-cockpit.zsh")
NODE = "/opt/homebrew/bin/node"
ADB = "/opt/homebrew/bin/adb"
SSH = "/usr/bin/ssh"
SSH_KEY = Path.home() / ".ssh" / "grok2api_server_ed25519"
SSH_HOST = "root@172.245.112.73"
CACHE = "/sdcard/Android/data/com.mi.health/files/WatchFace/20430248282d0164e4e917478982339b"
LOG = "/sdcard/Android/data/com.mi.health/files/log/XiaomiFit.main.log"
PHONE_BIN = "/sdcard/Download/band7-quota.bin"
PHONE_SCRIPT = "/sdcard/Download/replace-face.sh"
OFFICIAL_SIZE = 164128


def run(args, **kwargs):
    return subprocess.run(args, check=True, text=True, capture_output=True, **kwargs)


def used(account, key):
    metric = account.get(key)
    if not isinstance(metric, dict) or not isinstance(metric.get("used"), int):
        return None
    return max(0, min(100, metric["used"]))


def cursor_email():
    for line in LAUNCHER.read_text(encoding="utf-8").splitlines():
        if line.startswith("export CURSOR_ACCOUNT_EMAIL="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("Cursor account selector is missing")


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
    if not summary or summary == "--":
        raise RuntimeError("DeepSeek balance is empty")
    return summary


def collect_quota():
    claude = collect_local("push_cockpit_claude.mjs")[0]
    codex = collect_local("push_cockpit_codex.mjs")
    cursor = collect_local("push_cockpit_cursor.mjs", {"CURSOR_ACCOUNT_EMAIL": cursor_email()})[0]
    if len(codex) < 2:
        raise RuntimeError("Codex needs two accounts")
    included = cursor.get("included_usage") or {}
    if not isinstance(included.get("used"), int):
        raise RuntimeError("Cursor usage is missing")
    return {
        "sample": False,
        "deepseek": collect_deepseek(),
        "claude": {"five_hour": used(claude, "five_hour"), "seven_day": used(claude, "seven_day")},
        "codex_s": {"five_hour": used(codex[0], "five_hour"), "seven_day": used(codex[0], "seven_day")},
        "codex_c": {"five_hour": used(codex[1], "five_hour"), "seven_day": used(codex[1], "seven_day")},
        "cursor": {"five_hour": None, "seven_day": included["used"]},
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def body(quota):
    return {key: value for key, value in quota.items() if key != "updated"}


def write_quota(quota):
    text = json.dumps(quota, ensure_ascii=False, indent=2) + "\n"
    QUOTA_PATH.write_text(text, encoding="utf-8")
    target = ROOT / "assets" / "smart-band-7" / "quota.json"
    if target.parent.exists():
        target.write_text(text, encoding="utf-8")
    return text.encode("utf-8")


def pack(payload):
    if not PACKAGE_PATH.exists():
        raise RuntimeError("existing face package is missing")
    PACKAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = PACKAGE_PATH.with_suffix(".tmp")
    with zipfile.ZipFile(PACKAGE_PATH) as source, zipfile.ZipFile(temporary, "w") as output:
        replaced = False
        for info in source.infolist():
            data = payload if info.filename == "assets/quota.json" else source.read(info.filename)
            output.writestr(info, data)
            replaced = replaced or info.filename == "assets/quota.json"
    if not replaced:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("face package has no quota file")
    temporary.replace(PACKAGE_PATH)


def adb(*args, check=True):
    completed = subprocess.run([ADB, *args], text=True, capture_output=True)
    if check and completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or "adb failed")
    return completed


def phone_ready():
    devices = adb("devices").stdout
    return any(line.endswith("\tdevice") for line in devices.splitlines())


def use_button():
    adb("shell", "input", "keyevent", "224")
    adb("shell", "svc", "power", "stayon", "usb")
    time.sleep(1)
    adb("shell", "uiautomator", "dump", "/sdcard/uidump.xml")
    xml = adb("shell", "cat", "/sdcard/uidump.xml").stdout
    if "绘制您的图案" in xml or "向上滑动解锁" in xml:
        return "locked", None
    if "表盘管理" not in xml and "G-功能" not in xml:
        return "away", None
    import re
    for node in re.findall(r"<node\b[^>]*>", xml):
        text = re.search(r'text="([^"]*)"', node)
        bounds = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        if not text or text.group(1) != "使用" or not bounds:
            continue
        x1, y1, x2, y2 = (int(bounds.group(i)) for i in range(1, 5))
        if y1 > 1000:
            return "ready", ((x1 + x2) // 2, (y1 + y2) // 2)
    return "away", None


def install():
    state, point = use_button()
    if state != "ready":
        adb("shell", "svc", "power", "stayon", "false")
        return state
    script = """#!/system/bin/sh
f=__CACHE__
src=__SRC__
end=$(( $(date +%s) + 35 ))
echo START $(date +%T) $(stat -c %s "$f") $(stat -c %s "$src")
while [ "$(date +%s)" -lt "$end" ]; do
  s=$(stat -c %s "$f" 2>/dev/null || echo 0)
  if [ "$s" = "__SIZE__" ]; then
    cp "$src" "$f"
    echo REPLACED $(date +%T) $(stat -c %s "$f")
  fi
done
echo END $(date +%T) $(stat -c %s "$f")
""".replace("__CACHE__", CACHE).replace("__SRC__", PHONE_BIN).replace("__SIZE__", str(OFFICIAL_SIZE))
    local_script = Path("/tmp/replace-face.sh")
    local_script.write_text(script, encoding="utf-8")
    adb("push", str(PACKAGE_PATH), PHONE_BIN)
    adb("push", str(local_script), PHONE_SCRIPT)
    log_before = int(adb("shell", "wc", "-c", LOG).stdout.split()[0])
    proc = subprocess.Popen([ADB, "shell", "sh", PHONE_SCRIPT], stdout=subprocess.PIPE, text=True)
    time.sleep(0.4)
    adb("shell", "input", "tap", str(point[0]), str(point[1]))
    output, _ = proc.communicate(timeout=45)
    adb("shell", "rm", "-f", PHONE_SCRIPT)
    adb("shell", "svc", "power", "stayon", "false")
    if "REPLACED" not in output:
        return "missed"
    fresh = adb("shell", "tail", "-c", f"+{log_before}", LOG).stdout
    if "installFace onStop: 0" not in fresh or "onInstallRet: 100" not in fresh:
        return "rejected"
    size = adb("shell", "stat", "-c", "%s", CACHE).stdout.strip()
    if size != str(PACKAGE_PATH.stat().st_size):
        return "mismatch"
    return "installed"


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
    if not phone_ready():
        print("packed; phone not connected")
        return 0
    result = install()
    if result == "installed":
        SENT_PATH.write_text(json.dumps(quota, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(result)
    print(json.dumps(body(quota), ensure_ascii=False))
    return 0 if result in {"installed", "locked", "away"} else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.TimeoutExpired:
        subprocess.run([ADB, "shell", "svc", "power", "stayon", "false"], check=False)
        print("install timed out")
        raise SystemExit(1)
    except Exception as error:
        subprocess.run([ADB, "shell", "svc", "power", "stayon", "false"], check=False)
        print(f"refresh failed: {error}")
        raise SystemExit(1)
