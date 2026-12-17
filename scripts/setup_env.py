"""Locate a supported Python and run the same local preflight as shot.py.

No implicit installs. Only this helper's own isolated environment can be repaired.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from metrics.preflight import ROOT, SUPPORTED

DEFAULT = Path.home() / ".venvs" / "tennis-metrics"
OWNER = ".tennis-metrics-env"
HELP = "见 references/setup.md。"


def python_help():
    if sys.platform == "win32":
        hint = "新版 Python 安装管理器可用 py install 3.12，再用 py -3.12 启动。"
    elif sys.platform == "darwin":
        hint = (
            "已有 Homebrew 时可用 brew install python@3.12，或使用 python.org 安装器。"
        )
    else:
        hint = "通过发行版安装 Python 和匹配的 venv 组件，或用已有的 uv python install 3.12。"
    return "需要 Python 3.12 或 3.11。已有时用 --python 指定路径。" + hint + HELP


def locate(explicit=None):
    choices = []
    if explicit:
        choices.append([explicit])
    else:
        choices.append([sys.executable])
        for major, minor in SUPPORTED:
            version = f"{major}.{minor}"
            choices.append([f"python{version}"])
            if os.name == "nt":
                choices.append(["py", "-" + version])
        choices.extend([["python3"], ["python"]])
    for cmd in choices:
        if not shutil.which(cmd[0]):
            continue
        try:
            data = json.loads(
                run(
                    cmd
                    + [
                        "-I",
                        "-S",
                        "-c",
                        "import sys,json; print(json.dumps([sys.executable,*sys.version_info[:2]]))",
                    ],
                    15,
                )
            )
            if tuple(data[1:]) in SUPPORTED:
                return Path(data[0])
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            continue
    raise RuntimeError(python_help())


def run(cmd, timeout=120, *, allow_report=False):
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_INPUT": "1",
        "PYTHON_MANAGER_AUTOMATIC_INSTALL": "false",
    }
    for key in (
        "PYTHONPATH",
        "PYTHONHOME",
        "PIP_TARGET",
        "PIP_PREFIX",
        "PIP_USER",
        "PYLAUNCHER_ALLOW_INSTALL",
    ):
        env.pop(key, None)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf8",
        errors="replace",
        env=env,
        timeout=timeout,
    )
    if (
        allow_report
        and result.returncode == 1
        and result.stdout.lstrip().startswith("{")
    ):
        return result.stdout
    if result.returncode:
        if "-m" in cmd and cmd[cmd.index("-m") + 1] == "pip":
            hint = "安装失败，请检查软件源、网络、平台兼容性和可写空间。"
        else:
            hint = ""
        raise RuntimeError(
            hint + (result.stderr or result.stdout or "命令失败").strip()[-1200:]
        )
    return result.stdout


def diagnose(exe, args):
    cmd = [exe, ROOT / "scripts/shot.py", "doctor", "--json"]
    if args.video:
        cmd.append(args.video.absolute())
    if args.independent:
        cmd.append("--independent")
    if args.work_dir:
        cmd.extend(["--work-dir", args.work_dir.absolute()])
    return json.loads(run(cmd, allow_report=True))


def local_python(folder):
    return folder / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def validate_env(folder):
    exe = local_python(folder)
    cfg = folder / "pyvenv.cfg"
    if folder.is_symlink() or not cfg.is_file() or not exe.is_file():
        raise RuntimeError(
            "目标目录已有其他文件或环境不完整。保留原目录，换一个新的 --env-dir。"
        )
    prefix = json.loads(
        run(
            [
                exe,
                "-I",
                "-c",
                "import json, sys; print(json.dumps(sys.prefix if sys.prefix != sys.base_prefix else None))",
            ]
        )
    )
    if not prefix or Path(prefix).resolve() != folder.resolve():
        raise RuntimeError("目标环境解释器不匹配，请换一个新的 --env-dir。")
    return exe


def prepare(args, actions):
    folder = args.env_dir.expanduser().absolute()
    marker = folder / OWNER
    exists = folder.exists() or folder.is_symlink()
    if exists:
        exe = validate_env(folder)
    else:
        exe = locate(args.python)
    report = diagnose(exe, args)
    if not args.install:
        return report
    if "requirements" in report["repair"]:
        if ROOT in folder.resolve().parents:
            raise RuntimeError("请在技能目录外选择 --env-dir。")
        if not exists:
            folder.mkdir(parents=True, exist_ok=False)
            actions.append("create-venv")
            try:
                run([exe, "-I", "-m", "venv", folder])
            except RuntimeError as exc:
                raise RuntimeError(
                    f"无法创建环境，请检查 venv、ensurepip 及写权限，换新 --env-dir。{exc}"
                ) from exc
            exe = validate_env(folder)
            marker.write_text("tennis-metrics\n", encoding="utf8")
        if (
            not marker.is_file()
            or marker.is_symlink()
            or marker.read_text(encoding="utf8").strip() != "tennis-metrics"
        ):
            raise RuntimeError(
                "只读复用已有环境，未改动依赖。请用 --env-dir 指向新目录后重试。"
            )
        try:
            run([exe, "-I", "-m", "pip", "--version"])
        except RuntimeError:
            actions.append("ensurepip")
            run([exe, "-I", "-m", "ensurepip", "--upgrade"])
        actions.append("install-requirements")
        run(
            [
                exe,
                "-I",
                "-m",
                "pip",
                "install",
                "--no-user",
                "-r",
                ROOT / "requirements.txt",
            ],
            900,
        )
        report = diagnose(exe, args)
    if report["repair"] == ["chromium"] and args.install_browser:
        actions.append("install-chromium")
        run([exe, "-m", "playwright", "install", "chromium"], 900)
        report = diagnose(exe, args)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", nargs="?", type=Path)
    parser.add_argument("--python", help="首次定位时指定 Python 可执行文件")
    parser.add_argument(
        "--env-dir",
        type=Path,
        default=DEFAULT,
        help="专用环境路径，默认 ~/.venvs/tennis-metrics",
    )
    parser.add_argument("--work-dir", type=Path, help="已存在的任务父目录")
    parser.add_argument("--independent", action="store_true")
    parser.add_argument(
        "--install", action="store_true", help="允许在专用环境安装缺失的运行库"
    )
    parser.add_argument(
        "--install-browser",
        action="store_true",
        help="额外允许在缺少浏览器时安装 Chromium",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.install_browser and not args.install:
        parser.error("--install-browser 需与 --install 一起使用")
    actions = []
    try:
        result = prepare(args, actions)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        result = dict(runtime_ready=False, error=str(exc) + " " + HELP)
    result["actions"] = actions
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for action in actions:
            print("[执行]", action)
        for check in result.get("checks", []):
            print(check["status"], check["name"], check["detail"])
        if result["runtime_ready"]:
            print("后续命令使用", result["python"])
        else:
            tip = {
                "requirements": "缺少可用依赖，已授权时用 --install。",
                "chromium": "缺可启动的浏览器，已授权时用 --install --install-browser。",
            }
            print(
                result.get("error")
                or "".join(tip[x] for x in result.get("repair", [])) + HELP
            )
    return 0 if result["runtime_ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
