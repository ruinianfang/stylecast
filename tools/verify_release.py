"""Test a built sdist, wheel and exported Skill outside the source tree, offline."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(cwd, *args):
    result = subprocess.run(
        [str(s) for s in args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={
            **os.environ,
            "PYTHONUTF8": "1",
            "PIP_NO_INDEX": "1",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        },
        check=False,
        timeout=120,
    )
    require(result.returncode == 0, f"Command failed {args[0]}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def one(directory, suffix):
    matches = list(directory.glob("stylecast-*" + suffix))
    require(len(matches) == 1, f"Expected exactly one {suffix} release in {directory}")
    return matches[0]


def unpack(sdist, destination):
    # The source archive is produced by this checkout. Reject non-regular files
    # and traversal anyway, so the check never unpacks outside its workspace.
    roots = set()
    with tarfile.open(sdist, "r:gz") as tar:
        for info in tar:
            name = PurePosixPath(info.name)
            require(
                name.parts
                and not name.is_absolute()
                and ".." not in name.parts
                and "\\" not in info.name
                and ":" not in info.name,
                "Invalid source path",
            )
            roots.add(name.parts[0])
            path = destination / Path(*name.parts)
            if info.isdir():
                continue
            require(info.isfile(), "Only regular source files may be included")
            path.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(info) as stream, path.open("xb") as target:
                target.write(stream.read())
    require(len(roots) == 1, "Source release needs one top-level directory")
    return destination / roots.pop()


def verify(directory: Path, work: Path):
    wheel = one(directory, ".whl")
    sdist = one(directory, ".tar.gz")
    with zipfile.ZipFile(wheel) as z:
        require(z.testzip() is None, "Wheel failed its CRC check")
        require(
            not any("__pycache__" in x or x.endswith(".pyc") for x in z.namelist()),
            "Bytecode in wheel",
        )
        for path in (
            "stylecast/SKILL.md",
            "stylecast/references/playbook.md",
            "stylecast/agents/openai.yaml",
            "stylecast/scripts/run.py",
        ):
            require(
                z.read(path) == (ROOT / path).read_bytes(), f"Wheel differs from source: {path}"
            )
    source = unpack(sdist, work / "unpacked")
    for name in (
        "README.md",
        "README.en.md",
        "LICENSE",
        "demo/index.html",
        "docs/design.md",
        "docs/evaluation.json",
        "docs/assets/playground.png",
        "examples/office/draft.pptx",
        "evals/run.py",
        "evals/tasks.json",
        "examples/run.py",
        "examples/writing/agent-100.txt",
        "examples/frontend/draft.ts",
        "examples/chart/reference.svg",
        "tests/test_engine.py",
        "schemas/profile.schema.json",
    ):
        require(
            (source / name).read_bytes() == (ROOT / name).read_bytes(),
            f"Missing or stale sdist content: {name}",
        )
    command(source, sys.executable, "-S", "examples/run.py", "--out", work / "examples")
    command(source, sys.executable, "-S", "evals/run.py", "selftest")
    env = work / "clean"
    # Some distribution builds provide pip separately and omit ensurepip.
    # Target a new environment explicitly, never the host interpreter.
    bundled_pip = importlib.util.find_spec("ensurepip") is not None
    venv.EnvBuilder(with_pip=bundled_pip).create(env)
    tool = env / ("Scripts" if os.name == "nt" else "bin")
    py = tool / ("python.exe" if os.name == "nt" else "python")
    cli = tool / ("stylecast.exe" if os.name == "nt" else "stylecast")
    if bundled_pip:
        pip = [py, "-I", "-m", "pip"]
    else:
        pip = [sys.executable, "-I", "-m", "pip", "--python", py]
    command(work, *pip, "install", "--no-index", "--no-deps", wheel)
    command(work, *pip, "check")
    command(work, cli, "export-skill", work / "mount")
    skill = work / "mount/stylecast"
    require(
        (skill / "references/LICENSE.txt").read_bytes() == (ROOT / "LICENSE").read_bytes(),
        "Wrong license",
    )
    for path in (ROOT / "stylecast").rglob("*"):
        if (
            path.is_file()
            and path.suffix in (".py", ".md", ".yaml", ".txt")
            and "__pycache__" not in path.parts
        ):
            relative = path.relative_to(ROOT / "stylecast")
            require(
                (skill / relative).read_bytes() == path.read_bytes(),
                f"Portable skill missing {relative}",
            )
    outputs = []
    for name, prefix in (
        ("wheel", [cli]),
        ("module", [py, "-I", "-m", "stylecast"]),
        ("skill", [sys.executable, "-I", "-S", skill / "scripts/run.py"]),
    ):
        out = work / (name + ".html")
        report = json.loads(
            command(
                work,
                *prefix,
                "transfer",
                source / "examples/ui/draft.html",
                "-r",
                source / "examples/ui/reference.html",
                "-s",
                "strict",
                "-o",
                out,
                "--require-references",
            )
        )
        require(
            report["passed"]
            and report["written"]
            and report["invariant_equal"]
            and report["style"]["by_axis"]["typography"] == 100
            and report["style"]["by_axis"]["palette"] == 100
            and report["agent_review"] == ["region_order"],
            "UI smoke failed",
        )
        outputs.append(out.read_bytes())
    require(len(set(outputs)) == 1, "CLI, module and portable Skill must produce identical bytes")
    print(
        f"Verified {wheel.name}, {sdist.name}, and isolated Skill. Core installation used no index."
    )


def bundle(directory: Path, work: Path):
    """Create Git-based release archives only after the wheel and sdist passed."""
    wheel, source = one(directory, ".whl"), one(directory, ".tar.gz")
    name = source.name.removesuffix(".tar.gz")
    require(wheel.name.startswith(name + "-"), "Wheel and source versions differ")
    require(
        not command(ROOT, "git", "status", "--porcelain", "--untracked-files=no").strip(),
        "Bundle from a clean Git commit so the archives match the checks",
    )
    commit = command(ROOT, "git", "rev-parse", "HEAD").strip()
    files = {wheel.name: wheel.read_bytes(), source.name: source.read_bytes()}
    for suffix, prefix, paths in (("source", name + "/", []), ("skill", "", ["stylecast"])):
        data = subprocess.check_output(
            ["git", "archive", "--format=zip", "--prefix=" + prefix, commit, *paths],
            cwd=ROOT,
        )
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            require(archive.testzip() is None, "Corrupt Git archive")
            members = {p[len(prefix) :] for p in archive.namelist() if not p.endswith("/")}
            if suffix == "skill":
                skill = work / "mount" / "stylecast"
                expected = {
                    p.relative_to(skill.parent).as_posix()
                    for p in skill.rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts
                }
                require(members == expected, "Git Skill differs from portable export")
            else:
                require(
                    {"README.md", "demo/index.html", ".github/workflows/ci.yml"} <= members,
                    "Incomplete source archive",
                )
            for relative in members:
                require(
                    archive.read(prefix + relative) == (ROOT / relative).read_bytes(),
                    f"Archive differs from tested file: {relative}",
                )
        files[f"{name}-{suffix}.zip"] = data
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {file}\n" for file, data in sorted(files.items())
    ).encode("utf-8")
    new = {
        directory / file: data
        for file, data in files.items()
        if file.endswith(".zip") or file == "SHA256SUMS"
    }
    require(
        not any(p.exists() or p.is_symlink() for p in new), "Use a fresh directory for release ZIPs"
    )
    for path, data in new.items():
        with path.open("xb") as stream:
            stream.write(data)
    print(f"Bundled Git commit {commit[:12]} into {directory}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, nargs="?", default=Path("dist"))
    cli.add_argument("--bundle", action="store_true", help="Also write Git ZIPs and SHA256SUMS")
    args = cli.parse_args()
    directory = args.directory.resolve()
    (ROOT / "out").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "out") as workspace:
        verify(directory, Path(workspace))
        if args.bundle:
            bundle(directory, Path(workspace))
