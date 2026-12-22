"""Triage public GitHub metadata. Only newly submitted, exact repeats can close."""
import json
import os
from pathlib import Path
import re
import subprocess

MARK = "<!-- csrusb-triage:v1"
KINDS = {"Issue": "issues", "PullRequest": "pullRequests", "Discussion": "discussions"}
TOPICS = {
    "startup": r"\b(boot(?:s|ing)?|startup|warm start|cold start|initiali[sz]ation|read local version)\b",
    "usb": r"\b(usb|xhci?|xh[a-z]1|replug|hot[- ]?plug|reattach\w*|0a12:0001|interrupt[- ]in)\b",
    "ble": r"\b(ble|le|advertis\w+|corebluetooth|scan\w*|0x200[acde9]|654|712)\b",
    "classic audio": r"\b(a2dp|sbc|classic audio|speaker|audio|playback|jbl)\b",
    "stability": r"\b(sleep|wake|restarts?|stability|panic|crash\w*|hangs?|dropouts?)\b",
    "build": r"\b(build or packaging|build failure|build error|compil\w+|packaging|linker|xcode|clang|checksums?)\b",
    "automation": r"\b(workflows?|github actions|triage bot|issue forms?)\b",
    "documentation": r"\b(readme|documentation|docs|typo)\b",
}
DEVICES = {
    "MX Master 4": r"\bmx[ -]?master[ -]?4\b",
    "JBL Charge 5": r"\bjbl[ -]?charge[ -]?5\b",
    "Galaxy S26 Ultra": r"\b(?:galaxy[ -]?)?s26[ -]?ultra\b",
    "CSR8510": r"\b(csr[ -]?8510\w*|0a12:0001|bt dongle10)\b",
}
PREFIXES = {"[bug]": "bug", "[feature]": "enhancement", "[hardware]": "hardware report"}
CATEGORIES = {"q-a": "question", "ideas": "enhancement", "show-and-tell": "hardware report",
              "announcements": "announcement"}
STOP = set("a an and are as at by for from how i in is it my of on or the this to with when "
           "after before does do have macos bluetooth csrusbfixup sequoia issue bug hardware "
           "feature question possible problem report expected actual steps behavior version".split())


def text(value):
    return " ".join(value.casefold().split())


def clean(body):
    """Ignore template headings, blank prompts, checklists, quotes and comments for similarity."""
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r"https?://\S+", "", body)
    lines = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith(("#", ">", "- [", "_No response_", "```")) or line.endswith(":"):
            continue
        lines.append(line)
    return text(" ".join(lines))


def words(s):
    return set(re.findall(r"[\w.-]+", s.casefold())) - STOP - {"-", "."}


def jaccard(a, b):
    return len(a & b) / max(1, len(a | b))


def labels(item):
    return {v["name"] for v in item["labels"]["nodes"]}


def category(item):
    return (item.get("category") or {}).get("slug", "")


def details(item):
    title = text(item["title"])
    body = clean(item.get("body") or "")
    content = title + " " + body
    devices = {name for name, pattern in DEVICES.items() if re.search(pattern, content)}
    return title, body, devices


def classify(item, paths=()):
    title, body, devices = details(item)
    if category(item) == "announcements":
        return {"announcement"}
    result = {name for name, pattern in TOPICS.items() if re.search(pattern, title + " " + body)}
    result.update(devices)
    if item["__typename"] == "Issue":
        result.update(label for prefix, label in PREFIXES.items() if title.startswith(prefix))
    if category(item) in CATEGORIES:
        result.add(CATEGORIES[category(item)])
    for path in paths:
        if path.startswith(".github/"):
            result.add("automation")
        if path.endswith(".md") or path.startswith("docs/"):
            result.add("documentation")
        if path.startswith(("tools/test_", "scripts/test", "scripts/ci", ".github/automation/test_")):
            result.add("tests")
        if path.startswith(("scripts/build", "scripts/bootstrap", "scripts/package", "scripts/distribute")):
            result.add("build")
    return result


