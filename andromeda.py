#!/usr/bin/env python3
"""Andromeda: organize GitHub stars into native Star Lists (stdlib only).

Commands: doctor, snapshot, plan, apply, verify. The agent writes proposal.json;
this script does every GitHub call. It only creates lists and adds memberships.
"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com/graphql"
BATCH = 20
INBOX = "Needs Sorting"
BANNED = {"misc", "miscellaneous", "other", "others", "stuff", "coolstuff", "random"}
LOGIN_HINT = (
    "Fix: gh auth login -h github.com -s user   (not logged in yet)\n"
    "  or: gh auth refresh -h github.com -s user (already logged in)\n"
    "  or: set GH_TOKEN to a CLASSIC token with the 'user' scope"
)

STARS_Q = """query($after: String) { viewer { starredRepositories(first: 100, after: $after,
 orderBy: {field: STARRED_AT, direction: DESC}) { totalCount pageInfo { hasNextPage endCursor }
 nodes { id nameWithOwner url description primaryLanguage { name }
 repositoryTopics(first: 10) { nodes { topic { name } } } } } } }"""
LISTS_Q = """query($after: String) { viewer { lists(first: 32, after: $after) {
 pageInfo { hasNextPage endCursor } nodes { id name slug description isPrivate
 items(first: 100) { totalCount pageInfo { hasNextPage endCursor }
 nodes { ... on Repository { id } } } } } } }"""
ITEMS_Q = """query($id: ID!, $after: String) { node(id: $id) { ... on UserList {
 items(first: 100, after: $after) { pageInfo { hasNextPage endCursor }
 nodes { ... on Repository { id } } } } } }"""
CREATE_M = """mutation($name: String!, $description: String!, $isPrivate: Boolean!) {
 createUserList(input: {name: $name, description: $description, isPrivate: $isPrivate}) {
 list { id name slug } } }"""


def die(msg):
    sys.exit("ERROR: " + msg)


def get_token():
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(var):
            return os.environ[var].strip()
    try:
        out = subprocess.run(["gh", "auth", "token", "-h", "github.com"],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    die("no GitHub token found.\n" + LOGIN_HINT)


class Client:
    def __init__(self, token):
        self.token = token
        self.scopes = None

    def post(self, query, variables, retry_server_errors):
        """Return the raw GraphQL body. Backs off on rate limits."""
        data = json.dumps({"query": query, "variables": variables}).encode()
        for attempt in range(6):
            req = urllib.request.Request(API, data=data, headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
                "User-Agent": "andromeda-skill"})
            wait = min(2 ** attempt * 5, 120)
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    self.scopes = resp.headers.get("X-OAuth-Scopes")
                    body = json.load(resp)
                if not any(e.get("type") == "RATE_LIMITED" for e in body.get("errors", [])) \
                        or body.get("data"):
                    return body
            except urllib.error.HTTPError as err:
                text = err.read().decode(errors="replace")
                limited = err.code == 429 or (err.code == 403 and "rate limit" in text.lower())
                if not limited and not (retry_server_errors and err.code >= 500):
                    die(f"GitHub HTTP {err.code}: {text[:300]}")
                wait = int(err.headers.get("Retry-After") or wait)
            except urllib.error.URLError as err:
                if not retry_server_errors:
                    die(f"network error: {err.reason}. Re-run to resume.")
            print(f"  waiting {wait}s before retrying", file=sys.stderr)
            time.sleep(wait)
        die("gave up after repeated rate limits or server errors. Re-run later to resume.")

    def query(self, query, variables=None, write=False):
        body = self.post(query, variables or {}, retry_server_errors=not write)
        if body.get("errors"):
            die("GraphQL: " + "; ".join(e.get("message", "?") for e in body["errors"]))
        return body["data"]


def norm(name):
    return re.sub(r"[\W_]", "", name.lower().replace("&", "and"))


def paginate(fetch):
    after = None
    while True:
        page = fetch(after)
        yield page
        if not page["pageInfo"]["hasNextPage"]:
            return
        after = page["pageInfo"]["endCursor"]


def fetch_login(client):
    return client.query("query { viewer { login } }")["viewer"]["login"]


def fetch_stars(client):
    stars, total = [], 0
    for page in paginate(lambda a: client.query(STARS_Q, {"after": a})["viewer"]["starredRepositories"]):
        total = page["totalCount"]
        stars += [{
            "id": n["id"], "repo": n["nameWithOwner"], "url": n["url"],
            "description": n["description"] or "",
            "language": (n["primaryLanguage"] or {}).get("name", ""),
            "topics": [t["topic"]["name"] for t in n["repositoryTopics"]["nodes"]],
        } for n in page["nodes"] if n]
    if len(stars) != total:
        print(f"WARNING: fetched {len(stars)} stars but GitHub reports {total}", file=sys.stderr)
    return stars


def fetch_lists(client):
    lists = []
    for page in paginate(lambda a: client.query(LISTS_Q, {"after": a})["viewer"]["lists"]):
        for node in page["nodes"]:
            items = node.pop("items")
            nodes, info = list(items["nodes"]), items["pageInfo"]
            while info["hasNextPage"]:
                more = client.query(ITEMS_Q, {"id": node["id"], "after": info["endCursor"]})["node"]["items"]
                nodes += more["nodes"]
                info = more["pageInfo"]
            # Writes replace a repo's whole membership, so a partial read is unsafe.
            if len(nodes) < items["totalCount"]:
                die(f"list '{node['name']}' returned {len(nodes)} of {items['totalCount']} items. "
                    "Stopping: writing now could remove repos from it.")
            node["repo_ids"] = [n["id"] for n in nodes if n and n.get("id")]
            lists.append(node)
    return lists


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = obj if isinstance(obj, str) else json.dumps(obj, indent=2, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def load(path):
    if not path.exists():
        die(f"{path} not found. Run the earlier step first.")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as err:
        die(f"{path} is not valid JSON: {err}")


def workdir(args, login):
    return Path(args.dir) if args.dir else Path.home() / ".andromeda" / login


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def cmd_doctor(client, args):
    login = fetch_login(client)
    if client.scopes is None:
        die("this is a fine-grained or app token; Star List writes need a classic token.\n" + LOGIN_HINT)
    if "user" not in [s.strip() for s in client.scopes.split(",")]:
        die(f"token lacks the 'user' scope (has: {client.scopes or 'none'}).\n" + LOGIN_HINT)
    client.query(LISTS_Q, {"after": None})
    print(f"OK: signed in as {login}, 'user' scope present, Star Lists readable.")


def cmd_snapshot(client, args):
    login = fetch_login(client)
    out = workdir(args, login)
    stars, lists = fetch_stars(client), fetch_lists(client)
    listed = {i for l in lists for i in l["repo_ids"]}
    todo = [s for s in stars if args.all or s["id"] not in listed]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    snap = {"login": login, "taken": stamp, "stars": stars, "lists": lists,
            "todo_ids": [s["id"] for s in todo]}
    save(out / "snapshot.json", snap)
    save(out / "history" / f"snapshot-{stamp}.json", snap)
    save(out / "todo.json", {
        "total_stars": len(stars),
        "existing_lists": [{"name": l["name"], "description": l["description"] or "",
                            "repos": len(l["repo_ids"])} for l in lists],
        "repos": [{k: v for k, v in s.items() if k not in ("id", "url")} for s in todo]})
    print(f"{len(stars)} stars, {len(lists)} lists, {len(todo)} to classify\n"
          f"Read: {out / 'todo.json'}\nWrite: {out / 'proposal.json'}")


def ceiling(total):
    return 6 if total <= 50 else 10 if total <= 200 else 14 if total <= 500 else 20


def build_plan(snap, proposal, multi=False, over_budget=False):
    errors = []
    stars = {s["repo"].lower(): s for s in snap["stars"]}
    todo_ids = set(snap["todo_ids"])
    todo = {s["repo"].lower() for s in snap["stars"] if s["id"] in todo_ids}
    existing = {norm(l["name"]): l for l in snap["lists"]}
    new = {}
    for item in proposal.get("lists", []):
        name = item.get("name", "").strip()
        key = norm(name)
        if not key:
            errors.append(f"list name '{name}' is empty or has no letters or digits")
        elif key in existing:
            continue
        elif key in new:
            errors.append(f"duplicate list name: {name}")
        elif len(name) > 32:
            errors.append(f"list name over 32 characters: {name}")
        elif key in BANNED:
            errors.append(f"generic list name not allowed: {name}")
        else:
            new[key] = {"name": name, "description": item.get("description", "").strip(),
                        "private": bool(item.get("private", False))}

    rows, seen, pairs = [], set(), set()
    for a in proposal.get("assignments", []):
        repo = a.get("repo", "").lower()
        target = (a.get("list") or "").strip()
        key = norm(target) if target else None
        if repo not in stars:
            errors.append(f"not in your stars: {a.get('repo')}")
            continue
        if repo not in todo:
            errors.append(f"not in todo.json (use snapshot --all to reclassify): {a.get('repo')}")
        if (repo, key) in pairs or (repo in seen and not multi):
            errors.append(f"assigned more than once: {a.get('repo')}")
        seen.add(repo)
        pairs.add((repo, key))
        if target and key not in existing and key not in new:
            errors.append(f"unknown list '{target}' for {a.get('repo')}")
            continue
        name = (existing.get(key) or new.get(key))["name"] if target else None
        rows.append({"repo": stars[repo]["repo"], "id": stars[repo]["id"],
                     "url": stars[repo]["url"], "list": name,
                     "confidence": str(a.get("confidence", "low")).lower(),
                     "reason": a.get("reason", "")})
    for repo in sorted(todo - seen):
        errors.append(f"missing from proposal: {stars[repo]['repo']}")

    minimum = max(4, math.ceil(len(stars) * 0.03))
    used = []
    for key, item in new.items():
        count = sum(1 for r in rows if r["list"] == item["name"])
        if count:
            used.append(item)
        if count and count < minimum and key != norm(INBOX):
            errors.append(f"new list '{item['name']}' has {count} repos, needs {minimum}: merge it")
    total_lists = len(existing) + len(used)
    if used and total_lists > 32:
        errors.append(f"{total_lists} lists exceeds GitHub's limit of 32")
    elif used and total_lists > ceiling(len(stars)) and not over_budget:
        errors.append(f"{total_lists} lists exceeds the budget of {ceiling(len(stars))}; "
                      "merge lists, or pass --over-budget if the user agrees")
    if errors:
        die(f"proposal rejected ({len(errors)} problems):\n- " + "\n- ".join(errors[:40]))
    plan = {"login": snap["login"], "new_lists": used, "rows": rows}
    plan["plan_id"] = plan_hash(plan)
    return plan


def plan_hash(plan):
    core = {k: plan[k] for k in ("login", "new_lists", "rows")}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:10]


def table(rows, extra=None):
    out = ["| # | Repository | List | Confidence | Reason |" + (" Status |" if extra else ""),
           "|---|---|---|---|---|" + ("---|" if extra else "")]
    for i, r in enumerate(rows, 1):
        line = (f"| {i} | [{r['repo']}]({r['url']}) | {cell(r['list'] or '(unsorted)')} "
                f"| {cell(r['confidence'])} | {cell(r['reason'])} |")
        out.append(line + (f" {cell(extra[i - 1])} |" if extra else ""))
    return "\n".join(out) + "\n"


def cmd_plan(client, args):
    login = fetch_login(client)
    out = workdir(args, login)
    snap = load(out / "snapshot.json")
    plan = build_plan(snap, load(out / "proposal.json"), args.multi, args.over_budget)
    save(out / "plan.json", plan)
    new = {l["name"]: l for l in plan["new_lists"]}
    summary = ["| List | Status | Repos | Examples |", "|---|---|---|---|"]
    for name in sorted({r["list"] for r in plan["rows"] if r["list"]}):
        repos = [r["repo"] for r in plan["rows"] if r["list"] == name]
        status = "reuse"
        if name in new:
            status = "create (private)" if new[name]["private"] else "create (public)"
        summary.append(f"| {cell(name)} | {status} | {len(repos)} | {', '.join(repos[:3])} |")
    check = [r for r in plan["rows"] if not r["list"] or r["confidence"] == "low"]
    head = (f"# DRY RUN for @{login} - plan {plan['plan_id']}\n\n" + "\n".join(summary) +
            f"\n\nLow confidence or unsorted: {len(check)}\n\n" + (table(check) if check else ""))
    save(out / "preview.md", head + "\n## All assignments\n\n" + table(plan["rows"]))
    print(head + f"\nFull table: {out / 'preview.md'}\nNothing has been written to GitHub.\n"
          f"After the user approves: apply --approve {plan['plan_id']}")


def load_plan(args, login):
    plan = load(workdir(args, login) / "plan.json")
    if plan["login"] != login:
        die(f"plan belongs to {plan['login']}, but the token is for {login}")
    if plan["plan_id"] != plan_hash(plan):
        die("plan.json was edited after it was generated. Run 'plan' again.")
    return plan


def cmd_apply(client, args):
    login = fetch_login(client)
    out = workdir(args, login)
    plan = load_plan(args, login)
    if args.approve != plan["plan_id"]:
        die(f"approval id does not match the current plan ({plan['plan_id']})")
    by_name = {norm(l["name"]): l for l in fetch_lists(client)}  # live state, not the snapshot
    for item in plan["new_lists"]:
        if norm(item["name"]) not in by_name:
            made = client.query(CREATE_M, {"name": item["name"], "description": item["description"],
                                           "isPrivate": item["private"]}, write=True)
            made = made["createUserList"]["list"]
            made["repo_ids"] = []
            by_name[norm(item["name"])] = made
            print(f"created list: {item['name']}")
    wanted = {}
    for r in plan["rows"]:
        if r["list"]:
            if norm(r["list"]) not in by_name:
                die(f"list '{r['list']}' no longer exists. Run snapshot and plan again.")
            wanted.setdefault(r["id"], set()).add(by_name[norm(r["list"])]["id"])
    current = {}
    for l in by_name.values():
        for repo_id in l["repo_ids"]:
            current.setdefault(repo_id, set()).add(l["id"])
    # Union with current lists: the mutation replaces the whole membership.
    changes = [(repo_id, sorted(current.get(repo_id, set()) | target))
               for repo_id, target in wanted.items()
               if not target <= current.get(repo_id, set())]
    print(f"{len(changes)} repos to update")
    failures = {}
    for start in range(0, len(changes), BATCH):
        chunk = changes[start:start + BATCH]
        params, fields, variables = [], [], {}
        for i, (repo_id, list_ids) in enumerate(chunk):
            params.append(f"$item{i}: ID!, $lists{i}: [ID!]!")
            fields.append(f"r{i}: updateUserListsForItem(input: {{itemId: $item{i}, listIds: $lists{i}}}) "
                          "{ clientMutationId }")
            variables[f"item{i}"], variables[f"lists{i}"] = repo_id, list_ids
        body = client.post(f"mutation({', '.join(params)}) {{ {' '.join(fields)} }}",
                           variables, retry_server_errors=False)
        for err in body.get("errors", []):
            if err.get("type") == "INSUFFICIENT_SCOPES":
                die("token lacks the 'user' scope.\n" + LOGIN_HINT)
            path = err.get("path") or []
            hit = [int(p[1:]) for p in path[:1] if re.fullmatch(r"r\d+", str(p))]
            for i in hit or range(len(chunk)):
                failures[chunk[i][0]] = err.get("message", "unknown error")
        print(f"  {min(start + BATCH, len(changes))}/{len(changes)}")
        time.sleep(1)
    save(out / "failures.json", failures)
    print(f"done, {len(failures)} failed. Now run: verify")


def cmd_verify(client, args):
    login = fetch_login(client)
    out = workdir(args, login)
    plan = load_plan(args, login)
    by_name = {norm(l["name"]): l for l in fetch_lists(client)}
    errors = load(out / "failures.json") if (out / "failures.json").exists() else {}
    status, bad = [], 0
    for r in plan["rows"]:
        if not r["list"]:
            status.append("left unsorted")
        elif r["id"] in by_name.get(norm(r["list"]), {}).get("repo_ids", []):
            status.append("confirmed")
        else:
            bad += 1
            status.append("FAILED: " + errors.get(r["id"], "not found on read-back"))
    lines = [f"# GitHub Star Lists for @{login}", "",
             f"{status.count('confirmed')} confirmed, {bad} failed, "
             f"{status.count('left unsorted')} unsorted", "", "| List | Repos now |", "|---|---|"]
    for name in sorted({r["list"] for r in plan["rows"] if r["list"]}):
        l = by_name.get(norm(name))
        lines.append(f"| [{cell(name)}](https://github.com/stars/{login}/lists/{l['slug']}) "
                     f"| {len(l['repo_ids'])} |" if l else f"| {cell(name)} | missing |")
    summary = "\n".join(lines) + "\n"
    save(out / "report.md", summary + "\n" + table(plan["rows"], status))
    print(summary + f"\nFull table: {out / 'report.md'}")
    if bad:
        sys.exit(1)


def main(argv=None, client=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", help="work folder (default ~/.andromeda/<login>)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    sub.add_parser("snapshot").add_argument("--all", action="store_true",
                                            help="include repos already in a list")
    p = sub.add_parser("plan")
    p.add_argument("--multi", action="store_true", help="allow several lists per repo")
    p.add_argument("--over-budget", action="store_true")
    sub.add_parser("apply").add_argument("--approve", required=True, metavar="PLAN_ID")
    sub.add_parser("verify")
    args = parser.parse_args(argv)
    client = client or Client(get_token())
    {"doctor": cmd_doctor, "snapshot": cmd_snapshot, "plan": cmd_plan,
     "apply": cmd_apply, "verify": cmd_verify}[args.cmd](client, args)


if __name__ == "__main__":
    main()