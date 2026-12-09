"""Tests for review_gate.py. Run: python3 -m unittest discover -s .claude/hooks -p 'test_*.py'

Each test builds a throwaway repo with a bare origin, pushes a branch, writes a verdict where
needed, and pipes a hook event to the gate as Claude Code would."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE = Path(__file__).with_name("review_gate.py")


def run(cwd, *args):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class Repo:
    def __init__(self, files=("src/app.py",)):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.origin = root / "origin.git"
        self.path = root / "work"
        run(root, "git", "init", "-q", "--bare", "-b", "main", str(self.origin))
        run(root, "git", "clone", "-q", str(self.origin), str(self.path))
        for key, value in (("user.name", "t"), ("user.email", "t@example.com")):
            run(self.path, "git", "config", key, value)
        self.write("README.md", "base\n")
        self.commit("base")
        run(self.path, "git", "push", "-q", "-u", "origin", "main")
        run(self.path, "git", "remote", "set-head", "origin", "main")
        run(self.path, "git", "checkout", "-q", "-b", "claude/work")
        for name in files:
            self.write(name, "change\n")
        self.commit("work")
        run(self.path, "git", "push", "-q", "-u", "origin", "claude/work")

    def write(self, name, text):
        target = self.path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def commit(self, message):
        run(self.path, "git", "add", "-A")
        run(self.path, "git", "commit", "-q", "-m", message)

    @property
    def head(self):
        return run(self.path, "git", "rev-parse", "HEAD")

    def verdict(self, blocking=0, commit=None):
        folder = self.path / ".git" / "claude-review"
        folder.mkdir(exist_ok=True)
        path = folder / "claude__work.json"
        rounds = json.loads(path.read_text())["rounds"] if path.exists() else []
        rounds.append(
            {
                "commit": commit or self.head,
                "blocking": blocking,
                "suggestions": 0,
                "judgment_calls": 0,
            }
        )
        path.write_text(json.dumps({"rounds": rounds}))

    def gate(self, command=None, tool="Bash", tool_input=None):
        event = {
            "tool_name": tool,
            "tool_input": tool_input if tool_input is not None else {"command": command},
            "cwd": str(self.path),
        }
        result = subprocess.run(
            [sys.executable, str(GATE), "gate"],
            input=json.dumps(event),
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stderr

    def close(self):
        self.tmp.cleanup()


class GateTest(unittest.TestCase):
    files = ("src/app.py",)

    def setUp(self):
        self.repo = Repo(self.files)
        self.addCleanup(self.repo.close)

    def allowed(self, command=None, **kwargs):
        code, err = self.repo.gate(command, **kwargs)
        self.assertEqual(code, 0, f"blocked: {command}\n{err}")

    def blocked(self, command=None, contains="", **kwargs):
        code, err = self.repo.gate(command, **kwargs)
        self.assertEqual(code, 2, f"allowed: {command}")
        self.assertIn(contains, err)
        return err

    def rest_merge(self, extra=""):
        return f"gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=merge -f sha={self.repo.head}{extra}"


class RestMerge(GateTest):
    def test_passes_when_reviewed(self):
        self.repo.verdict()
        head = self.repo.head
        self.allowed(self.rest_merge())
        self.allowed(f"gh api --method PUT repos/o/r/pulls/7/merge -F merge_method=merge -F sha={head}")
        self.allowed(f"gh api --method=PUT /repos/o/r/pulls/7/merge -f 'merge_method=merge' -f \"sha={head}\"")
        self.allowed(f"gh api -XPUT repos/o/r/pulls/7/merge --field merge_method=merge --raw-field sha={head}")

    def test_blocked_forms(self):
        self.repo.verdict()
        head = self.repo.head
        cases = {
            f"gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=squash -f sha={head}": "merge commit",
            f"gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=rebase -f sha={head}": "merge commit",
            f"gh api -X PUT repos/o/r/pulls/7/merge -f sha={head}": "merge commit",
            "gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=merge": "Pin the merge",
            f"gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=merge -f sha={'b' * 40}": "Pin the merge",
            f"gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=merge -f sha={head[:7]}": "Pin the merge",
            "gh api -X PUT repos/o/r/pulls/7/merge --input body.json": "gh api -X PUT",
            self.rest_merge() + "; " + self.rest_merge().replace("/7/", "/8/"): "one merge per command",
            f"bash -c '{self.rest_merge()}'": "gh api -X PUT",
            f"curl -X PUT https://api.github.com/repos/o/r/pulls/7/merge -d '{{}}'": "gh api -X PUT",
            f"gh api repos/o/r/pulls/7/merge -f merge_method=merge -f sha={head}": "gh api -X PUT",
            f"gh api -X PUT repos/o/r/pulls/7/merge -f merge_method=merge -f sha={head} -f sha=x": "gh api -X PUT",
            "gh api repos/o/r/merges -f base=main -f head=claude/work": "gh api -X PUT",
            "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'": "gh api -X PUT",
            # A REST merge must not hide another merge route in the same command.
            self.rest_merge() + "; gh pr merge 8 --squash": "gh api -X PUT",
            self.rest_merge() + " && gh pr merge 8 --auto": "gh api -X PUT",
            self.rest_merge() + " && gh pr merge 8 --admin --merge": "gh api -X PUT",
            self.rest_merge() + " && gh pr ready 8": "gh api -X PUT",
            self.rest_merge() + " && command gh api -X PATCH repos/o/r/pulls/8 -F draft=false": "gh api -X PUT",
            self.rest_merge() + " && sudo gh api -X PATCH repos/o/r/pulls/8 -F draft=false": "gh api -X PUT",
        }
        for command, contains in cases.items():
            with self.subTest(command=command):
                self.blocked(command, contains)

    def test_unreviewed_head(self):
        self.blocked(self.rest_merge(), "hasn't been reviewed")

    def test_blocking_findings(self):
        self.repo.verdict(blocking=2)
        self.blocked(self.rest_merge(), "found 2 blocking")

    def test_unpushed_head(self):
        self.repo.write("src/more.py", "x\n")
        self.repo.commit("more")
        self.repo.verdict()
        self.blocked(self.rest_merge(), "isn't pushed")

    def test_dirty_tree(self):
        self.repo.verdict()
        self.repo.write("src/app.py", "dirty\n")
        self.blocked(self.rest_merge(), "uncommitted")

    def test_round_limit(self):
        for i in range(3):
            self.repo.verdict(blocking=1, commit=self.repo.head)
            self.repo.write(f"src/fix{i}.py", "x\n")
            self.repo.commit(f"fix {i}")
        run(self.repo.path, "git", "push", "-q")
        self.repo.verdict()
        self.blocked(self.rest_merge(), "Stop: 3 review rounds")


class OtherMerges(GateTest):
    def test_gh_pr_merge(self):
        self.repo.verdict()
        head = self.repo.head
        self.allowed(f"gh pr merge 7 --merge --match-head-commit {head}")
        self.blocked(f"gh pr merge 7 --squash --match-head-commit {head}", "merge commit")
        self.blocked(f"gh pr merge 7 --merge --auto --match-head-commit {head}", "auto-merge")
        self.blocked(f"gh pr merge 7 --merge --admin --match-head-commit {head}", "--admin")

    def test_mcp_merge(self):
        self.repo.verdict()
        tool = "mcp__github__merge_pull_request"
        good = {"merge_method": "merge", "expectedHeadSha": self.repo.head}
        self.allowed(tool=tool, tool_input=good)
        self.blocked(tool=tool, tool_input={**good, "merge_method": "squash"}, contains="merge commit")
        self.blocked(tool=tool, tool_input={**good, "expectedHeadSha": "b" * 40}, contains="Pin")

    def test_auto_merge_always_blocked(self):
        self.repo.verdict()
        for command in (
            "gh api -X PUT repos/o/r/pulls/7/ccr/auto_merge -f merge_method=merge",
            "gh api -X DELETE repos/o/r/pulls/7/ccr/auto_merge",
            "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { x } }'",
        ):
            with self.subTest(command=command):
                self.blocked(command, "auto-merge")


class Ready(GateTest):
    def test_rest_ready_needs_review(self):
        for command in (
            "gh api -X POST repos/o/r/pulls/7/ccr/ready_for_review",
            "gh api -X POST repos/o/r/pulls/7/ready_for_review",
            "gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
        ):
            with self.subTest(command=command):
                self.blocked(command, "hasn't been reviewed")
        self.repo.verdict()
        self.allowed("gh api -X POST repos/o/r/pulls/7/ccr/ready_for_review")
        self.allowed("gh api -X PATCH repos/o/r/pulls/7 -F draft=false")

    def test_rest_ready_and_create_fail_closed(self):
        # Unreviewed branch: none of these may get through just because the gate can't
        # match the path exactly or the command starts with an environment variable.
        for command in (
            "gh api -X PATCH repos/o/r/pulls/$N -F draft=false",
            "gh api -X PATCH 'repos/o/r/pulls/7?x=1' -F draft=false",
            "GH_REPO=o/r gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "env GH_REPO=o/r gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "gh api repos/$GITHUB_REPOSITORY/pulls -f title=T -f head=h -f base=main",
            "GH_TOKEN=x gh api repos/o/r/pulls -f title=T -f head=h -f base=main",
            "gh api -X PATCH repos/o/r/pulls/7 --preview x -F draft=false",
            "env -i gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "env -u FOO gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "command gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "/usr/bin/gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "sudo gh api -X PATCH repos/o/r/pulls/7 -F draft=false",
            "env -i gh api repos/o/r/pulls -f title=T -f head=h -f base=main",
            "gh api graphql -F query=@ready.graphql -f id=PR_x",
            "gh api graphql --input body.json",
        ):
            with self.subTest(command=command):
                self.blocked(command)

    def test_unreadable_api_call_is_blocked(self):
        self.repo.verdict()
        self.blocked("gh api -X PATCH repos/o/r/pulls/7 --preview x -F draft=false", "can't read")

    def test_review_comments_are_allowed(self):
        self.allowed("gh api -X POST repos/o/r/pulls/7/reviews --input review.json")
        self.allowed("gh api -X POST repos/o/r/pulls/7/comments -f body=hi")

    def test_back_to_draft_always_allowed(self):
        self.allowed("gh api -X POST repos/o/r/pulls/7/ccr/convert_to_draft")
        self.allowed("gh pr ready 7 --undo")

    def test_reads_are_allowed(self):
        self.allowed("gh api repos/o/r/pulls/7 --jq .draft")
        self.allowed("gh api 'repos/o/r/pulls/7/files?per_page=100' --jq '.[].filename'")
        self.allowed("gh api -X PATCH repos/o/r/pulls/7 -f title=New")


class Create(GateTest):
    def test_rest_create(self):
        base = "gh api repos/o/r/pulls -f title=T -f head=claude/work -f base=main"
        self.blocked(base, "draft")
        self.blocked("gh api -X POST repos/o/r/pulls -f title=T -f head=h -f base=main -f draft=false", "draft")
        self.allowed(base + " -F draft=true")
        self.allowed(base + " -f draft=true")
        self.allowed("gh pr create --draft --title T --body B")
        self.blocked("gh pr create --title T --body B", "draft")
        self.allowed("gh api repos/o/r/pulls?state=open --jq '.[].number'")


class SpecOnly(GateTest):
    files = ("openspec/changes/a/proposal.md", "openspec/changes/a/tasks.md")

    def test_spec_only_pr_is_never_marked_ready_or_merged(self):
        self.repo.verdict()
        message = "only changes OpenSpec documents"
        self.blocked(self.rest_merge(), message)
        self.blocked("gh api -X POST repos/o/r/pulls/7/ccr/ready_for_review", message)
        self.blocked(f"gh pr merge 7 --merge --match-head-commit {self.repo.head}", message)
        self.blocked(
            tool="mcp__github__merge_pull_request",
            tool_input={"merge_method": "merge", "expectedHeadSha": self.repo.head},
            contains=message,
        )
        self.allowed("gh api repos/o/r/pulls -f title=T -f head=h -f base=main -F draft=true")


class Mixed(GateTest):
    files = ("src/x.py", "openspec/changes/a/tasks.md")

    def test_code_plus_spec_follows_code_rules(self):
        self.repo.verdict()
        self.allowed(self.rest_merge())


class NoMergeBase(GateTest):
    def test_blocks_without_merge_base(self):
        self.repo.verdict()
        run(self.repo.path, "git", "update-ref", "-d", "refs/remotes/origin/main")
        run(self.repo.path, "git", "remote", "set-head", "origin", "-d")
        self.blocked(self.rest_merge(), "git fetch --depth=500 origin main")


class Dispatch(GateTest):
    def test_misnamed_reviewer(self):
        self.blocked(
            tool="Agent",
            tool_input={"subagent_type": "general-purpose", "prompt": "Review PR 7"},
            contains="subagent_type",
        )
        self.allowed(tool="Agent", tool_input={"subagent_type": "reviewer", "prompt": "Review PR 7"})


class Record(GateTest):
    def record(self, event):
        event = {"agent_type": "reviewer", "cwd": str(self.repo.path), **event}
        return subprocess.run(
            [sys.executable, str(GATE), "record"],
            input=json.dumps(event),
            capture_output=True,
            text=True,
        )

    def verdict_text(self):
        body = {"commit": self.repo.head, "blocking": [], "suggestions": [], "judgment_calls": []}
        return "Review done.\n```json\n" + json.dumps(body) + "\n```"

    def test_from_last_message(self):
        self.assertEqual(self.record({"last_assistant_message": self.verdict_text()}).returncode, 0)
        self.allowed("gh api -X POST repos/o/r/pulls/7/ccr/ready_for_review")

    def test_from_transcript_handback(self):
        transcript = Path(self.repo.tmp.name) / "t.jsonl"
        line = {
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "SubagentHandback",
                        "input": {"message": self.verdict_text()},
                    }
                ]
            }
        }
        transcript.write_text(json.dumps(line) + "\n")
        result = self.record({"last_assistant_message": "", "agent_transcript_path": str(transcript)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.allowed("gh api -X POST repos/o/r/pulls/7/ccr/ready_for_review")


if __name__ == "__main__":
    unittest.main()
