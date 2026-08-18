#!/usr/bin/env python3
"""Interactively delete repositories from a GitHub organization using the gh CLI.

Prompts for an organization URL, lists its repositories, asks about each one in
turn, then prints the full list of selected repositories and requires an explicit
typed confirmation before anything is deleted.

Requires the `gh` CLI, authenticated with the `delete_repo` scope:

    gh auth refresh -h github.com -s delete_repo
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
from urllib.parse import urlparse

REPO_FIELDS = "name,nameWithOwner,visibility,isArchived,isFork,updatedAt,description"
DEFAULT_LIMIT = 1000
CONFIRM_WORD = "DELETE"
EXIT_ABORTED = 130
GLOB_CHARS = "*?["


def run_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a gh command, capturing output as text."""
    return subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def first_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def preflight() -> None:
    """Verify gh is installed, authenticated, and holds the delete_repo scope."""
    if shutil.which("gh") is None:
        print("error: the GitHub CLI (gh) was not found on your PATH.", file=sys.stderr)
        print("Install it from https://cli.github.com/ and try again.", file=sys.stderr)
        sys.exit(1)

    result = run_gh(["auth", "status"])
    output = result.stdout + result.stderr
    if result.returncode != 0:
        print("error: gh is not authenticated.", file=sys.stderr)
        if output.strip():
            print(output.strip(), file=sys.stderr)
        print("\nRun: gh auth login", file=sys.stderr)
        sys.exit(1)

    match = re.search(r"Token scopes:(.*)", output)
    if match is None:
        print(
            "warning: could not determine token scopes from `gh auth status`; "
            "deletions will fail if the token lacks the delete_repo scope.",
            file=sys.stderr,
        )
        return

    scopes = {scope.strip().strip("'\"") for scope in match.group(1).split(",")}
    if "delete_repo" not in scopes:
        print(
            "error: your gh token does not have the 'delete_repo' scope, so no "
            "repository can be deleted.",
            file=sys.stderr,
        )
        print(f"Current scopes: {', '.join(sorted(s for s in scopes if s))}", file=sys.stderr)
        print("\nRun: gh auth refresh -h github.com -s delete_repo", file=sys.stderr)
        sys.exit(1)


def parse_org(raw: str) -> str:
    """Normalize an organization URL or name to a bare org login.

    Accepts forms such as https://github.com/orgs/my-org/repositories,
    https://github.com/my-org, github.com/my-org/, and my-org.
    """
    candidate = raw.strip().strip("/")
    if not candidate:
        return ""

    if "/" in candidate or candidate.lower().startswith("http"):
        if "://" not in candidate:
            candidate = "https://" + candidate
        path = urlparse(candidate).path
    else:
        path = candidate

    parts = [part for part in path.split("/") if part]
    if parts and parts[0] == "orgs":
        parts = parts[1:]
    return parts[0].strip() if parts else ""


def prompt(message: str) -> str:
    """Read a line from the user, treating EOF/interrupt as an abort."""
    try:
        return input(message)
    except (EOFError, KeyboardInterrupt):
        print("\nAborted. No repositories were deleted.")
        sys.exit(EXIT_ABORTED)


def ask_org() -> str:
    while True:
        org = parse_org(prompt("GitHub organization URL or name: "))
        if org:
            return org
        print("Please enter an organization URL or name, e.g. https://github.com/my-org")


def list_repos(org: str, limit: int) -> list[dict]:
    """Fetch the organization's repositories via gh, sorted by name."""
    result = run_gh(["repo", "list", org, "--limit", str(limit), "--json", REPO_FIELDS])
    if result.returncode != 0:
        print(f"error: could not list repositories for '{org}'.", file=sys.stderr)
        message = first_line(result.stderr) or first_line(result.stdout)
        if message:
            print(message, file=sys.stderr)
        sys.exit(1)

    try:
        repos = json.loads(result.stdout or "[]")
    except json.JSONDecodeError as exc:
        print(f"error: could not parse the repository list from gh: {exc}", file=sys.stderr)
        sys.exit(1)

    if len(repos) >= limit:
        print(
            f"warning: hit the fetch limit of {limit} repositories; the list may be "
            f"truncated. Re-run with --limit to raise it.",
            file=sys.stderr,
        )
    return sorted(repos, key=lambda repo: repo["name"].lower())


def matches(name: str, pattern: str) -> bool:
    """Case-insensitive glob match, falling back to substring for plain patterns."""
    name = name.lower()
    pattern = pattern.lower()
    if any(char in pattern for char in GLOB_CHARS):
        return fnmatch.fnmatchcase(name, pattern)
    return pattern in name


