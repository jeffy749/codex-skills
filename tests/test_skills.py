"""Offline regression tests. All writes and ledger operations stay in a temporary directory."""
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILLS = Path(__file__).resolve().parents[1] / "skills"


class SkillTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="技能测试 ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.ledger = self.work / "独立账本"
        self.env = dict(os.environ, HOME=str(self.work), CODEX_HOME=str(self.work / ".codex"),
                        TASTE_EYE_HOME=str(self.ledger), LC_ALL="C")

    def call(self, script, *args, data=b"", fail=False):
        path = SKILLS / script
        run = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", path, *args],
                             input=data, capture_output=True, timeout=10, cwd=self.work, env=self.env)
        if fail:
            self.assertNotEqual(run.returncode, 0)
            return run.stderr.decode("utf-8")
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf-8"))
        return json.loads(run.stdout)

    def test_interaction_paths_and_export(self):
        script = "app-anatomy/scripts/trace.py"
        sample = SKILLS / "app-anatomy/assets/example.json"
        page = self.work / "交互 推演.html"
        report = self.call(script, "--html", page, "--", sample)
        self.assertEqual(report, self.call(script, "-", data=sample.read_bytes()))
        (self.work / "-").write_bytes(sample.read_bytes())
        self.assertEqual(report, self.call(script, "./-"))
        self.assertIsNone(report["observed"]["shortest_actions"])
        self.assertEqual(report["full"]["shortest_actions"], ["恢复上一轮"])
        self.assertEqual(report["full"]["no_route_to_goal"], ["clear", "committed"])
        original = page.read_bytes()
        self.call(script, "--html", page, "--", sample, fail=True)
        self.assertEqual(original, page.read_bytes())
        self.call(script, "-", data=b'{"start":1,"start":2}', fail=True)
        self.call(script, "-", data=b" " * (512 * 1024 + 1), fail=True)

    def test_automation_costs_and_missing_data(self):
        script = "automation-hunter/scripts/hunt.py"
        sample = SKILLS / "automation-hunter/assets/tasks.csv"
        args = ["--days", "7", "--weeks", "4", "--"]
        report = self.call(script, *args, sample)
        self.assertEqual(report, self.call(script, *args, "-", data=sample.read_bytes()))
        (self.work / "-").write_bytes(sample.read_bytes())
        self.assertEqual(report, self.call(script, *args, "./-"))
        best, once, loss, unknown = report["任务"]
        self.assertEqual((best["次数"], best["每周净省分钟"], best["周期净省分钟"], best["回本整周"]),
                         (5, 23, 47, 2))
        self.assertEqual(once["按时间初筛"], "仅一次，先观察")
        self.assertEqual(loss["周期净省分钟"], -6)
        self.assertNotIn("周期净省分钟", unknown)
        self.assertIn("剩余分钟", unknown["待补测"])
        self.call(script, *args, "-", data=b" " * (2 * 1024**2 + 1), fail=True)

    def test_local_inventory_is_bounded_and_read_only(self):
        script = "mac-butler/scripts/inventory.py"
        folder = self.work / "样本"
        folder.mkdir()
        for name in ("a", "b", "tokens.txt"):
            (folder / name).write_bytes(b"same")
        (folder / "link").symlink_to(folder / "a")
        (folder / "node_modules").mkdir()
        (folder / "node_modules" / "dep").write_bytes(b"same")
        report = self.call(script, "--", folder)
        self.assertIsNone(report["duplicates"])
        self.assertEqual(report["scanned"]["logical_bytes"], 12)
        self.assertEqual(report["skipped"]["private"], 1)
        self.assertEqual(report["skipped"]["symlink"], 1)
        dup = self.call(script, "--duplicates", "--min-bytes", "1", "--", folder)["duplicates"]
        self.assertEqual(dup["group_count"], 1)
        self.assertEqual(dup["groups"][0]["paths"], ["a", "b"])
        self.assertEqual(dup["bytes_read"], 8)
        self.assertTrue(self.call(script, "--limit", "1", "--", folder)["limit_reached"])
        self.call(script, "--", self.work, fail=True)
        self.assertEqual((folder / "a").read_bytes(), b"same")

    def test_project_map_finds_codex_metadata_without_reading_config(self):
        script = "project-takeover/scripts/repo_map.py"
        folder = self.work / "项目"
        markers = {"AGENTS.md", "plugin.json", ".agents/plugins/marketplace.json",
                   ".agents/skills/demo/SKILL.md", ".codex/skills/test/agents/openai.yaml",
                   ".codex/config.toml", ".codex-plugin/plugin.json", ".mcp.json", "hooks/hooks.json"}
        for rel in markers | {".codex/auth.json", ".codex/logs/package.json", ".env"}:
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("NOT_FOR_OUTPUT", encoding="utf-8")
        (folder / "package.json").write_text(
            '{"scripts":{"start":"echo NOT_FOR_OUTPUT"},"dependencies":{"react":"1"}}', encoding="utf-8")
        (folder / "external").symlink_to(self.work)
        result = self.call(script, "--", folder)
        self.assertEqual(set(result["codex"]), markers)
        self.assertEqual(len(result["manifests"]), 1)
        self.assertEqual(result["manifests"][0]["script_names"], ["start"])
        self.assertEqual(result["skipped"]["links"], 1)
        self.assertNotIn("NOT_FOR_OUTPUT", json.dumps(result))
        self.call(script, "--", folder / ".." / "项目", fail=True)
        self.call(script, "--", self.work, fail=True)

    def test_taste_preview_save_conflict_and_forget(self):
        script = "taste-eye/scripts/taste.py"
        choice = dict(scope="海报", axis="标题", case="甲", value="靠左", reason="留白")

        def choices(*rows):
            return json.dumps({"format": "taste-eye/1", "choices": rows}).encode("utf-8")

        self.assertEqual(self.call(script, "profile", "--scope", "海报"), [])
        self.call(script, "import", "--", "-", data=choices(choice))
        self.assertFalse(self.ledger.exists())
        saved = self.call(script, "import", "--save", "--", "-", data=choices(choice))
        self.assertEqual(self.call(script, "import", "--save", "-", data=choices(choice))["未变"],
                         saved["新建"])
        other = dict(choice, case="乙")
        self.call(script, "import", "--save", "-", data=choices(other, dict(choice, value="居中")), fail=True)
        self.assertEqual(len(self.call(script, "list", "--scope", "海报")), 1)
        second = self.call(script, "import", "--save", "-", data=choices(other))
        self.assertEqual(self.call(script, "profile", "--scope", "海报")[0]["status"], "复现")
        self.call(script, "forget", str(second["新建"][0]))
        self.assertEqual(self.call(script, "profile", "--scope", "海报")[0]["status"], "单例")

    def test_taste_rejects_linked_input(self):
        data = self.work / "choices.json"
        data.write_text('{"format":"taste-eye/1","choices":[]}', encoding="utf-8")
        link = self.work / "link.json"
        link.symlink_to(data)
        self.call("taste-eye/scripts/taste.py", "import", "--", link, fail=True)
        self.assertFalse(self.ledger.exists())

    def test_taste_pair_embeds_only_the_selected_images(self):
        # Two synthetic, two-by-two solid-color PNGs.
        images = [
            "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGN4ctIEiBggFAA3ageFsLC1CgAAAABJRU5ErkJggg==",
            "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGMQ3VIBRAwQCgAhngUFUGZSUgAAAABJRU5ErkJggg==",
        ]
        files = [self.work / f"图 {i}.png" for i in range(2)]
        for path, data in zip(files, images):
            path.write_bytes(base64.b64decode(data))
        page = self.work / "盲选.html"
        args = ["pair", "--scope", "色块", "--axis", "色相", "--case", "测试",
                "--a", "黄色", "--b", "绿色", "--out", page, "--", *files]
        script = "taste-eye/scripts/taste.py"
        self.call(script, *args)
        html = page.read_text(encoding="utf-8")
        rounds = json.loads(html.split('<script id="rounds" type="application/json">')[1].split("</script>")[0])
        self.assertEqual(len(rounds), 1)
        self.assertEqual(rounds[0]["images"], ["data:image/png;base64," + s for s in images])
        self.assertNotIn(str(self.work), html)
        self.assertFalse(self.ledger.exists())
        self.call(script, *args, fail=True)
        self.assertEqual(html, page.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
