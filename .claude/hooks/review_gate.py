"""Claude Code hook: no pull request is marked ready for review until the reviewer passes it.

    review_gate.py record   SubagentStop, for the reviewer subagent. Saves its verdict
                            against the commit it reviewed.
    review_gate.py gate     PreToolUse. Blocks opening a PR that isn't a draft, and blocks
                            marking a PR ready or merging it until the current commit has
                            passed review. Merges must be merge commits of that exact commit.
                            PRs that only change OpenSpec documents are never marked ready or
                            merged by an agent: the owner reviews and merges those.

Cloud sessions can't use `gh pr ...` (GraphQL is refused there), so the REST forms are read too:
`gh api -X PUT repos/<o>/<r>/pulls/<n>/merge -f merge_method=merge -f sha=<HEAD>` merges under the
same rules as `gh pr merge --merge --match-head-commit`, `.../ccr/ready_for_review` counts as
marking ready, and `POST repos/<o>/<r>/pulls` must send draft=true.

Claude Code sends the event as JSON on stdin. Exit code 2 blocks, and stderr tells Claude why.
Any other failure would let the tool call through, so the gate turns its own errors into blocks.
Verdicts are kept in .git/claude-review/, so they are never committed. Standard library only,
so the hook runs with any python3.
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

MAX_ROUNDS = 3
BLOCK = 2
REVIEWER = "reviewer"
LOOP = "See 'Review loop' in CLAUDE.md."

# Fail closed: anything that looks like marking ready is gated, even a quoted mention.
# A false block only costs a retry; a missed one skips the review.
# Each "pr ready" is exempt only if its own part of the command (up to ; & | or #) says --undo.
# gh accepts -R/--repo between "pr" and the subcommand.
PR = r"\bpr\s+(?:(?:-R|--repo)(?:=|\s+)\S+\s+)*"
GH_READY = re.compile(PR + r"ready\b([^;&|#\n]*)")
GRAPHQL_READY = "markPullRequestReadyForReview"
GH_MERGE = re.compile(PR + r"merge\b([^;&|#\n]*)")
# Merges the gate can't check for method and pinned head, so they are always blocked.
API_MERGE = re.compile(
    r"mergePullRequest|mergeBranch|pulls/[^/\s]+/merge\b|repos/[^/\s]+/[^/\s]+/merges\b"
)
API_AUTO_MERGE = "enablePullRequestAutoMerge"
REST_AUTO_MERGE = re.compile(r"/auto_merge\b")
REST_READY = "ready_for_review"
REST_MERGE_PATH = re.compile(r"^/?repos/[^/\s]+/[^/\s]+/pulls/\d+/merge/?$")
REST_PULLS_PATH = re.compile(r"^/?repos/[^/\s]+/[^/\s]+/pulls/?$")
REST_PULL_PATH = re.compile(r"^/?repos/[^/\s]+/[^/\s]+/pulls/\d+/?$")
FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field"}
# Paths whose files are spec documents the owner reviews and merges by hand.
SPEC_PATHS = ("openspec/",)
GH_CREATE = re.compile(r"\bgh\b.*\bpr\s+create\b", re.DOTALL)
SEPARATORS = {";", "&", "&&", "|", "||", "\n", "(", ")"}
DRAFT_FLAGS = {"--draft", "-d", "--draft=true"}
VERDICT = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)
# A dispatch that does the reviewer's job under some other subagent_type (typically
# "general-purpose", with "reviewer" only in the free-text description or prompt) is never
# recorded: record() only saves a verdict when agent_type is exactly "reviewer". Fail closed
# on the word appearing anywhere in the dispatch, same tradeoff as everywhere else in this
# file - a false block only costs a retry; a missed one skips the review silently.
DISPATCH_TOOLS = ("Agent", "Task")
REVIEW_WORD = re.compile(r"review", re.IGNORECASE)


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def block(message):
    print(message, file=sys.stderr)
    sys.exit(BLOCK)


def state_file(cwd):
    branch = git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    folder = Path(git(cwd, "rev-parse", "--absolute-git-dir")) / "claude-review"
    return folder / (branch.replace("/", "__") + ".json")


def load_rounds(cwd):
    path = state_file(cwd)
    return json.loads(path.read_text())["rounds"] if path.exists() else []


def save_round(cwd, round_):
    path = state_file(cwd)
    rounds = load_rounds(cwd) + [round_]
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"rounds": rounds}, indent=2))


# --- record ---


def parse_verdict(message):
    blocks = VERDICT.findall(message or "")
    if not blocks:
        return None
    try:
        verdict = json.loads(blocks[-1])
    except json.JSONDecodeError:
        return None
    keys = ("blocking", "suggestions", "judgment_calls")
    if not isinstance(verdict, dict) or not all(isinstance(verdict.get(k), list) for k in keys):
        return None
    return verdict


def transcript_report(path):
    """The reviewer's final report, read from its own transcript. In a cloud session, the
    reviewer runs through a generic Agent tool rather than Claude Code's own subagent
    mechanism: SubagentStop still fires, but last_assistant_message is empty, and the
    reviewer hands its report back through a SubagentHandback tool call instead of a closing
    text message. That is read here as the fallback, in transcript order so the latest one
    found (a plain closing text message or a SubagentHandback) wins."""
    if not path:
        return None
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return None
    message = None
    for line in lines:
        try:
            content = json.loads(line).get("message", {}).get("content")
        except json.JSONDecodeError:
            continue
        if not isinstance(content, list):
            continue
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text" and isinstance(item.get("text"), str):
                message = item["text"]
            elif item.get("type") == "tool_use" and item.get("name") == "SubagentHandback":
                text = (item.get("input") or {}).get("message")
                if isinstance(text, str):
                    message = text
    return message


def record(event):
    if event.get("agent_type") != REVIEWER:
        return
    cwd = event.get("cwd")
    message = event.get("last_assistant_message") or transcript_report(
        event.get("agent_transcript_path")
    )
    verdict = parse_verdict(message)
    problem = None
    if verdict is None:
        problem = (
            "Your review must end with a ```json block holding commit, blocking, "
            "suggestions and judgment_calls (see your instructions)."
        )
    else:
        # The verdict counts for the commit it names. If HEAD has moved on since, the gate
        # simply won't find a review for HEAD; the reviewer must never relabel its verdict.
        named = verdict.get("commit")
        commit = None
        if isinstance(named, str) and re.fullmatch(r"[0-9a-f]{40}", named):
            commit = git(cwd, "rev-parse", "--verify", "--quiet", f"{named}^{{commit}}")
        if commit is None:
            problem = (
                f"The verdict names commit {verdict.get('commit')}, which isn't a full sha of a "
                f"commit here. Name the commit you actually reviewed (HEAD is "
                f"{git(cwd, 'rev-parse', 'HEAD')} now; if that isn't what you reviewed, say so "
                "and review it from scratch)."
            )
    if problem:
        if event.get("stop_hook_active"):
            return  # Already sent back once; don't loop. Nothing is recorded, so the gate holds.
        block(problem)
    save_round(
        cwd,
        {
            "commit": commit,
            "blocking": len(verdict["blocking"]),
            "suggestions": len(verdict["suggestions"]),
            "judgment_calls": len(verdict["judgment_calls"]),
        },
    )


# --- gate ---


def marks_ready(command):
    if GRAPHQL_READY in command:
        return True
    return any(
        "--undo" not in match.group(1).split()
        for line in command.split("\n")
        if re.search(r"\bgh\b", line)
        for match in GH_READY.finditer(line)
    )


def creates_without_draft(command):
    """True if any gh pr create in the command lacks its own --draft. Unsure means True."""
    if not GH_CREATE.search(command):
        return False
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError:
        return True  # unbalanced quotes
    segments, current = [], []
    for word in words + [";"]:
        if word in SEPARATORS or set(word) <= set(";&|()\n"):
            segments.append(current)
            current = []
        else:
            current.append(word)
    creates = [
        seg
        for seg in segments
        if any(seg[i : i + 2] == ["pr", "create"] and "gh" in seg[:i] for i in range(len(seg)))
    ]
    if not creates:
        return True  # gh pr create is in there somewhere we can't read, such as bash -c "..."
    return any(not DRAFT_FLAGS & set(seg) for seg in creates)


def _segments(command):
    """The command as simple commands (word lists) split at ; & | ( ) and newlines, or None if
    it can't be read (unbalanced quotes)."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError:
        return None
    segments, current = [], []
    for word in words + [";"]:
        if word in SEPARATORS or set(word) <= set(";&|()\n"):
            segments.append(current)
            current = []
        else:
            current.append(word)
    return [seg for seg in segments if seg]