def missing(item):
    title, body, _ = details(item)
    gaps = []
    if not re.sub(r"^\[[^]]+\]\s*", "", title).strip():
        gaps.append("a descriptive title")
    if len(body) < 15:
        gaps.append("a description of the problem or change")
    raw = item.get("body") or ""
    prompts = {
        "Expected": "expected behavior", "Actual": "actual behavior", "Steps": "steps to reproduce",
        "Successful attempts / total attempts": "attempt counts", "Goal": "the goal",
        "Proposed change": "the proposed change", "Success criteria": "how to verify it",
        "My question": "the question", "Current problem": "the problem",
        "What I would like to discuss": "the topic", "Change": "what changed",
        "Results": "verification results",
    }
    lines = [line.strip().removeprefix("- ") for line in raw.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if not line.endswith(":") or line[:-1] not in prompts:
            continue
        # An answer on the next line counts, including a multi-line explanation.
        following = lines[i + 1] if i + 1 < len(lines) else ""
        if not following or following.startswith(("#", "<!--")) or re.match(r"^[A-Za-z /,]+:", following):
            gaps.append(prompts[line[:-1]])
    return gaps


def exact(item, prior):
    """A shared model, a similar title, or matching template text never suffices."""
    if item["__typename"] != prior["__typename"] or category(item) != category(prior):
        return False
    if not (item.get("author") or {}).get("login") or item["author"] != prior.get("author"):
        return False
    if prior["closed"] or prior.get("locked") or "duplicate" in labels(prior):
        return False
    if item["__typename"] == "PullRequest":
        if not item.get("headRefOid") or not item.get("baseRefName"):
            return False
        if any(item.get(k) != prior.get(k) for k in ("headRefOid", "baseRefName")):
            return False
    return (text(item["title"]) == text(prior["title"]) and
            text(item.get("body") or "") == text(prior.get("body") or "") and
            len(clean(item.get("body") or "")) >= 40 and not missing(item))


def match(item, pool):
    title, body, devices = details(item)
    title_terms, body_terms = words(title), words(body)
    matches = []
    for prior in pool:
        if prior["number"] >= item["number"] or category(prior) == "announcements":
            continue
        if {"skip triage", "duplicate", "invalid"} & labels(prior):
            continue
        if (item["__typename"] == "PullRequest") != (prior["__typename"] == "PullRequest"):
            continue  # A pull request fixing an issue is not a repeat submission.
        other_title, other_body, other_devices = details(prior)
        ot, ob = words(other_title), words(other_body)
        overlap = len(title_terms & ot)
        t, b = jaccard(title_terms, ot), jaccard(body_terms, ob)
        if exact(item, prior):
            return "repeat", prior
        if ((overlap >= 3 and t >= 0.75) or
                (overlap >= 2 and t >= 0.50 and b >= 0.45 and len(body_terms & ob) >= 6) or
                (b >= 0.85 and len(body_terms & ob) >= 12)):
            matches.append((2, t + b, prior))
        elif devices & other_devices:
            matches.append((1, t + b, prior))
    if not matches:
        return None, None
    rank, _, best = max(matches, key=lambda m: (m[0], m[1], -m[2]["number"]))
    return ("similar" if rank == 2 else "device"), best


def plan(item, pool, paths=(), new=False):
    wanted = classify(item, paths)
    if category(item) == "announcements":
        return wanted, "", None
    if new:
        wanted.add("needs triage")
    gaps = missing(item)
    state, prior = match(item, pool)
    notes = []
    close = None
    if prior:
        ref = f"#{prior['number']}"
        if state == "repeat" and new:
            close = prior
            wanted.discard("needs triage")
            wanted.add("duplicate")
            notes.append(f"This repeats {ref} from the same author. I’m closing the newer submission "
                         f"to keep the conversation in {ref}. If there’s a difference, reopen this one "
                         "with the new details or ask a maintainer to reopen it.")
        elif state in ("repeat", "similar"):
            wanted.add("possible duplicate")
            notes.append(f"**Possible match** · {ref}. Please compare the symptoms and versions. "
                         "This stays open for review.")
        elif state == "device" and (new or "needs triage" in labels(item)):
            notes.append(f"**Related hardware** · {ref} mentions the same device. "
                         "Different symptoms and independent test results are useful here.")
    if gaps:
        wanted.add("needs info")
        notes.append("Please edit the post to include " + ", ".join(gaps) +
                     ". Leave out logs, addresses, keys and EFI files.")
    return wanted, "\n\n".join(notes), close


def graphql(query, **variables):
    """Pass metadata as JSON values. Never place a title, path or body in a shell."""
    request = json.dumps({"query": query, "variables": variables}).encode()
    proc = subprocess.run(["gh", "api", "graphql", "--input", "-"], input=request,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
    try:
        response = json.loads(proc.stdout)
    except ValueError:
        raise RuntimeError("GitHub API failed (no response). Check permissions and rate limits.") from None
    if proc.returncode or response.get("errors"):
        codes = [e.get("type", "GraphQL") for e in response.get("errors", [])]
        raise RuntimeError("GitHub API error " + str(codes) + " in " + query.split("{")[0][:64])
    return response["data"]


def pages(query, parent, field, **variables):
    cursor = None
    while True:
        data = graphql(query, cursor=cursor, **variables)[parent][field]
        yield from data["nodes"]
        if not data["pageInfo"]["hasNextPage"]:
            break
        cursor = data["pageInfo"]["endCursor"]


def catalog(owner, name):
    for kind, field in KINDS.items():
        extra = {"Issue": "", "PullRequest": "baseRefName headRefOid", "Discussion": "category { slug }"}[kind]
        query = """query Catalog($owner:String!, $name:String!, $cursor:String) {
          repository(owner:$owner,name:$name) {
            FIELD(first:50,after:$cursor) {
              pageInfo { hasNextPage endCursor }
              nodes {
                __typename id number title body closed locked author { login }
                labels(first:50) { nodes { name } } EXTRA
              }
            }
          }
        }""".replace("FIELD", field).replace("EXTRA", extra)
        yield from pages(query, "repository", field, owner=owner, name=name)


def connection(item, field):
    kind = item["__typename"]
    selection = "path" if field == "files" else "id body author { login }"
    query = """query Metadata($id:ID!, $cursor:String) {
      node(id:$id) { ... on KIND {
        FIELD(first:50,after:$cursor) {
          pageInfo { hasNextPage endCursor } nodes { SELECTION }
        }
      } }
    }""".replace("KIND", kind).replace("FIELD", field).replace("SELECTION", selection)
    return pages(query, "node", field, id=item["id"])


def bot_note(item):
    for comment in connection(item, "comments"):
        author = (comment.get("author") or {}).get("login")
        if author in ("github-actions", "github-actions[bot]") and comment["body"].startswith(MARK):
            return comment
    return None


def change_labels(item, ids, names, add=True):
    if not names:
        return
    op = "addLabelsToLabelable" if add else "removeLabelsFromLabelable"
    graphql("""mutation Labels($id:ID!,$ids:[ID!]!) {
      OP(input:{labelableId:$id,labelIds:$ids}) { clientMutationId }
    }""".replace("OP", op), id=item["id"], ids=[ids[n] for n in sorted(names)])


def write_note(item, old, body):
    if old and old["body"] == body:
        return
    discussion = item["__typename"] == "Discussion"
    if old:
        method, key = ("updateDiscussionComment", "commentId") if discussion else ("updateIssueComment", "id")
    else:
        method, key = ("addDiscussionComment", "discussionId") if discussion else ("addComment", "subjectId")
    query = """mutation Review($id:ID!, $body:String!) {
      METHOD(input:{KEY:$id,body:$body}) { clientMutationId }
    }""".replace("METHOD", method).replace("KEY", key)
    graphql(query, id=old["id"] if old else item["id"], body=body)


def close_repeat(item, original):
    if item["__typename"] == "Issue":
        graphql("""mutation Close($id:ID!, $first:ID!) {
          closeIssue(input:{issueId:$id, stateReason:DUPLICATE, duplicateIssueId:$first}) { clientMutationId }
        }""", id=item["id"], first=original["id"])
    elif item["__typename"] == "Discussion":
        graphql("""mutation Close($id:ID!) {
          closeDiscussion(input:{discussionId:$id, reason:DUPLICATE}) { clientMutationId }
        }""", id=item["id"])
    else:
        graphql("""mutation Close($id:ID!) {
          closePullRequest(input:{pullRequestId:$id}) { clientMutationId }
        }""", id=item["id"])


def triage(item, pool, ids, new, apply, batch):
    existing = labels(item)
    if item["closed"] or item["locked"] or "skip triage" in existing:
        return "skipped"
    paths = [x["path"] for x in connection(item, "files")] if item["__typename"] == "PullRequest" else []
    wanted, note, close = plan(item, pool, paths, new)
    managed = {"possible duplicate", "needs info"}
    old = None if batch else bot_note(item)
    # Respect labels set by people. Only remove provisional labels recorded in our own note.
    previous = {n for n in managed if old and f"|{n}|" in old["body"].split("-->", 1)[0]}
    added, removed = wanted - existing, previous - wanted
    if close and not batch:
        removed |= {"needs triage"} & existing
    if apply:
        change_labels(item, ids, added)
        change_labels(item, ids, removed, False)
        if not batch and (note or old):
            flags = "".join("|" + s + "|" for s in sorted((previous | added) & managed & wanted))
            body = f"{MARK} {flags} -->\n" + (note or "Updated after review. No further details requested.")
            write_note(item, old, body)
        if close and not batch:
            close_repeat(item, close)
    return ("labels " + (", ".join(sorted(wanted)) or "none") +
            (f" · repeat of #{close['number']}" if close else ""))


def main():
    owner, name = os.environ["GITHUB_REPOSITORY"].split("/")
    number = os.getenv("ITEM_NUMBER", "").strip()
    if number and not re.fullmatch("[1-9][0-9]{0,9}", number):
        raise ValueError("Expected a positive number")
    event = os.getenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    batch = event == "workflow_dispatch"
    if not batch and not number:
        raise ValueError("Missing event number")
    apply = os.getenv("APPLY", "false") == "true"
    action = "" if batch else json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())["action"]
    new = not batch and action in ("opened", "created")
    available = pages("""query RepoLabels($owner:String!, $name:String!, $cursor:String) {
      repository(owner:$owner, name:$name) {
        labels(first:100,after:$cursor) { pageInfo {hasNextPage endCursor} nodes{id name} }
      }
    }""", "repository", "labels", owner=owner, name=name)
    ids = {v["name"]: v["id"] for v in available}
    pool = sorted(catalog(owner, name), key=lambda i: i["number"])
    targets = [i for i in pool if str(i["number"]) == number] if number else [i for i in pool if not i["closed"]]
    if number and not targets:
        raise RuntimeError("Item not visible to GitHub API")
    log = ["## Community checks", "", "Applying changes" if apply else "Preview only", ""]
    for item in targets:
        result = triage(item, pool, ids, new, apply, batch)
        log.append(f"- {item['__typename']} #{item['number']} · {result}")
    report = "\n".join(log) + "\n"
    print(report)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report)


if __name__ == "__main__":
    main()
