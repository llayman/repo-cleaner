# repo-cleaner

Interactively delete repositories from a GitHub organization using the [`gh`](https://cli.github.com/) CLI.

Built for cleaning up orgs that accumulate a lot of repos — GitHub Classroom orgs in
particular — where the web UI only lets you delete one repository at a time.

## Requirements

- Python 3 (standard library only — nothing to install, no virtualenv needed)
- The `gh` CLI, authenticated with the **`delete_repo`** scope:

  ```sh
  gh auth refresh -h github.com -s delete_repo
  ```

  The script checks this up front and stops with that command if the scope is missing,
  so you don't answer a few hundred prompts only to hit permission errors.

## Usage

```sh
python3 repo_cleaner.py
```

You'll be asked for an organization URL or name. All of these work:

- `https://github.com/orgs/my-org/repositories`
- `https://github.com/my-org`
- `github.com/my-org`
- `my-org`

The script then lists the org's repositories and offers an optional name filter. A pattern
containing `*`, `?`, or `[` is treated as a glob (`hw3-*`); anything else is a substring
match (`hw3`). Matching is case-insensitive.

Each remaining repository is shown in turn with its visibility, archived/fork status, last
update date, and description:

```
[12/214] hw3-jsmith  (private, updated 2024-03-14)
      Delete? [y/N/q]
```

- `y` — mark for deletion
- `n` or Enter — keep
- `q` — stop reviewing and jump straight to the confirmation step

Nothing is deleted during this pass. At the end the full list of marked repositories is
printed and you must type `DELETE` (exactly) to proceed. Anything else cancels.

### Options

| Flag | Description |
| --- | --- |
| `--org ORG` | Organization URL or name; skips the prompt |
| `--filter PATTERN` | Name filter; skips the filter prompt |
| `--limit N` | Maximum repositories to fetch (default 1000) |
| `--dry-run` | Run the whole flow but print the `gh repo delete` commands instead of executing them |

### Try it safely first

```sh
python3 repo_cleaner.py --org my-org --dry-run
```

## Notes

- Deleting a repository is permanent. Use `--dry-run` before a real run against an org
  you care about.
- The script must be run from a terminal; it refuses to run with piped stdin so it can
  never proceed unattended.
- Ctrl-C at any prompt aborts without deleting anything.
- A single failed deletion doesn't stop the run — failures are reported per repository
  and summarized at the end, and the script exits non-zero if any failed.