GH_API_WORDS = re.compile(r"(^|[\s/])gh\s+api\b")
GRAPHQL_FROM_FILE = re.compile(r"\bgh\s+api\s+graphql\b.*(query=@|--input\b)", re.DOTALL)
ENV_WORD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PULLS_PATH = re.compile(r"^/?repos/[^/\s$?`]+/[^/\s$?`]+/pulls(/\d+(/[A-Za-z0-9_/]+)?)?/?$")


def strip_env(seg):
    """The simple command without leading VAR=value words or an `env` wrapper."""
    i = 0
    while i < len(seg) and (ENV_WORD.match(seg[i]) or (seg[i] == "env" and i == 0)):
        i += 1
    return seg[i:]


def parse_gh_api(seg):
    """A `gh api` simple command as {path, method, fields, input}, or None if it isn't one or
    the gate can't read it (an unknown flag could change the method or body)."""
    seg = strip_env(seg)
    if seg[:2] != ["gh", "api"]:
        return None
    call = {"path": None, "method": None, "fields": {}, "input": False}
    i = 2
    while i < len(seg):
        word = seg[i]
        if word in FIELD_FLAGS and i + 1 < len(seg):
            key, sep, value = seg[i + 1].partition("=")
            if not sep or key in call["fields"]:
                return None
            call["fields"][key] = value
            i += 2
        elif word in ("-X", "--method") and i + 1 < len(seg):
            call["method"] = seg[i + 1].upper()
            i += 2
        elif word.startswith("--method=") or (word.startswith("-X") and len(word) > 2):
            call["method"] = word.split("=", 1)[1] if "=" in word else word[2:]
            call["method"] = call["method"].upper()
            i += 1
        elif word == "--input" and i + 1 < len(seg):
            call["input"] = True
            i += 2
        elif word in ("-H", "--header", "--hostname", "-q", "--jq", "-t", "--template") and (
            i + 1 < len(seg)
        ):
            i += 2
        elif word in ("--silent", "--include", "-i", "--paginate", "--verbose"):
            i += 1
        elif word.startswith("-"):
            return None
        elif call["path"] is None:
            call["path"] = word
            i += 1
        else:
            return None
    if call["path"] is None:
        return None
    if call["method"] is None:
        call["method"] = "POST" if call["fields"] or call["input"] else "GET"
    return call


