"""Prepare release candidates from a successful Actions build. Read access only."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import distribute as dist

SLUG = "TahsinFaiyaz30/CSRUSBFixup"
BUILD = "build.yml"
ARTIFACT = "CSRUSBFixup-x86_64"
CHANNELS = ("alpha", "beta", "rc", "final")


def api(path, *, binary=False):
    raw = subprocess.check_output(["gh", "api", f"repos/{SLUG}/actions/{path}"])
    return raw if binary else json.loads(raw)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=dist.ROOT)


def source_ids(value):
    """A run ID, a run link or a GitHub artifact link. Empty selects the latest."""
    value = value.strip().rstrip("/")
    if not value:
        return None, None
    prefix = re.escape(dist.REPO) + "/actions/runs/"
    match = re.fullmatch(rf"(?:{prefix})?([1-9][0-9]*)(?:/artifacts/([1-9][0-9]*))?", value)
    if match:
        return match.groups()
    match = re.fullmatch(r"artifact:([1-9][0-9]*)", value)
    if match:
        return None, match[1]
    raise ValueError("Use a run ID from the summary, a run or artifact link, or artifact:ID")


def select_build(source):
    run_id, artifact_id = source_ids(source)
    if artifact_id and not run_id:
        run_id = api(f"artifacts/{artifact_id}")["workflow_run"]["id"]
    if run_id:
        run = api(f"runs/{run_id}")
    else:
        runs = api(f"workflows/{BUILD}/runs?branch=main&status=success&per_page=100")
        run = next((r for r in runs["workflow_runs"]
                    if r["event"] in ("push", "workflow_dispatch")), None)
        if not run:
            raise ValueError("No successful main build found")
    if (run["head_repository"]["full_name"] != SLUG or
            run["path"] != f".github/workflows/{BUILD}" or
            run["workflow_id"] != api(f"workflows/{BUILD}")["id"] or
            run["event"] not in ("push", "workflow_dispatch") or
            run["status"] != "completed" or run["conclusion"] != "success" or
            not re.fullmatch("[0-9a-f]{40}", run["head_sha"])):
        raise ValueError("Choose a successful build from this repository")
    sha = run["head_sha"]
    # Inspect the selected commit as data. Never run its code or a downloaded kext.
    git("merge-base", "--is-ancestor", sha, "HEAD")
    files = api(f"runs/{run['id']}/artifacts")["artifacts"]
    matches = [a for a in files if a["name"] == ARTIFACT and not a["expired"]
               and (not artifact_id or str(a["id"]) == artifact_id)]
    if len(matches) != 1:
        raise ValueError("Expected one unexpired CSRUSBFixup artifact for that build")
    return run, matches[0]


def plan(version, channel, tags, at_commit):
    """Only new versions get an automatic proposal. Manual requests pick one channel."""
    if not re.fullmatch(dist.VERSION, version):
        raise ValueError("Invalid bundle version")
    stable = "v" + version
    auto = channel == "auto"
    if auto:
        finals = [tuple(map(int, t[1:].split("."))) for t in tags
                  if re.fullmatch("v" + dist.VERSION, t)]
        if finals and max(finals) >= tuple(map(int, version.split("."))):
            return {}
        if any(t.startswith(stable + "-") for t in at_commit):
            return {}
        channel = "beta"
    if channel not in CHANNELS:
        raise ValueError("Invalid promotion channel")
    if channel == "final":
        if stable in tags:
            raise ValueError(f"{stable} already exists. Published versions cannot be replaced.")
        return {"final": stable}
    prefix = f"{stable}-{channel}."
    numbers = [int(t[len(prefix):]) for t in tags
               if re.fullmatch(re.escape(prefix) + r"[1-9][0-9]*", t)]
    result = {"pre": prefix + str(max(numbers, default=0) + 1)}
    if auto:
        result["final"] = stable
    return result


def bundle(raw, digest, version, commit):
    if digest != "sha256:" + hashlib.sha256(raw).hexdigest():
        raise ValueError("GitHub artifact digest mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        names = [name for name in outer.namelist() if name.endswith(".zip")]
        if len(names) != 1 or not re.fullmatch(r"CSRUSBFixup-[0-9A-Za-z.-]+\.zip", names[0]):
            raise ValueError("Unexpected build archive name")
        name = names[0]
        data = outer.read(name)
        expected = f"{hashlib.sha256(data).hexdigest()}  {name}\n".encode()
        if outer.read(name + ".sha256") != expected:
            raise ValueError("Build ZIP checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        prefix = name[:-4] + "/"
        if archive.read(prefix + "SOURCE_COMMIT") != (commit + "\n").encode():
            raise ValueError("Build source does not match the workflow run")
        info, binary = [archive.read(prefix + "CSRUSBFixup.kext/" + path) for path in dist.PARTS]
    dist.verify_bundle(version, info, binary)
    return info, binary


def prepare():
    channel = os.environ["CHANNEL"]
    run, artifact = select_build(os.environ["SOURCE"])
    sha = run["head_sha"]
    if channel == "auto" and (run["head_branch"] != "main" or run["event"] != "push" or
                              sha != os.environ["GITHUB_SHA"]):
        return "This build is for testing only."
    version = git("show", f"{sha}:VERSION").decode().strip()
    targets = plan(version, channel, git("tag").decode().splitlines(),
                   git("tag", "--points-at", sha).decode().splitlines())
    if not targets:
        return f"Already tagged or released · {version}. No approval requested."
    raw = api(f"artifacts/{artifact['id']}/zip", binary=True)
    info, binary = bundle(raw, artifact["digest"], version, sha)
    summary = [f"### [Build #{run['run_number']}]({dist.REPO}/actions/runs/{run['id']}) · "
               f"[`{sha[:12]}`]({dist.REPO}/commit/{sha})",
               f"Executable SHA-256 · `{hashlib.sha256(binary).hexdigest()}`", ""]
    outputs = {"sha": sha}
    # Use the licenses, notes and optional hardware pins from the original source.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tracked = set(git("ls-tree", "-r", "--name-only", sha, "docs/releases").decode().splitlines())
        files = list(dist.DOCS)
        for tag in targets.values():
            files.extend(p for ext in ("md", "sha256")
                         if (p := f"docs/releases/{tag[1:]}.{ext}") in tracked)
        for path in files:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(git("show", f"{sha}:{path}"))
        for key, tag in targets.items():
            out = dist.ROOT / "build/review" / key
            dist.assemble(out, tag, version, sha, info, binary, root)
            outputs[key] = tag
            summary.append(f"- **{'Final release' if key == 'final' else 'Pre-release'}** · `{tag}`")
    if os.environ.get("PREVIEW") == "true":
        summary += ["", "Preview only. No approval request, tag or release."]
    else:
        summary += ["", "Review the package below. Only TahsinFaiyaz30 can approve publication."]
        if len(targets) == 2:
            summary.append("The final release needs a second approval after the beta is published.")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in outputs.items():
            print(f"{key}={value}", file=stream)
    return "\n".join(summary)


if __name__ == "__main__":
    result = prepare()
    print(result)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
        print(result, file=output)
