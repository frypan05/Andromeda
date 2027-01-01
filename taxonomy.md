# Naming and classification

## How many lists

Count existing plus new lists. GitHub allows 32.

| Stars | Maximum lists |
|---|---|
| up to 50 | 6 |
| 51-200 | 10 |
| 201-500 | 14 |
| over 500 | 20 |

A new list needs at least max(4, 3% of all stars) repos. Fold smaller groups
into the nearest list.

## Names

- Name by use or domain, not programming language, unless one language's
  ecosystem is large enough to stand alone.
- Make each name wide enough to absorb synonyms, 32 characters or fewer:
  "LLMs, Agents & AI Apps", not separate AI, LLM and Agents lists.
- Reuse a fitting existing list before creating one. Treat plurals and
  abbreviations (k8s and Kubernetes) as the same idea.
- Prefer durable words over product names or hype.
- No "Misc", "Other" or "Stuff". "Needs Sorting" is allowed as a temporary
  inbox; leaving a repo unsorted (`"list": null`) is also fine.
- Give each new list one sentence saying what belongs and what does not.

Examples: "Terminal, Shell & CLI Tools", "Cloud, DevOps & SRE",
"Security, Privacy & OSINT", "Notes, Docs & Productivity".

## Evidence

Use topics first, then name and description. Language alone never decides.
For a low-confidence repo, open its README if you can.

- high: an explicit topic or phrase
- medium: plausible but generic evidence
- low: sparse or ambiguous

The reason field quotes the signal in a few words.