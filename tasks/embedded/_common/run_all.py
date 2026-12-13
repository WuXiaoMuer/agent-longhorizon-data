"""批量执行嵌入式任务集，输出汇总表。

用法：
    python tasks/embedded/_common/run_all.py [--agent fix|noop] [--out <汇总文件>]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from runner.cli import TaskRunner, demo_agent_fix_baud, demo_agent_noop  # noqa: E402

TASKS_DIR = Path(__file__).resolve().parent.parent


def find_tasks() -> list[Path]:
    return sorted(p for p in TASKS_DIR.glob("*/task.yaml"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="fix", choices=["fix", "noop"])
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--only", default=None, help="只跑指定任务 id（逗号分隔）")
    args = ap.parse_args()

    tasks = find_tasks()
    if args.only:
        want = set(args.only.split(","))
        tasks = [t for t in tasks if t.parent.name in want]

    agent_fn = demo_agent_fix_baud if args.agent == "fix" else demo_agent_noop

    rows = []
    for task_file in tasks:
        task_id = task_file.parent.name
        with tempfile.TemporaryDirectory(prefix="alh-suite-") as td:
            try:
                result = TaskRunner(task_file, workdir=Path(td) / "ws").run(agent_fn)
            except Exception as exc:  # noqa: BLE001
                rows.append({
                    "task_id": task_id, "verdict": "ERROR",
                    "detail": f"{type(exc).__name__}: {exc}",
                    "assertions": [],
                })
                print(f"  {task_id:28s} ERROR  {type(exc).__name__}: {exc}")
                continue

        failed = [a["kind"] for a in result["assertions"] if not a["passed"]]
        rows.append({
            "task_id": task_id,
            "verdict": result["verdict"],
            "turns": result["turn_count"],
            "assertions": len(result["assertions"]),
            "failed": failed,
            "reason": result["meta"].get("verdict_reason", ""),
        })
        mark = "PASS" if result["verdict"] == "PASS" else result["verdict"]
        detail = "" if not failed else f"  失败断言: {','.join(failed)}"
        print(f"  {task_id:28s} {mark:5s}  {result['turn_count']:2d} 轮  "
              f"{len(result['assertions'])} 断言{detail}")

    passed = sum(1 for r in rows if r["verdict"] == "PASS")
    print(f"\n{passed}/{len(rows)} 通过")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({"agent": args.agent, "results": rows}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"汇总已保存: {args.out}")

    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
