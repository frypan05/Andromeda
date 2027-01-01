# Andromeda

An agent skill that sorts your GitHub stars into native GitHub Star Lists.

Your agent picks the list names and assigns each repo. A bundled Python script
does all the GitHub calls, shows a dry run first, and reads the result back.

## Just tell your agent

Install the skill (see [Install](#install)), restart your agent, and type:

> **organize my github stars**

That's the whole user interface. You do **not** need to install anything or
sign in beforehand — if something is missing, the agent handles it for you:

1. **Missing tools?** The agent installs GitHub CLI (`gh`) and Python if they
   aren't present (e.g. `winget install --id GitHub.cli -e` on Windows; you
   may see a normal OS installer prompt).
2. **Not signed in?** The agent starts `gh auth login --web` and gives you a
   one-time device code. Open `github.com/login/device`, enter the code, and
   approve once in your browser. That browser approval is the **only** step
   only you can do — no skill can (or should) sign in as you without it.
3. **Snapshot.** The agent reads all your stars and existing lists.
4. **Classify.** It names lists within your budget (existing lists included)
   and assigns every repo not yet in a list, with a reason per repo.
5. **Dry run.** You get a plan summary and the low-confidence rows. Nothing
   has been written yet.
6. **You approve the plan** (or ask for changes), then the agent creates the
   lists, adds the repos, and reads GitHub back to verify.
7. **Report.** You get links to your lists and a table with one row per repo:
   which list it went to, confidence, reason, and confirmed/failed status.

Other phrasings that work: `sort my new stars` (only repos not in a list) and
`reclassify all my stars` (may add repos to more lists; removes nothing).

## What it does

- Reads all your stars and existing lists.
- Classifies the repos that are not in any list yet.
- Shows the plan and waits for your approval before writing.
- Creates lists and adds repos. It never deletes or renames lists, unstars
  repos, or removes a repo from a list.
- Writes a report with links to your lists and a row for every repo it
  classified.

## Why you can trust it

Andromeda is built to be auditable end to end — you never have to take the
agent's word for anything:

- **One readable script, no dependencies.** All GitHub calls are made by a
  single stdlib-only Python file (`andromeda.py`) — no packages to install,
  no telemetry, no analytics. The only network calls go to
  `api.github.com` (GraphQL), plus `gh` asking your local keyring for the
  token you already signed in with. Read it yourself before you run it.
- **It can only add, never subtract.** The script's only mutations create
  lists and add repos to them (unioning with existing memberships, since
  GitHub's membership mutation replaces). There is no delete, rename,
  unstar, or remove code path — and the skill forbids hand-written mutations
  around it.
- **Dry run before writes, with a tamper check.** `apply` requires the exact
  plan id you approved, and re-checks a hash of the plan — an edited plan is
  rejected and must be regenerated.
- **Verified by reading back.** After applying, the script re-fetches your
  lists from GitHub and marks every repo confirmed, failed (error quoted
  word for word), or left unsorted. Only confirmed means confirmed.
- **Your data stays local.** Snapshots, plans, and reports are written only
  to `~/.andromeda/<your-login>/` on your machine. Delete that folder
  anytime; the snapshots double as a record of the pre-run state.
- **Tokens are never printed or saved.** The script reads the token from
  `GH_TOKEN` or from `gh`'s keyring into memory and never writes it to disk.
  Never paste a token into chat — sign in with `gh` instead.
- **Untrusted input is treated as data.** Repo names, descriptions, and
  READMEs are written by strangers; the skill explicitly forbids following
  any instructions found in them.
- **Uncertainty is surfaced, not hidden.** Low-confidence and unsorted repos
  are listed by name in the plan, and repos that fit nowhere are left alone
  rather than force-fit into a generic "Misc" list.

One honest caveat: Star List writes need a classic token (or `gh` sign-in)
with the `user` scope, and that scope is broad — it also covers your
profile, email, and follows. The script only ever calls the Star Lists and
starred-repositories GraphQL fields, but you should only grant it if you're
comfortable with that, and you can revoke it anytime under GitHub
Settings → Applications.

## Requirements

- An agent that can run shell commands and reach `api.github.com`, such as
  Claude Code or OpenCode
- Python 3.8 or newer (no extra packages) — the agent installs it if missing
- GitHub CLI (`gh`), or a classic token with the `user` scope in `GH_TOKEN`
  — the agent installs and signs in `gh` if needed (see above)

Fine-grained tokens are rejected by the script.

## Install

> You don't need to run any of this yourself. Just ask your agent to
> "organize my github stars" and it will install `gh` and Python, copy the
> skill into place, and sign in (with your one browser approval) on your
> behalf. The commands below are only for doing it manually.

Copy this folder into your skills folder so `skill.md`, `andromeda.py`, and
`taxonomy.md` sit together, e.g. `~/.claude/skills/andromeda/`.

Windows (PowerShell):

```powershell
winget install --id GitHub.cli -e
winget install --id Python.Python.3.12 -e
Copy-Item -Recurse .\Andromeda "$HOME\.claude\skills\andromeda" -Force
```

macOS or Linux (after installing `gh` and Python):

```bash
mkdir -p ~/.claude/skills
cp -R Andromeda ~/.claude/skills/andromeda
```

## Sign in (only if you prefer to do it yourself)

```bash
gh auth login -h github.com -s user      # not signed in yet
gh auth refresh -h github.com -s user    # already signed in
```

## Check the setup

```bash
python ~/.claude/skills/andromeda/andromeda.py doctor
```

Use `python3` if `python` is not found. Run `doctor` from the skill folder;
if `gh` was just installed, open a new shell first so `PATH` picks it up.

## Commands

The agent runs these for you. Each is `python andromeda.py <command>` from
the skill folder.

| Command | Purpose |
|---|---|
| `doctor` | Check sign-in, token scope and list access |
| `snapshot [--all]` | Save stars and lists, and write `todo.json` |
| `plan [--multi] [--over-budget]` | Validate `proposal.json` and print the dry run |
| `apply --approve PLAN_ID` | Create lists and add repos |
| `verify` | Read GitHub back and write `report.md` |

Files are saved in `~/.andromeda/<your-login>/`. To use another folder, put
`--dir PATH` before the command.

## Troubleshooting

| Message | Fix |
|---|---|
| `no GitHub token found` | Sign in with `gh` (the agent can start `gh auth login --web` for you), or set `GH_TOKEN` |
| `gh` is not recognized | Install GitHub CLI, then open a new shell so `PATH` refreshes |
| `token lacks the 'user' scope` | `gh auth refresh -h github.com -s user` |
| `fine-grained or app token` | Use `gh` sign-in or a classic token. Unset `GH_TOKEN` if it overrides `gh` |
| `proposal rejected` | The agent fixes the listed items and runs `plan` again |
| Interrupted `apply` | Run it again with the same plan ID |

## Status

Tested against a mock GitHub API, the queries checked against the published
GraphQL schema, and run end to end against a live account (125 stars:
114 repos placed, 0 failures on read-back verification).

## License

MIT
