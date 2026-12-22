"""Prepare release candidates from a successful Actions build. Read access only."""
import base64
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
LEGACY = "CSRUSBFixup-x86_64"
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
    version = git("show", f"{sha}:VERSION").decode().strip()
    names = dist.filenames(f"{version}-dev.{sha[:12]}")
    available = [a for a in files if not a["expired"]]
    by_name = {a["name"]: a for a in available}
    if len(by_name) != len(available):
        raise ValueError("Ambiguous artifacts")
    if set(by_name) == {LEGACY}:
        selected = {LEGACY: by_name[LEGACY]}
    elif set(by_name) == set(names.values()):
        selected = {config: by_name[name] for config, name in names.items()}
    else:
        raise ValueError("Expected both Release and Debug from the same successful build")
    if artifact_id and not any(str(a["id"]) == artifact_id for a in selected.values()):
        raise ValueError("That artifact does not belong to the selected build")
    return run, selected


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


def fetch(artifact):
    raw = api(f"artifacts/{artifact['id']}/zip", binary=True)
    if artifact["digest"] != "sha256:" + dist.sha256(raw):
        raise ValueError("GitHub artifact digest mismatch")
    return raw


def legacy_pair(raw, version, commit, root):
    # Older CI uploads contained only Release. Accept a Debug counterpart
    # only when the tagged sources AND original Release files match exactly.
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        names = [name for name in outer.namelist() if name.endswith(".zip")]
        if len(names) != 1 or not re.fullmatch(r"CSRUSBFixup-[0-9A-Za-z.-]+\.zip", names[0]):
            raise ValueError("Unexpected build archive name")
        name = names[0]
        data = outer.read(name)
        expected = f"{dist.sha256(data)}  {name}\n".encode()
        if outer.read(name + ".sha256") != expected:
            raise ValueError("Build ZIP checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        prefix = name[:-4] + "/"
        if archive.read(prefix + "SOURCE_COMMIT") != (commit + "\n").encode():
            raise ValueError("Build source does not match the workflow run")
        info, binary = [archive.read(prefix + "CSRUSBFixup.kext/" + path) for path in dist.PARTS]
    tag = "v" + version
    tagged = git("rev-parse", f"refs/tags/{tag}^{{commit}}").decode().strip()
    if git("rev-parse", f"{tagged}:src/CSRUSBFixup") != git("rev-parse", f"{commit}:src/CSRUSBFixup"):
        raise ValueError("No matching tagged source for this older artifact")
    path = f"repos/{SLUG}/releases"
    assets = json.loads(subprocess.check_output(["gh", "api", f"{path}/tags/{tag}"]))["assets"]
    result = {}
    for config, filename in dist.filenames(version).items():
        asset, = [a for a in assets if a["name"] == filename]
        payload = subprocess.check_output(["gh", "api", f"{path}/assets/{asset['id']}",
                                          "-H", "Accept: application/octet-stream"])
        if asset["digest"] != "sha256:" + dist.sha256(payload):
            raise ValueError("Tagged package checksum mismatch")
        result[config] = dist.read_package(payload, tagged, root)
    if result["Release"] != (info, binary):
        raise ValueError("Tagged Release differs from the selected build")
    return result


def prepare():
    channel = os.environ["CHANNEL"]
    run, artifacts = select_build(os.environ["SOURCE"])
    sha = run["head_sha"]
    if channel == "auto" and (run["head_branch"] != "main" or run["event"] != "push" or
                              sha != os.environ["GITHUB_SHA"]):
        return "This build is for testing only."
    version = git("show", f"{sha}:VERSION").decode().strip()
    targets = plan(version, channel, git("tag").decode().splitlines(),
                   git("tag", "--points-at", sha).decode().splitlines())
    if not targets:
        return f"Already tagged or released · {version}. No approval requested."
    summary = [f"### [Build #{run['run_number']}]({dist.REPO}/actions/runs/{run['id']}) · "
               f"[`{sha[:12]}`]({dist.REPO}/commit/{sha})",
               "Choose **RELEASE** for normal use or **DEBUG** for diagnostics.", ""]
    outputs = {"sha": sha}
    # Use the licenses, notes and optional hardware pins from the original source.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tracked = set(git("ls-tree", "-r", "--name-only", sha, "docs/releases").decode().splitlines())
        files = list(dist.NOTICES)
        for tag in targets.values():
            files.extend(p for ext in ("md", "sha256")
                         if (p := f"docs/releases/{tag[1:]}.{ext}") in tracked)
        for path in files:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(git("show", f"{sha}:{path}"))
        if LEGACY in artifacts:
            bundles = legacy_pair(fetch(artifacts[LEGACY]), version, sha, root)
        else:
            bundles = {c: dist.read_package(fetch(a), sha, root) for c, a in artifacts.items()}
        # Review just one pair. A beta and its final promotion share the exact bytes.
        for tag in targets.values():
            dist.check_pin(root, tag, bundles)
        review_tag = targets.get("final") or targets["pre"]
        packages = dist.package(dist.ROOT / "build/review", review_tag, version, sha, bundles, root)
        digests = {c: dist.sha256(p.read_bytes()) for c, p in packages.items()}
        for config, digest in digests.items():
            outputs[config.lower() + "_sha"] = digest
        for key, tag in targets.items():
            notes = dist.release_notes(tag, sha, digests, root)
            outputs[key] = tag
            outputs[key + "_notes"] = base64.b64encode(notes.encode()).decode()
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
