#!/usr/bin/env python3
"""AEP PreToolUse guard (process rules C09, C10).

Blocks, in AEP projects only (those with process/config.json):
  - commits, merges, cherry-picks, rebases and pushes on or to the protected branches,
    including after a `git checkout`/`git switch` earlier in the same command, with
    `git -C <dir>`, and with refspecs such as `HEAD:develop` or `x:refs/heads/main`
  - merging pull requests (`gh pr merge`, the GitHub merge API) and changing branch
    protection: only a human merges
  - force pushes, `push --all`/`--mirror`, `--no-verify`, `git reset --hard`, `git clean -f`
  - piping a download into a shell, `rm -rf` of /, ~ or ..
  - reading or writing .env files or anything under secrets/ (any file tool or command)

Exit code 2 blocks the tool call and shows the reason to the agent.
"""
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

SAFE_ENV = re.compile(r"\.env\.(example|sample|template)\b")
ENV_FILE = re.compile(r"(^|[\s/'\"=<>])\.env(\.[\w-]+)?(?![\w.-])")
SECRETS = re.compile(r"(^|[\s/'\"=<>])secrets/")
SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n&()]")
# git options that come before the subcommand and take a separate value
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
CHANGES_BRANCH = {"commit", "merge", "cherry-pick", "revert", "am", "rebase", "pull"}
WRAPPERS = {"sudo", "env", "command", "exec", "nohup", "time"}


def project_root(start):
    p = pathlib.Path(start).resolve()
    for d in [p] + list(p.parents):
        if (d / "process" / "config.json").is_file():
            return d
    return None


def current_branch(cwd):
    try:
        out = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd,
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip()
    except Exception:
        return ""


def mentions_secret(text):
    cleaned = SAFE_ENV.sub("", text)
    return bool(ENV_FILE.search(cleaned) or SECRETS.search(cleaned))


def split_words(segment):
    try:
        return shlex.split(segment, posix=True)
    except ValueError:
        return segment.split()


def branch_name(ref):
    ref = ref.lstrip("+")
    for prefix in ("refs/heads/", "heads/"):
        if ref.startswith(prefix):
            return ref[len(prefix):]
    return ref


def parse_git(words):
    """Split `git [global opts] sub args` into (dir or None, sub, args)."""
    i, gdir = 1, None
    while i < len(words) and words[i].startswith("-"):
        w = words[i]
        if w in GIT_OPTS_WITH_VALUE:
            if w == "-C" and i + 1 < len(words):
                gdir = words[i + 1]
            i += 2
        else:
            i += 1
    sub = words[i] if i < len(words) else ""
    return gdir, sub, words[i + 1:]


def is_force_flag(o):
    return (o in ("--force", "-f") or o.startswith("--force-with-lease") or o.startswith("--force-if-includes")
            or bool(re.fullmatch(r"-[a-zA-Z]+", o) and "f" in o))


def check_push(args, branch, protected):
    reasons = []
    opts = [a for a in args if a.startswith("-")]
    pos = [a for a in args if not a.startswith("-")]
    if any(is_force_flag(o) for o in opts):
        reasons.append("force push is not allowed")
    if any(o in ("--all", "--mirror", "--branches") for o in opts):
        reasons.append("`push --all`/`--mirror` would update %s" % "/".join(protected))
    if "--no-verify" in opts:
        reasons.append("`--no-verify` skips the git hooks")
    refspecs = pos[1:]  # pos[0] is the remote
    if not refspecs and branch in protected:
        reasons.append("agents do not push %s (you are on it)" % branch)
    for spec in refspecs:
        if spec.startswith("+"):
            reasons.append("force push is not allowed")
        src, _, dst = spec.partition(":")
        target = branch_name(dst or src)
        if target == "HEAD":
            target = branch
        if target in protected:
            reasons.append("agents do not push to %s" % "/".join(protected))
    return reasons


def check_git(words, branch, protected):
    _, sub, args = parse_git(words)
    reasons = []
    names = [branch_name(a) for a in args if not a.startswith("-")]
    if sub == "push":
        reasons += check_push(args, branch, protected)
    elif sub in CHANGES_BRANCH and branch in protected:
        reasons.append("agents do not %s on %s; work on a feat/, fix/ or chore/ branch" % (sub, branch))
    elif sub == "reset" and "--hard" in args:
        reasons.append("`git reset --hard` discards work; a human should run it")
    elif sub == "clean" and any(re.fullmatch(r"-[a-zA-Z]*f[a-zA-Z]*", a) or a == "--force" for a in args):
        reasons.append("`git clean -f` deletes untracked files; a human should run it")
    elif sub == "branch" and any(a in ("-D", "-d", "--delete", "-f", "--force", "-m", "-M") for a in args) \
            and any(n in protected for n in names):
        reasons.append("agents do not delete, move or reset %s" % "/".join(protected))
    elif sub == "update-ref" and any(n in protected for n in names):
        reasons.append("agents do not move %s" % "/".join(protected))
    if sub == "commit" and ("--no-verify" in args or "-n" in args):
        reasons.append("`--no-verify` skips the git hooks")
    return reasons


