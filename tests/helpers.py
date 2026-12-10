"""Shared helpers: build throwaway AEP projects in temporary directories."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = REPO / "plugins" / "aep"
HOOKS = PLUGIN / "hooks"
SCRIPTS = PLUGIN / "scripts"


def git(cwd, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    subprocess.run(["git"] + list(args), cwd=str(cwd), check=True, capture_output=True, env=env)


class Project(object):
    """A temporary framed AEP project with a git repository on `branch`."""

    def __init__(self, branch="feat/SPEC-001-x", config=None):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self._tmp.name).resolve()
        (self.root / "process").mkdir()
        self.write("process/config.json", json.dumps(config if config is not None else {}))
        git(self.root, "init", "-q", "-b", "develop")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "init")
        if branch != "develop":
            git(self.root, "checkout", "-q", "-b", branch)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def run_script(self, name, *args):
        r = subprocess.run([sys.executable, "-I", str(SCRIPTS / name)] + list(args), cwd=str(self.root),
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def close(self):
        self._tmp.cleanup()
