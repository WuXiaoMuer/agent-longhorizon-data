"""导出器 CLI：把任务集跑一遍，导出 SFT / RL / benchmark 三种格式。

用法：
    python -m runner.exporter --agent fix --out exports/
    python -m runner.exporter --agent noop --out exports/noop/   # 制造失败样本
    python -m runner.exporter --traces traces/ --out exports/    # 从已有轨迹导出
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .environment import load_task
from .exporter import Exporter
from .recorder import Recorder, Trace

REPO_ROOT = Path(__file__).resolve().parent.parent
TASKS_DIR = REPO_ROOT / "tasks" / "embedded"


def _run_tasks(tasks_dir: Path, agent_name: str, exporter: Exporter) -> None:
    """执行任务集并导出。"""
    if agent_name == "fix":
        from tasks.embedded._common.solvers import SOLVERS  # type: ignore

        def make_agent(task_id: str):
            solver = SOLVERS[task_id]

            def agent(rec: Recorder, task: dict) -> None:
                solver(rec, task)

            return agent
    else:
        def make_agent(task_id: str):
            def agent(rec: Recorder, task: dict) -> None:
                rec.note("不做任何修改，直接提交")
                rec.shell("ls")

            return agent

    for task_file in sorted(tasks_dir.glob("*/task.yaml")):
        task_id = task_file.parent.name
        task_def = load_task(task_file)

        with tempfile.TemporaryDirectory(prefix="alh-export-") as td:
            ws, trace = _execute(task_file, task_def, make_agent(task_id), Path(td))
            result = trace.to_dict()
            result["meta"]["difficulty"] = task_def.get("difficulty")
            result["meta"]["final_state_hash"] = ws.state_hash()
            result["meta"]["files_changed"] = ws.changed_files()

        exporter.add(result, task_def)
        print(f"  {task_id:28s} {result['verdict']:5s} 已导出")


def _execute(task_file: Path, task_def: dict, agent, workdir: Path):
    """跑一个任务，返回 (workspace, trace)。"""
    from .environment import EnvFault, Workspace

    template = task_file.parent / "template"
    ws = Workspace.from_template(template, workdir=workdir)
    trace = Trace(
        task_id=task_def.get("id", task_file.parent.name),
        scenario=task_def.get("scenario", "unknown"),
        meta={"difficulty": task_def.get("difficulty")},
    )
    try:
        ws.reset()
        rec = Recorder(ws, trace)
        agent(rec, task_def)
        from .verifier import Verifier

        verdict = Verifier(ws, task_def).run()
        trace.assertions = [a.to_dict() for a in verdict.assertions]
        trace.meta["verdict_reason"] = verdict.reason
        trace.finish(verdict.verdict)
    except EnvFault as exc:
        trace.meta["env_fault"] = str(exc)
        trace.finish("ENV_FAULT")
    return ws, trace


def _from_traces(traces_dir: Path, exporter: Exporter) -> None:
    """从已有轨迹文件导出。"""
    for p in sorted(traces_dir.glob("*.json")):
        data = json.loads(p.read_text(encoding="utf-8"))
        task_id = data.get("task_id", p.stem)
        task_file = TASKS_DIR / task_id / "task.yaml"
        task_def = load_task(task_file) if task_file.exists() else None
        exporter.add(data, task_def)
        print(f"  {task_id:28s} {data.get('verdict', '?'):5s} 已导出")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="runner.exporter")
    ap.add_argument("--agent", default="fix", choices=["fix", "noop"])
    ap.add_argument("--traces", type=Path, default=None, help="从已有轨迹目录导出")
    ap.add_argument("--tasks", type=Path, default=TASKS_DIR)
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "exports")
    args = ap.parse_args(argv)

    exporter = Exporter(args.out)
    print(f"导出到 {args.out}\n")

    if args.traces:
        _from_traces(args.traces, exporter)
    else:
        _run_tasks(args.tasks, args.agent, exporter)

    summary = exporter.write_summary()
    manifest = exporter.write_manifest()

    print(f"\n统计: {json.dumps(exporter.stats.to_dict(), ensure_ascii=False)}")
    print(f"汇总: {summary}")
    print(f"清单: {manifest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
