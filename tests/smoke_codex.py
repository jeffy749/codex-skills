"""Verify both installation paths with Codex CLI. No model calls or user configuration writes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading


ROOT = Path(__file__).resolve().parents[1]
SKILLS = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
PLUGIN = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))["name"]
MARKET = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))["name"]


def skills_list(cli, cwd, env):
    messages = [
        {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "skill-test", "version": "1.0"}}},
        {"method": "initialized", "params": {}},
        {"id": 2, "method": "skills/list", "params": {"cwds": [str(cwd)], "forceReload": True}},
    ]
    with subprocess.Popen([cli, "app-server", "--listen", "stdio://"], cwd=cwd, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8") as server:
        timeout = threading.Timer(25, server.kill)
        timeout.start()
        try:
            for msg in messages:
                server.stdin.write(json.dumps(msg) + "\n")
            server.stdin.flush()
            for line in server.stdout:
                reply = json.loads(line)
                if reply.get("id") == 2:
                    if "error" in reply:
                        raise RuntimeError(reply["error"])
                    return reply["result"]["data"][0]
            raise RuntimeError("未收到 skills/list 响应")
        finally:
            server.stdin.close()
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.kill()
            timeout.cancel()


def check(cli, bundled):
    with tempfile.TemporaryDirectory(prefix="codex-skill-test-") as tmp:
        home = Path(tmp).resolve()
        cwd = home / "workspace"
        cwd.mkdir()
        (home / ".codex").mkdir()
        (home / "tmp").mkdir()
        env = {"HOME": str(home), "CODEX_HOME": str(home / ".codex"), "TMPDIR": str(home / "tmp"),
               "PATH": os.environ["PATH"], "LANG": "en_US.UTF-8"}
        plugin_id = f"{PLUGIN}@{MARKET}" if bundled else None
        if bundled:
            package = home / "package"
            shutil.copytree(ROOT / "skills", package / "skills")
            shutil.copytree(ROOT / ".agents/plugins", package / ".agents/plugins")
            shutil.copy2(ROOT / "plugin.json", package)
            for args in (["marketplace", "add", str(package)], ["add", plugin_id]):
                subprocess.run([cli, "plugin", *args, "--json"], cwd=cwd, env=env,
                               check=True, timeout=30, stdout=subprocess.PIPE)
        else:
            shutil.copytree(ROOT / "skills", home / ".agents/skills")

        result = skills_list(cli, cwd, env)
        if result["errors"]:
            raise RuntimeError(result["errors"])
        entries = [s for s in result["skills"] if s["scope"] != "system"]
        expected = {f"{PLUGIN}:{name}" if bundled else name for name in SKILLS}
        if len(entries) != len(expected) or {s["name"] for s in entries} != expected:
            raise RuntimeError(f"技能发现结果不符：{[s['name'] for s in entries]}")
        for item in entries:
            info = item.get("interface") or {}
            path = Path(item["path"])
            if not (item["enabled"] and item.get("pluginId") == plugin_id and item["description"]
                    and info.get("displayName") and info.get("shortDescription") and info.get("defaultPrompt")
                    and path.is_file() and home in path.parents):
                raise RuntimeError(f"技能加载不完整：{item['name']}")
            source = ROOT / "skills" / item["name"].split(":")[-1]
            for file in source.rglob("*"):
                if file.is_file() and (path.parent / file.relative_to(source)).read_bytes() != file.read_bytes():
                    raise RuntimeError(f"资源不一致：{file.name}")
        print(f"{'插件' if bundled else '独立技能'}：{len(entries)} 个已启用，资源一致，加载错误 0。")


if __name__ == "__main__":
    codex = shutil.which("codex")
    if not codex:
        raise SystemExit("请先在 PATH 中提供 Codex CLI")
    check(codex, bundled=False)
    check(codex, bundled=True)