def rest_actions(command):
    """What the REST (gh api) calls in the command do, as a list of (action, detail), or None if
    a call that touches pulls can't be read. Merges come back as ('merge', (method, sha))."""
    segments = _segments(command)
    if segments is None:
        return None
    actions = []
    for seg in segments:
        call = parse_gh_api(seg)
        text = " ".join(seg)
        if call is None:
            # Wrapped (sudo, command, env -i, /usr/bin/gh...) or unreadable: fail closed.
            if GH_API_WORDS.search(text) and "pulls" in text:
                return None
            continue
        path, method, fields = call["path"], call["method"], call["fields"]
        if method != "GET" and "pulls" in path and not PULLS_PATH.match(path):
            return None  # a write to pulls the gate can't place (variable, query string...)
        if REST_MERGE_PATH.match(path):
            if method != "PUT" or call["input"]:
                actions.append(("api-merge", None))
            else:
                actions.append(("merge", (fields.get("merge_method"), fields.get("sha"))))
        elif REST_PULLS_PATH.match(path) and method == "POST":
            draft = fields.get("draft", "").lower() == "true" and not call["input"]
            actions.append((None if draft else "create-not-draft", None))
        elif REST_PULL_PATH.match(path) and method == "PATCH":
            if call["input"] or fields.get("draft", "").lower() == "false":
                actions.append(("ready", None))
    return actions


