# Andromeda

An agent skill that sorts your GitHub stars into native GitHub Star Lists.

Your agent picks the list names and assigns each repo. A bundled Python script
does all the GitHub calls, shows a dry run first, and reads the result back.

## What it does

- Reads all your stars and existing lists.
- Classifies the repos that are not in any list yet.
- Shows the plan and waits for your approval before writing.
- Creates lists and adds repos. It never deletes or renames lists, unstars
  repos, or removes a repo from a list.
- Writes a report with links to your lists and a row for every repo it
  classified.

## Requirements

- An agent that can run shell commands and reach `api.github.com`, such as
  Claude Code or OpenCode
- Python 3.8 or newer (no extra packages)
- GitHub CLI (`gh`), or a classic token with the `user` scope in `GH_TOKEN`

Fine-grained tokens are rejected by the script. The `user` scope also grants
write access to your profile, email and follows, so use it only if you are
comfortable with that.

## Install

Unzip `andromeda.zip` into your skills folder, so that the file
`.claude/skills/andromeda/SKILL.md` exists in your home folder.

Windows (PowerShell):

```powershell
winget install --id GitHub.cli -e
winget install --id Python.Python.3.12 -e
Expand-Archive "$HOME\Downloads\andromeda.zip" "$HOME\.claude\skills" -Force
```

macOS or Linux (after installing `gh` and Python):

```bash
mkdir -p ~/.claude/skills
unzip -o ~/Downloads/andromeda.zip -d ~/.claude/skills
```

## Sign in

```bash
gh auth login -h github.com -s user      # not signed in yet
gh auth refresh -h github.com -s user    # already signed in
```

## Check the setup

```bash
python ~/.claude/skills/andromeda/scripts/andromeda.py doctor
```

Use `python3` if `python` is not found.

## Use

Restart your agent and ask:

- `organize my GitHub stars`
- `sort my new stars` (only repos not in a list)
- `reclassify all my stars` (may add repos to more lists; removes nothing)

## Commands

The agent runs these for you. Each is `python scripts/andromeda.py <command>`.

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
| `no GitHub token found` | Sign in with `gh`, or set `GH_TOKEN` |
| `token lacks the 'user' scope` | `gh auth refresh -h github.com -s user` |
| `fine-grained or app token` | Use `gh` sign-in or a classic token. Unset `GH_TOKEN` if it overrides `gh` |
| `proposal rejected` | The agent fixes the listed items and runs `plan` again |
| Interrupted `apply` | Run it again with the same plan ID |

## Status

Tested against a mock GitHub API, and the queries were checked against the
published GraphQL schema. It has not yet been run against a live account.

## License

MIT