def apply_filter(repos: list[dict], pattern: str) -> list[dict]:
    return [repo for repo in repos if matches(repo["name"], pattern)]


def describe(repo: dict) -> str:
    """Build the one-line summary shown next to each repository."""
    tags = [repo["visibility"].lower()]
    if repo["isArchived"]:
        tags.append("archived")
    if repo["isFork"]:
        tags.append("fork")
    tags.append(f"updated {repo['updatedAt'][:10]}")

    line = f"{repo['name']}  ({', '.join(tags)})"
    description = (repo.get("description") or "").strip()
    if description:
        if len(description) > 60:
            description = description[:57] + "..."
        line += f"\n      {description}"
    return line


def select_repos(repos: list[dict]) -> list[dict]:
    """Walk the repositories one at a time, collecting the ones to delete."""
    print("\nAnswer y to mark a repository for deletion, n to keep it, q to stop reviewing.")
    print("Nothing is deleted until you confirm at the end.\n")

    selected: list[dict] = []
    total = len(repos)
    for index, repo in enumerate(repos, start=1):
        print(f"[{index}/{total}] {describe(repo)}")
        answer = prompt("      Delete? [y/N/q] ").strip().lower()
        if answer == "y":
            selected.append(repo)
            print("      -> marked for deletion")
        elif answer == "q":
            remaining = total - index
            print(f"\nStopped reviewing. {remaining} repositories were left unreviewed.")
            break

    return selected


def confirm(selected: list[dict], dry_run: bool) -> bool:
    """Show the full selection and require the confirmation word."""
    count = len(selected)
    print(f"\n{count} repositor{'y' if count == 1 else 'ies'} marked for deletion:\n")
    for repo in selected:
        print(f"  - {repo['nameWithOwner']}")

    if dry_run:
        print("\n(dry run: nothing will actually be deleted)")
    else:
        print("\nThis is permanent and cannot be undone.")

    answer = prompt(f"Type {CONFIRM_WORD} to proceed, anything else to cancel: ").strip()
    return answer == CONFIRM_WORD


def delete_repos(selected: list[dict], dry_run: bool) -> int:
    """Delete each selected repository, reporting per-repo success or failure."""
    print()
    deleted = 0
    failed = 0
    for repo in selected:
        name = repo["nameWithOwner"]
        if dry_run:
            print(f"  would run: gh repo delete {name} --yes")
            deleted += 1
            continue

        result = run_gh(["repo", "delete", name, "--yes"])
        if result.returncode == 0:
            print(f"  ✓ deleted {name}")
            deleted += 1
        else:
            reason = first_line(result.stderr) or first_line(result.stdout) or "unknown error"
            print(f"  ✗ failed  {name}: {reason}")
            failed += 1

    verb = "would delete" if dry_run else "deleted"
    print(f"\n{verb} {deleted}, failed {failed}")
    return 1 if failed else 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Interactively delete repositories from a GitHub organization.",
    )
    parser.add_argument("--org", help="organization URL or name (skips the prompt)")
    parser.add_argument(
        "--filter",
        dest="pattern",
        help="filter repositories by name, glob or substring (skips the prompt)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"maximum repositories to fetch (default: {DEFAULT_LIMIT})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the delete commands instead of running them",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.limit < 1:
        print("error: --limit must be at least 1.", file=sys.stderr)
        return 1

    if not sys.stdin.isatty():
        print(
            "error: this script is interactive and must be run from a terminal.",
            file=sys.stderr,
        )
        return 1

    preflight()

    if args.org:
        org = parse_org(args.org)
        if not org:
            print(f"error: could not read an organization name from '{args.org}'.", file=sys.stderr)
            return 1
    else:
        org = ask_org()

    repos = list_repos(org, args.limit)
    if not repos:
        print(f"No repositories found in '{org}'.")
        return 0

    print(f"\nFound {len(repos)} repositories in '{org}'.")

    pattern = args.pattern
    if pattern is None:
        pattern = prompt("Filter by name (glob, e.g. 'hw3-*'; blank for all): ").strip()

    if pattern:
        repos = apply_filter(repos, pattern)
        if not repos:
            print(f"No repositories in '{org}' match '{pattern}'.")
            return 0
        print(f"{len(repos)} repositories match '{pattern}'.")

    selected = select_repos(repos)
    if not selected:
        print("\nNothing selected. No repositories were deleted.")
        return 0

    if not confirm(selected, args.dry_run):
        print("\nCancelled. No repositories were deleted.")
        return 0

    return delete_repos(selected, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