def gh_merges(command):
    """(method, head sha) for each gh pr merge in the command, or 'auto' or 'admin' if any
    uses those flags."""
    merges = []
    for line in command.split("\n"):
        if not re.search(r"\bgh\b", line):
            continue
        for match in GH_MERGE.finditer(line):
            flags = match.group(1).split()
            if any(f == "--auto" or f.startswith("--auto=") for f in flags):
                return "auto"
            if any(f == "--admin" or f.startswith("--admin=") for f in flags):
                return "admin"
            method = next(
                (
                    m
                    for m in ("merge", "squash", "rebase")
                    if f"--{m}" in flags or f"-{m[0]}" in flags
                ),
                None,
            )
            sha = None
            for i, flag in enumerate(flags):
                if flag == "--match-head-commit" and i + 1 < len(flags):
                    sha = flags[i + 1].strip("'\"")
                elif flag.startswith("--match-head-commit="):
                    sha = flag.split("=", 1)[1].strip("'\"")
            merges.append((method, sha))
    return merges


def wants(event):
    """What the tool call does, as (action, detail). action is 'ready', 'merge', 'auto-merge',
    'admin-merge', 'api-merge', 'create-not-draft', 'misnamed-reviewer', or None for anything
    else. A merge's detail is [(method, head sha)]."""
    tool, args = event.get("tool_name") or "", event.get("tool_input") or {}
    if tool in DISPATCH_TOOLS and args.get("subagent_type") != REVIEWER:
        text = " ".join(str(args.get(key) or "") for key in ("description", "prompt"))
        if REVIEW_WORD.search(text):
            return "misnamed-reviewer", None
    if tool.startswith("mcp__") and tool.endswith("__update_pull_request"):
        return ("ready" if args.get("draft") is False else None), None
    if tool.startswith("mcp__") and tool.endswith("__create_pull_request"):
        return (None if args.get("draft") is True else "create-not-draft"), None
    if tool.startswith("mcp__") and tool.endswith("__merge_pull_request"):
        return "merge", [(args.get("merge_method"), args.get("expectedHeadSha"))]
    if tool.startswith("mcp__") and tool.endswith("__enable_pr_auto_merge"):
        return "auto-merge", None
    if tool == "Bash":
        command = str(args.get("command") or "").replace("\\\n", " ")  # join continuations
        if GRAPHQL_FROM_FILE.search(command):
            return "unreadable-api", None  # a mutation in a file can't be checked
        if API_AUTO_MERGE in command or REST_AUTO_MERGE.search(command):
            return "auto-merge", None
        if API_MERGE.search(command):
            # Only a single, plain gh api PUT to pulls/<n>/merge can be checked. curl, bash -c,
            # merges/mergeBranch and two merges in one command are blocked as unreadable.
            rest = rest_actions(command)
            merges = [d for a, d in rest or [] if a == "merge"]
            if rest is None or len(merges) != 1 or any(a == "api-merge" for a, _ in rest):
                return "api-merge", None
            if len(API_MERGE.findall(command)) != 1 or not re.search(r"\bgh\s+api\b", command):
                return "api-merge", None
            if (
                gh_merges(command)
                or marks_ready(command)
                or creates_without_draft(command)
                or any(a not in ("merge", None) for a, _ in rest)
            ):
                return "api-merge", None  # nothing else may ride along with the REST merge
            return "merge", merges
        if REST_READY in command:
            return "ready", None
        merges = gh_merges(command)
        if merges in ("auto", "admin"):
            return f"{merges}-merge", None
        if merges:
            return "merge", merges
        if marks_ready(command):
            return "ready", None
        if creates_without_draft(command):
            return "create-not-draft", None
        if re.search(r"\bgh\s+api\b", command) and "pulls" in command:
            rest = rest_actions(command)
            if rest is None:
                return "unreadable-api", None
            for action, _ in rest:
                if action:
                    return action, None
    return None, None


def check_merge(cwd, merges):
    head = git(cwd, "rev-parse", "HEAD")
    for method, sha in merges:
        if method != "merge":
            block(
                "Merge with a merge commit (merge_method: merge, or gh pr merge --merge) so the "
                "red/green history survives. " + LOOP
            )
        if sha != head:
            block(
                f"Pin the merge to the reviewed commit: the REST sha field (or expectedHeadSha, or "
                f"gh pr merge --match-head-commit) must be HEAD, {head}. "
                # The gate checks the branch it runs on, not the PR number in the URL; pinning
                # to HEAD makes GitHub refuse the merge if that PR's head is another commit.
                + LOOP
            )