def next_branch(words, branch):
    """The branch checked out after a `git checkout`/`git switch` segment, else unchanged."""
    _, sub, args = parse_git(words)
    if sub not in ("checkout", "switch") or "--" in args:
        return branch
    creating = {"-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"}
    pos, take_next = [], False
    for a in args:
        if take_next:
            pos.append(a)
            take_next = False
        elif a in creating:
            take_next = True
        elif not a.startswith("-"):
            pos.append(a)
    return branch_name(pos[0]) if pos else branch


def check_gh(words):
    reasons = []
    if words[1:3] == ["pr", "merge"]:
        reasons.append("only a human merges pull requests")
    if words[1:2] == ["api"]:
        rest = " ".join(words[2:])
        method = "GET"
        for i, w in enumerate(words):
            if w in ("-X", "--method") and i + 1 < len(words):
                method = words[i + 1].upper()
            elif w.startswith("--method="):
                method = w.split("=", 1)[1].upper()
        if re.search(r"/pulls/\d+/merge\b|/merges\b", rest) and method != "GET":
            reasons.append("only a human merges pull requests")
        if re.search(r"/branches/[^/\s]+/protection|/rulesets\b", rest) and method != "GET":
            reasons.append("agents do not change branch protection")
        if re.search(r"mergePullRequest|enablePullRequestAutoMerge", rest):
            reasons.append("only a human merges pull requests")
    return reasons


def check_bash(cmd, cwd, protected):
    reasons = []
    branch = current_branch(cwd)

    for segment in SEGMENT_SPLIT.split(cmd):
        words = split_words(segment.strip())
        while words and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in WRAPPERS):
            words = words[1:]  # skip env assignments and wrappers such as sudo
        if not words:
            continue
        prog = os.path.basename(words[0])
        if prog == "git":
            gdir, _, _ = parse_git(words)
            seg_branch = current_branch(os.path.join(cwd, gdir)) if gdir else branch
            reasons += check_git(words, seg_branch, protected)
            if not gdir:
                branch = next_branch(words, branch)
        elif prog == "gh":
            reasons += check_gh(words)

    if re.search(r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", cmd):
        reasons.append("piping a download into a shell is not allowed")
    if re.search(r"\brm\s+(-[a-zA-Z]+\s+)*-[a-zA-Z]*r[a-zA-Z]*\s+(-[a-zA-Z]+\s+)*(/|~|\$HOME|\.\.)(\s|/|$)", cmd):
        reasons.append("recursive delete of /, ~ or .. is not allowed")
    if mentions_secret(cmd):
        reasons.append("commands may not touch .env files or secrets/")
    return reasons


def check_file_tool(tool, tin):
    # Grep's `pattern` is a search regex, not a path, so it is only checked for Glob.
    keys = ["file_path", "path", "notebook_path", "glob"] + (["pattern"] if tool == "Glob" else [])
    for key in keys:
        value = tin.get(key)
        if isinstance(value, str) and value and mentions_secret(" " + value):
            return ["agents may not read or write .env files or secrets/"]
    return []


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        return 0
    cwd = data.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    root = project_root(cwd)
    if root is None:
        return 0  # not an AEP project
    try:
        cfg = json.loads((root / "process" / "config.json").read_text(encoding="utf-8"))
    except Exception:
        cfg = {}
    branches = cfg.get("branches", {})
    protected = sorted({"main", "master", branches.get("integration", "develop"), branches.get("release", "main")})

    tool = data.get("tool_name", "")
    tin = data.get("tool_input", {}) or {}
    if tool == "Bash":
        reasons = check_bash(tin.get("command", ""), cwd, protected)
    else:
        reasons = check_file_tool(tool, tin)

    if reasons:
        sys.stderr.write("AEP guard blocked this: " + "; ".join(dict.fromkeys(reasons)) +
                         ".\nSee process/PROCESS.md section 6 (Git and CI). If it is really needed, ask the human to do it.\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
