"""用参考解法验证每个任务的可解性。

如果参考解法跑不出 PASS，说明任务定义有问题（断言过严 / 缺陷不可达），
必须修任务而不是改解法。

用法：python tasks/embedded/_common/verify_solvable.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from runner.cli import TaskRunner  # noqa: E402
from solvers import SOLVERS  # noqa: E402

TASKS_DIR = Path(__file__).resolve().parent.parent


def main() -> int:
    tasks = sorted(p for p in TASKS_DIR.glob("*/task.yaml"))
    print(f"验证 {len(tasks)} 个任务的可解性\n")

    ok = 0
    for task_file in tasks:
        task_id = task_file.parent.name
        solver = SOLVERS.get(task_id)
        if solver is None:
            print(f"  {task_id:28s} ⚠ 无参考解法")
            continue

        with tempfile.TemporaryDirectory(prefix="alh-verify-") as td:
            result = TaskRunner(task_file, workdir=Path(td) / "ws").run(solver)

        failed = [a["kind"] for a in result["assertions"] if not a["passed"]]
        if result["verdict"] == "PASS":
            ok += 1
            print(f"  {task_id:28s} ✅ PASS  {result['turn_count']} 轮")
        else:
            print(f"  {task_id:28s} ❌ {result['verdict']}  失败断言: {','.join(failed)}")
            for a in result["assertions"]:
                if not a["passed"]:
                    print(f"      {a['kind']}: {a['detail']}")
                    print(f"        spec={a['spec']}")

    print(f"\n{ok}/{len(tasks)} 个任务可解")
    return 0 if ok == len(tasks) else 1


if __name__ == "__main__":
    sys.exit(main())