def default_branch(cwd):
    ref = git(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return ref.split("/", 1)[1] if ref and "/" in ref else "main"


def check_not_spec_only(cwd):
    """Block ready/merge for a branch whose changes are all OpenSpec documents."""
    default = default_branch(cwd)
    base = git(cwd, "merge-base", f"origin/{default}", "HEAD")
    if base is None:
        block(
            f"Can't find the merge base with origin/{default}, so the gate can't tell whether "
            f"this is an OpenSpec-only PR. Run git fetch --depth=500 origin {default} first. "
            + LOOP
        )
    changed = git(cwd, "diff", "--name-only", base, "HEAD")
    files = [f for f in (changed or "").splitlines() if f]
    if files and all(f.startswith(SPEC_PATHS) for f in files):
        block(
            "This PR only changes OpenSpec documents. The owner reviews and merges those by "
            "hand: leave it as a draft and tell the owner. " + LOOP
        )


def check_ready(cwd):
    if git(cwd, "rev-parse", "--abbrev-ref", "HEAD") in (None, "HEAD"):
        block("Not on a git branch here, so the review state can't be checked. " + LOOP)
    if git(cwd, "status", "--porcelain"):
        block("There are uncommitted changes. Commit and push them, then review. " + LOOP)
    commit = git(cwd, "rev-parse", "HEAD")
    upstream = git(cwd, "rev-parse", "@{upstream}")
    if upstream is None:
        block("This branch has no upstream. git push -u origin HEAD, then try again. " + LOOP)
    if upstream != commit:
        block("HEAD isn't pushed. git push, then review that commit. " + LOOP)

    rounds = load_rounds(cwd)
    failed = len({r["commit"] for r in rounds if r["blocking"] > 0})
    if failed >= MAX_ROUNDS:
        block(
            f"Stop: {failed} review rounds found blocking issues. Leave the PR as a draft and "
            "tell the user what is still blocking. " + LOOP
        )
    this = [r for r in rounds if r["commit"] == commit]
    if this and this[-1]["blocking"] == 0:
        return
    if this:
        block(
            f"Review round {failed} of {MAX_ROUNDS} found {this[-1]['blocking']} blocking "
            "issue(s). Fix them (red/green), push, and run the reviewer subagent again. " + LOOP
        )
    block(f"Commit {commit[:7]} hasn't been reviewed. Run the reviewer subagent first. " + LOOP)


def gate(event):
    action, detail = wants(event)
    if action is None:
        return
    if action == "misnamed-reviewer":
        block(
            "This dispatch does the reviewer's job but subagent_type isn't \"reviewer\" - set "
            'subagent_type: "reviewer" exactly (not a free-text description), or its verdict '
            "will never be recorded. " + LOOP
        )
    if action == "create-not-draft":
        block("Open the pull request as a draft. It is marked ready only after review. " + LOOP)
    if action == "auto-merge":
        block("No auto-merge: merge directly once review and CI have passed. " + LOOP)
    if action == "admin-merge":
        block("No --admin merges: they skip GitHub's own checks. " + LOOP)
    if action == "unreadable-api":
        block(
            "The review gate can't read this gh api call to pulls (unknown flag or quoting), so "
            "it is blocking to be safe. Use a plain gh api call with -X and -f fields. " + LOOP
        )
    if action == "api-merge":
        block(
            "Merge with `gh api -X PUT repos/<o>/<r>/pulls/<n>/merge -f merge_method=merge "
            "-f sha=<HEAD sha>` (one merge per command, no --input), or gh pr merge --merge "
            "--match-head-commit <HEAD sha>, or the MCP merge_pull_request tool, so the review "
            "gate can check it. " + LOOP
        )
    try:
        check_not_spec_only(event.get("cwd"))  # first: these PRs are never reviewed
        if action == "merge":
            check_merge(event.get("cwd"), detail)
        check_ready(event.get("cwd"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        block(f"The review gate failed ({error!r}), so it is blocking to be safe. " + LOOP)


def main():
    event = json.load(sys.stdin)
    {"record": record, "gate": gate}[sys.argv[1]](event)


if __name__ == "__main__":
    main()
