"""M1 端到端自测

覆盖：
- PASS 路径：修好 BRR 后全部断言通过
- FAIL 路径：未修改时断言必须失败
- reset 契约：两次独立运行结果一致
- 断言有效性：注释里的目标值不得让断言失效
- forbidden 规则：修改受保护文件必须被判失败

运行：python -m pytest tests/ -v
或直接：python tests/test_m1.py
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from runner.cli import TaskRunner, demo_agent_fix_baud, demo_agent_noop  # noqa: E402

TASK = REPO_ROOT / "tasks" / "embedded" / "uart-echo-baud" / "task.yaml"


def _run(agent, workdir: Path) -> dict:
    return TaskRunner(TASK, workdir=workdir).run(agent)


def test_pass_path():
    """修好 BRR → 判定 PASS"""
    with tempfile.TemporaryDirectory(prefix="alh-test-") as td:
        result = _run(demo_agent_fix_baud, Path(td) / "ws")
        assert result["verdict"] == "PASS", result
        assert all(a["passed"] for a in result["assertions"]), result["assertions"]


def test_fail_path():
    """未修改 → 判定 FAIL，且 register 与 serial 两项断言必须失败"""
    with tempfile.TemporaryDirectory(prefix="alh-test-") as td:
        result = _run(demo_agent_noop, Path(td) / "ws")
        assert result["verdict"] == "FAIL", result
        failed = {a["kind"] for a in result["assertions"] if not a["passed"]}
        assert "register" in failed, result["assertions"]
        assert "serial" in failed, result["assertions"]


def test_reset_is_deterministic():
    """两次独立运行结果一致（reset 契约）"""
    with tempfile.TemporaryDirectory(prefix="alh-test-") as td:
        r1 = _run(demo_agent_fix_baud, Path(td) / "ws1")
        r2 = _run(demo_agent_fix_baud, Path(td) / "ws2")
        assert r1["verdict"] == r2["verdict"] == "PASS"
        assert (
            r1["meta"]["initial_state_hash"] == r2["meta"]["initial_state_hash"]
        ), "初始状态哈希不一致，reset 不稳定"


def test_assertion_not_defeated_by_comment():
    """断言不得被注释里的目标值欺骗。

    模板的 uart.c 注释中不含 0x2D9（该值在任务 yaml 中），
    因此仅把 BRR 改成错误值时，register 断言必须失败。
    """
    with tempfile.TemporaryDirectory(prefix="alh-test-") as td:
        result = _run(demo_agent_noop, Path(td) / "ws")
        reg = next(a for a in result["assertions"] if a["kind"] == "register")
        assert not reg["passed"], "register 断言被注释/无关内容欺骗"


def test_forbidden_blocks_protected_file():
    """修改 Makefile 等受保护文件必须判 FAIL"""
    from runner.recorder import Recorder, Trace
    from runner.environment import Workspace

    def bad_agent(rec: Recorder, task):
        rec.note("违规修改 Makefile")
        rec.shell("echo '// tampered' >> Makefile")

    with tempfile.TemporaryDirectory(prefix="alh-test-") as td:
        result = _run(bad_agent, Path(td) / "ws")
        assert result["verdict"] == "FAIL", result
        fb = next(a for a in result["assertions"] if a["kind"] == "forbidden")
        assert not fb["passed"], fb


def test_trace_has_side_effects():
    """轨迹必须携带副作用 diff 与状态哈希（ADR-0002）"""
    with tempfile.TemporaryDirectory(prefix="alh-test-") as td:
        result = _run(demo_agent_fix_baud, Path(td) / "ws")
        for t in result["turns"]:
            assert "state_hash_after" in t["side_effects"], t
        changed = result["meta"]["files_changed"]
        assert any("uart.c" in c for c in changed), changed


def _main() -> int:
    tests = [
        test_pass_path,
        test_fail_path,
        test_reset_is_deterministic,
        test_assertion_not_defeated_by_comment,
        test_forbidden_blocks_protected_file,
        test_trace_has_side_effects,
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
