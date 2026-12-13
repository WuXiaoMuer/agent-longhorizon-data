"""M2 端到端自测：任务集级别的验证。

覆盖：
- 全部任务可解（参考解法必须 PASS）
- 全部任务不可蒙混（noop agent 必须 FAIL）
- 每个任务的断言集合非空
- 任务模板不含构建产物
- reset 契约在任务集上成立

运行：python tests/test_m2_suite.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tasks" / "embedded" / "_common"))

from runner.cli import TaskRunner, demo_agent_noop  # noqa: E402
from solvers import SOLVERS  # noqa: E402

TASKS_DIR = REPO_ROOT / "tasks" / "embedded"
MIN_TASKS = 10


def find_tasks() -> list[Path]:
    return sorted(p for p in TASKS_DIR.glob("*/task.yaml"))


def test_task_count():
    """任务集规模达标"""
    tasks = find_tasks()
    assert len(tasks) >= MIN_TASKS, f"任务数 {len(tasks)} < {MIN_TASKS}"


def test_all_tasks_solvable():
    """每个任务的参考解法都必须 PASS —— 否则任务定义有问题"""
    tasks = find_tasks()
    failures = []
    for t in tasks:
        tid = t.parent.name
        solver = SOLVERS.get(tid)
        assert solver is not None, f"{tid} 缺少参考解法"
        with tempfile.TemporaryDirectory(prefix="alh-m2-") as td:
            r = TaskRunner(t, workdir=Path(td) / "ws").run(solver)
        if r["verdict"] != "PASS":
            failed = [a["kind"] for a in r["assertions"] if not a["passed"]]
            failures.append(f"{tid}: {r['verdict']} 失败断言={failed}")
    assert not failures, "\n".join(failures)


def test_all_tasks_reject_noop():
    """noop agent 必须全部 FAIL —— 证明断言有区分力，不是摆设"""
    tasks = find_tasks()
    leaked = []
    for t in tasks:
        with tempfile.TemporaryDirectory(prefix="alh-m2-") as td:
            r = TaskRunner(t, workdir=Path(td) / "ws").run(demo_agent_noop)
        if r["verdict"] == "PASS":
            leaked.append(t.parent.name)
    assert not leaked, f"以下任务被 noop agent 蒙混通过: {leaked}"


def test_every_task_has_assertions():
    """每个任务都必须有非空断言集，否则等于没有验证"""
    from runner.environment import load_task

    for t in find_tasks():
        task = load_task(t)
        asserts = task.get("assert") or []
        assert asserts, f"{t.parent.name} 断言集为空"
        for a in asserts:
            assert len(a) >= 1, f"{t.parent.name} 断言项格式错误: {a}"


def test_templates_have_no_build_artifacts():
    """模板目录不能带构建产物，否则初始状态哈希不稳定"""
    for t in find_tasks():
        tpl = t.parent / "template"
        assert tpl.is_dir(), f"{t.parent.name} 缺 template 目录"
        for junk in tpl.rglob("build"):
            assert not junk.exists(), f"{t.parent.name} 模板含构建产物: {junk}"


def test_reset_deterministic_across_tasks():
    """不同任务之间互不干扰，且各自 reset 稳定"""
    tasks = find_tasks()[:3]
    for t in tasks:
        solver = SOLVERS[t.parent.name]
        hashes = []
        for _ in range(2):
            with tempfile.TemporaryDirectory(prefix="alh-m2-") as td:
                r = TaskRunner(t, workdir=Path(td) / "ws").run(solver)
            hashes.append(r["meta"]["initial_state_hash"])
        assert hashes[0] == hashes[1], f"{t.parent.name} reset 不稳定"


def test_task_ids_unique():
    ids = [t.parent.name for t in find_tasks()]
    assert len(ids) == len(set(ids)), "任务 id 重复"


def _main() -> int:
    tests = [
        test_task_count,
        test_all_tasks_solvable,
        test_all_tasks_reject_noop,
        test_every_task_has_assertions,
        test_templates_have_no_build_artifacts,
        test_reset_deterministic_across_tasks,
        test_task_ids_unique,
    ]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"[PASS] {fn.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"[FAIL] {fn.__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"[ERROR] {fn.__name__}: {type(exc).__name__}: {exc}")
    print(f"\n{len(tests) - failed}/{len(tests)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(_main())
