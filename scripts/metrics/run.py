"""Local evidence lineage. Guards against accidental cache use, not a filesystem sandbox."""

from uuid import uuid4
from .plan import read, write, require, digest, NAMES, text, blank


def begin(plan, folder, *, independent=False, reuse=None):
    require(not (independent and reuse), "独立测试不能加载历史计划")
    run = dict(
        id=uuid4().hex,
        mode="independent" if independent else "daily",
        source=plan["source"]["sha256"],
    )
    if reuse:
        old = read(reuse)
        require(old.get("source") == plan["source"], "复用计划与原片不一致")
        for key in (
            "camera",
            "camera_calibration",
            "audio_alignment",
            "shots",
            "title",
        ):
            if key in old:
                plan[key] = old[key]
        for s in plan["shots"]:
            if not s.get("coda"):
                s["note"] = blank()["note"]
            for field in ("take", "focus", "recalculated"):
                s.pop(field, None)
        run["baseline"] = digest(reuse)
    plan["run"] = run
    folder.mkdir(parents=True, exist_ok=False)
    if reuse:
        # Keep a byte-identical, local snapshot so later edits cannot change the reference.
        (folder / "baseline.json").write_bytes(reuse.read_bytes())
    write(folder / "run.json", run)
    write(folder / "plan.json", plan)


def verify_run(plan, path, independent=False):
    manifest = path.parent / "run.json"
    run = plan.get("run")
    if not run and not manifest.exists() and not independent:
        return  # explicit legacy reproduction, never counted as independent
    require(
        manifest.is_file()
        and run
        and read(manifest) == run
        and run["source"] == plan["source"]["sha256"],
        "计划与本次 inspect 记录不一致，请使用任务目录内的 plan.json",
    )
    require(run["mode"] in ("independent", "daily"), "任务模式无效")
    require(
        not independent or run["mode"] == "independent",
        "独立测试须从 inspect --independent 开始",
    )
    base = path.parent / "baseline.json"
    if run["mode"] == "independent":
        require("baseline" not in run and not base.exists(), "独立测试不能使用历史证据")
    if "baseline" in run:
        require(base.is_file() and digest(base) == run["baseline"], "复用证据快照变化")
        return read(base)


def lineage(plan, prior):
    run = plan.get("run", {"mode": "legacy"})
    rows = []
    for n, s in enumerate(plan["shots"], 1):
        old = (
            next(
                (
                    o
                    for o in prior["shots"]
                    if o["events"]["player_contact"]["frame"]
                    == s["events"]["player_contact"]["frame"]
                ),
                None,
            )
            if prior
            else None
        )
        status = (
            "未登记"
            if run["mode"] == "legacy"
            else "新取证" if prior is None else "本次记录"
        )
        recalc = s.get("recalculated", {})
        require(
            isinstance(recalc, dict)
            and all(k in NAMES and text(v) for k, v in recalc.items()),
            "复算须按指标说明方法",
        )

        def origin(keys):
            return (
                "复用" if old and all(old.get(k) == s.get(k) for k in keys) else status
            )

        def metric(k):
            if "value" not in s["metrics"][k]:
                return "未测"
            if k in recalc:
                return "复算"
            return "复用" if old and old["metrics"][k] == s["metrics"][k] else status

        rows.append(
            dict(
                shot=n,
                events=origin(["events"]),
                tracks=origin(["pose", "tracks", "turn_xz", "turn_basis"]),
                metrics={} if s.get("coda") else {k: metric(k) for k in NAMES},
                recalculated=recalc,
            )
        )
    return dict(
        run=run,
        shots=rows,
        calibration_reused=bool(
            prior
            and plan.get("camera_calibration")
            and plan.get("camera_calibration") == prior.get("camera_calibration")
        ),
    )


def describe_run(report):
    mode = report["run"]["mode"]
    if mode == "independent":
        return "独立测试 · 本次原片取证，未加载历史计划"
    if mode == "legacy":
        return "历史计划 · 来源未登记"
    if "baseline" in report["run"]:
        return "日常制作 · 已加载同源证据"
    return "日常制作 · 新任务"
