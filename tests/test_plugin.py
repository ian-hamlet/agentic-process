"""Consistency checks for the plugin package itself."""
import json
import re
import unittest

from helpers import PLUGIN, REPO

STAGE = re.compile(r"^# /aep:[\w-]+ — stages? (\w+)", re.M)


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    meta = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


class PluginPackage(unittest.TestCase):
    def test_json_files_parse(self):
        files = list(REPO.glob(".claude-plugin/*.json")) + list(PLUGIN.rglob("*.json"))
        self.assertTrue(files)
        for f in files:
            with self.subTest(f=f.relative_to(REPO)):
                json.loads(f.read_text(encoding="utf-8"))

    def test_version_matches_changelog_and_templates(self):
        version = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
        changelog = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(changelog, r"## %s\b" % re.escape(version), "CHANGELOG has no entry for %s" % version)
        first = re.search(r"^## (\S+)", changelog, re.M).group(1)
        self.assertEqual(first, version, "newest CHANGELOG entry is not the plugin version")
        self.assertEqual(json.loads((PLUGIN / "templates" / "config.json").read_text())["process_version"], version)

    def test_every_skill_has_name_and_description(self):
        skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
        self.assertGreaterEqual(len(skills), 16)
        for f in skills:
            meta = frontmatter(f.read_text(encoding="utf-8"))
            with self.subTest(skill=f.parent.name):
                self.assertEqual(meta.get("name"), f.parent.name)
                self.assertTrue(meta.get("description"))

    def test_every_agent_has_name_description_and_tools(self):
        for f in sorted((PLUGIN / "agents").glob("*.md")):
            meta = frontmatter(f.read_text(encoding="utf-8"))
            with self.subTest(agent=f.stem):
                self.assertEqual(meta.get("name"), f.stem)
                self.assertTrue(meta.get("description"))
                self.assertTrue(meta.get("tools"))

    def test_human_checkpoints_cannot_be_invoked_by_the_model(self):
        for name in ("frame", "adopt", "approve", "pr", "retro"):
            meta = frontmatter((PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))
            self.assertEqual(meta.get("disable-model-invocation"), "true", name)

    def test_skill_stage_numbers_match_process(self):
        process = (PLUGIN / "process" / "PROCESS.md").read_text(encoding="utf-8")
        stages = dict((skill, num) for num, skill in re.findall(r"^\| (\d+b?) \| [^|]+\| `/aep:([\w-]+)`", process, re.M))
        self.assertIn("spec", stages)
        for skill, num in stages.items():
            text = (PLUGIN / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
            m = STAGE.search(text)
            with self.subTest(skill=skill):
                self.assertIsNotNone(m, "no stage heading")
                self.assertEqual(m.group(1), num)

    def test_rules_template_names_every_core_rule(self):
        process = (PLUGIN / "process" / "PROCESS.md").read_text(encoding="utf-8")
        last = max(int(n) for n in re.findall(r"^\| C(\d\d) \|", process, re.M))
        rules = (PLUGIN / "templates" / "RULES.md").read_text(encoding="utf-8")
        self.assertIn("C01–C%02d" % last, rules)

    def test_hook_matcher_covers_file_tools(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())
        matcher = hooks["hooks"]["PreToolUse"][0]["matcher"].split("|")
        for tool in ("Bash", "Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "Grep", "Glob"):
            self.assertIn(tool, matcher)


if __name__ == "__main__":
    unittest.main()
