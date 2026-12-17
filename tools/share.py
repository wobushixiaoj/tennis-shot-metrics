"""Build an inspectable local skill directory from a reviewed commit. No uploads."""

import argparse
from pathlib import Path
import subprocess
import hashlib
import json
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SKILL_ID = "tennis-metrics"
FILES = {
    "SKILL.md",
    "README.md",
    "requirements.txt",
    "agents/openai.yaml",
    "assets/FONT.md",
    "assets/OFL.txt",
    "assets/RallyDisplaySC-Bold.otf",
    "assets/layout.json",
    "assets/layout-reference.png",
    *(
        f"references/{stem}.md"
        for stem in "coaching evidence examples measurement presentation privacy runtime setup".split()
    ),
    *(f"scripts/{stem}.py" for stem in "measure calibrate pose shot setup_env".split()),
    *(
        f"scripts/metrics/{stem}.py"
        for stem in "__init__ coverage editorial evidence_ink face_dial landing_history motion_ribbon plan playback preflight quality render run stroke_evidence_clock torso".split()
    ),
}


OPTIONAL_ASSETS = {
    "agents/openai.yaml",
    "assets/RallyDisplaySC-Bold.otf",
    "assets/layout-reference.png",
}


def payload(name, data, redskill):
    if not redskill or name != "README.md":
        return data
    # Keep the local README useful when the static PNG cannot be uploaded.
    lines = data.decode("utf8").splitlines(keepends=True)
    matches = [
        i
        for i, line in enumerate(lines)
        if line.startswith('<img src="assets/layout-reference.png"')
    ]
    if len(matches) != 1:
        raise ValueError(
            "Check README layout image before building the text-only package"
        )
    lines[matches[0]] = (
        "运行 `python scripts/shot.py doctor`，打开「排版参考」给出的本地示意图。无需下载样图。\n"
    )
    return "".join(lines).encode("utf8")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(output, *, redskill=False):
    commit = git("rev-parse", "HEAD").decode().strip()
    files = {}
    for name in sorted(FILES - OPTIONAL_ASSETS if redskill else FILES):
        meta = git("ls-tree", commit, "--", name)
        if not meta.startswith((b"100644 blob ", b"100755 blob ")):
            raise ValueError(f"Missing regular file in commit: {name}")
        data = git("show", commit + ":" + name)
        if (ROOT / name).read_bytes() != data:
            raise ValueError(f"Uncommitted change to {name}")
        files[name] = payload(name, data, redskill)
    output.mkdir(parents=True, exist_ok=False)
    base = output / SKILL_ID
    digest = lambda d: hashlib.sha256(d).hexdigest()
    archive = base.with_suffix(".zip")
    with ZipFile(archive, "x") as z:
        for name, data in files.items():
            f = base / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, data)
    with ZipFile(archive) as z:
        if (
            z.testzip()
            or sorted(z.namelist()) != sorted(files)
            or any(z.read(k) != v for k, v in files.items())
        ):
            raise ValueError("Archive content mismatch")
    manifest = dict(
        skill_id=SKILL_ID,
        commit=commit,
        profile="redskill" if redskill else "full",
        total_bytes=sum(map(len, files.values())),
        zip_sha256=digest(archive.read_bytes()),
        files={k: digest(v) for k, v in files.items()},
    )
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(base, len(files), manifest["zip_sha256"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--redskill",
        action="store_true",
        help="Omit the binary font, PNG and optional Codex UI metadata",
    )
    args = cli.parse_args()
    build(args.output, redskill=args.redskill)
