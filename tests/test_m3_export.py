"""M3 导出层自测。

覆盖：
- SFT 只收 PASS 轨迹
- RL 接受 PASS/FAIL，丢弃 ENV_FAULT
- 任务 prompt 来自任务定义，不是从轨迹猜
- 归因标签能区分不同失败类型
- benchmark 条目包含完整断言集与环境引用
- manifest 与 summary 可解析且自洽

运行：python tests/test_m3_export.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from runner.environment import load_task  # noqa: E402
from runner.exporter import (  # noqa: E402
    Exporter,
    _attr_of_failed_assertion,
    export_benchmark,
    export_rl,
    export_sft,
)

TASKS_DIR = REPO_ROOT / "tasks" / "embedded"


def _fake_trace(verdict: str, task_id: str = "demo") -> dict:
    base = {
        "task_id": task_id,
        "scenario": "embedded",
        "verdict": verdict,
        "turn_count": 2,
        "turns": [
            {
                "turn": 1,
                "action": "note",
                "args": {"text": "思考中"},
                "result": {"ok": True},
                "side_effects": {},
            },
            {
                "turn": 2,
                "action": "shell",
                "args": {"cmd": "make"},
                "result": {"exit_code": 0, "stdout": "ok", "stderr": "", "duration_ms": 10},
                "side_effects": {"files_changed": [], "state_hash_after": "sha256:x"},
            },
        ],
        "assertions": [],
        "meta": {"difficulty": 2, "files_changed": [], "final_state_hash": "sha256:y"},
    }
    if verdict == "FAIL":
        base["assertions"] = [{
            "kind": "register", "spec": {"cmd": "make check-brr", "equals": "0x2d9"},
            "passed": False, "detail": "读到 '0x8b' 期望含 '0x2d9'",
        }]
    return base


def test_sft_only_accepts_pass():
    assert export_sft(_fake_trace("PASS")) is not None
    assert export_sft(_fake_trace("FAIL")) is None
    assert export_sft(_fake_trace("ENV_FAULT")) is None


def test_rl_rejects_env_fault():
    assert export_rl(_fake_trace("PASS")) is not None
    assert export_rl(_fake_trace("FAIL")) is not None
    assert export_rl(_fake_trace("ENV_FAULT")) is None


def test_rl_reward_matches_verdict():
    assert export_rl(_fake_trace("PASS"))["reward"] == 1.0
    assert export_rl(_fake_trace("FAIL"))["reward"] == 0.0


def test_prompt_comes_from_task_def():
    """首个 user 消息必须是任务定义里的 prompt，不能是轨迹里的 note。"""
    task = load_task(TASKS_DIR / "uart-baud-fix" / "task.yaml")
    sample = export_sft(_fake_trace("PASS"), task)
    first_user = next(m for m in sample["messages"] if m["role"] == "user")
    assert first_user["content"].strip() == task["prompt"].strip()
    assert "不做任何修改" not in first_user["content"]


def test_attribution_distinguishes_failures():
    cases = [
        ("register", {"cmd": "x"}, False, "读到 '0x8b'", "register_mismatch"),
        ("serial", {"cmd": "x", "expect": "OK"}, False, "输出不匹配", "output_mismatch"),
        ("timing", {"cmd": "x", "max_ms": 5000}, False, "6000ms", "timeout"),
        ("build", {"cmd": "make"}, False, "exit=1", "build_failed"),
    ]
    for kind, spec, passed, detail, expect in cases:
        trace = _fake_trace("FAIL")
        trace["assertions"] = [{
            "kind": kind, "spec": spec, "passed": passed, "detail": detail
        }]
        got = _attr_of_failed_assertion(trace)
        assert got == expect, f"{kind}: 期望 {expect}，实际 {got}"


def test_attribution_detects_link_error():
    """链接错误要与普通编译错误区分开"""
    # 普通编译错误
    plain = _fake_trace("FAIL")
    plain["assertions"] = [{
        "kind": "build", "spec": {"cmd": "make"}, "passed": False,
        "detail": "exit=1",
    }]
    assert _attr_of_failed_assertion(plain) == "build_failed"

    # 链接错误：detail 里含 undefined reference
    link = _fake_trace("FAIL")
    link["assertions"] = [{
        "kind": "build", "spec": {"cmd": "make"}, "passed": False,
        "detail": "undefined reference to `sensor_init'",
    }]
    assert _attr_of_failed_assertion(link) == "link_failed"


def test_benchmark_has_full_spec():
    task = load_task(TASKS_DIR / "uart-baud-fix" / "task.yaml")
    bench = export_benchmark(_fake_trace("PASS"), task)
    assert bench["assert"] == task["assert"], "benchmark 断言集必须与任务定义一致"
    assert bench["prompt"].strip() == task["prompt"].strip()
    assert bench["env"]["template"] == "template"
    assert bench["difficulty"] == task["difficulty"]
    assert bench["license"] == "Apache-2.0"


def test_exporter_writes_three_layouts():
    with tempfile.TemporaryDirectory(prefix="alh-m3-") as td:
        out = Path(td) / "out"
        exp = Exporter(out)
        task = load_task(TASKS_DIR / "uart-baud-fix" / "task.yaml")
        exp.add(_fake_trace("PASS", "uart-baud-fix"), task)
        exp.add(_fake_trace("FAIL", "uart-baud-fix"), task)
        summary = exp.write_summary()
        manifest = exp.write_manifest()

        assert (out / "sft" / "uart-baud-fix.json").exists()
        assert (out / "rl" / "uart-baud-fix.json").exists()
        assert (out / "benchmark" / "uart-baud-fix.json").exists()

        s = json.loads(summary.read_text(encoding="utf-8"))
        assert s["sft_samples"] == 1
        assert s["rl_samples"] == 2

        m = json.loads(manifest.read_text(encoding="utf-8"))
        assert set(m["layouts"]) == {"sft", "rl", "benchmark"}
        assert m["stats"]["sft_samples"] == 1


def test_env_fault_not_counted_as_data():
    with tempfile.TemporaryDirectory(prefix="alh-m3-") as td:
        exp = Exporter(Path(td))
        exp.add(_fake_trace("ENV_FAULT", "x"), None)
        assert exp.stats.sft == 0
        assert exp.stats.rl == 0
        assert exp.stats.dropped_env_fault == 1


def _main() -> int:
    tests = [
        test_sft_only_accepts_pass,
        test_rl_rejects_env_fault,
        test_rl_reward_matches_verdict,
        test_prompt_comes_from_task_def,
        test_attribution_distinguishes_failures,
        test_attribution_detects_link_error,
        test_benchmark_has_full_spec,
        test_exporter_writes_three_layouts,
        test_env_fault_not_counted_as_data,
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
