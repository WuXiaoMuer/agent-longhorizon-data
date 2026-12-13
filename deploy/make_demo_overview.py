"""生成演示速览：把所有关键输出汇总成一份可打印/可录屏的文本。

用途：
  1. 录制演示视频时照着念
  2. 让不了解项目的人快速了解全貌

用法：python deploy/make_demo_overview.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from runner.cli import TaskRunner  # noqa: E402
from runner.environment import load_task  # noqa: E402

TASKS_DIR = REPO_ROOT / "tasks" / "embedded"
OUT = REPO_ROOT / "deploy" / "demo-overview.txt"


def section(title: str) -> str:
    return f"\n{'=' * 72}\n  {title}\n{'=' * 72}\n"


def _make_exploring_agent():
    """构造一个「先探查、再定位、后修复」的 Agent，演示用。"""
    def agent(rec, task):
        rec.note("先看工程结构和驱动文件")
        rec.shell("ls -la src include")
        rec.note("读 UART 初始化代码，找波特率配置")
        rec.shell("grep -n 'BRR\\|baud' src/uart.c")
        rec.note("发现 BRR 写成了 0x8B，对应波特率约 604316，与目标 115200 相差甚远")
        rec.note("按 84MHz / 115200 = 729.16 ≈ 0x2D9 修正")
        rec.shell(
            "python -c \"import pathlib;p=pathlib.Path('src/uart.c');"
            "t=p.read_text(encoding='utf-8');"
            "p.write_text(t.replace('0x8B','0x2D9'),encoding='utf-8');print('patched')\""
        )
        rec.note("重新编译并验证串口输出")
        rec.shell("make")
        rec.shell("./build/firmware")
    return agent


def main() -> int:
    out: list[str] = []

    out.append("Firmware Trace · 演示速览")
    out.append("把真实固件工程变成可重置、可回放、可机器判定的 Agent 长程任务")

    # ---------- 1. 项目定位 ----------
    out.append(section("1. 解决的问题"))
    out.append(
        "Agent 做嵌入式开发时，环境不可重置、轨迹不可回放、成功不可判定。\n"
        "结果：跑一次脏一次，失败无法定位，没有机器可判定的成功信号就无法做 RL。\n"
        "\n"
        "四层架构：\n"
        "  Layer 1 Environment  容器快照 + 工具链 + 虚拟串口 + QEMU\n"
        "  Layer 2 Record       工具调用拦截 → 结构化轨迹\n"
        "  Layer 3 Verify       机器可判定的成功条件\n"
        "  Layer 4 Export       SFT / RL / benchmark 三格式导出"
    )

    # ---------- 2. 任务集 ----------
    out.append(section("2. 任务集（10 条，6 类失败信号）"))
    tasks = sorted(TASKS_DIR.glob("*/task.yaml"))
    out.append(f"{'任务':30s} {'难度':>4s}  {'断言':>4s}")
    out.append("-" * 72)
    for t in tasks:
        d = load_task(t)
        n = len(d.get("assert") or [])
        out.append(f"{d['id']:30s} {d.get('difficulty', '?'):>4}  {n:>4}")

    # ---------- 3. 单任务演示 ----------
    out.append(section("3. 单任务执行（uart-baud-fix）"))
    task_file = TASKS_DIR / "uart-baud-fix" / "task.yaml"
    task = load_task(task_file)

    from tasks.embedded._common.solvers import SOLVERS  # noqa: E402

    solver = SOLVERS["uart-baud-fix"]

    with tempfile.TemporaryDirectory(prefix="alh-demo-") as td:
        result = TaskRunner(task_file, workdir=Path(td) / "ws").run(solver)

    out.append("任务描述（节选）：")
    for line in task["prompt"].strip().splitlines()[:4]:
        out.append(f"  {line}")
    out.append("")
    out.append(f"执行轮数: {result['turn_count']}")
    out.append(f"判定: {result['verdict']}")
    out.append("断言结果:")
    for a in result["assertions"]:
        mark = "PASS" if a["passed"] else "FAIL"
        out.append(f"  [{mark}] {a['kind']:9s} {a['detail']}")

    # ---------- 3b. 多轮探索样例 ----------
    out.append("")
    out.append("多轮探索轨迹样例（模拟真实 Agent 的探查 → 定位 → 修复过程）:")
    with tempfile.TemporaryDirectory(prefix="alh-demo2-") as td:
        multi = TaskRunner(task_file, workdir=Path(td) / "ws").run(_make_exploring_agent())
    for t_ in multi["turns"]:
        side = t_["side_effects"]
        changed = ", ".join(side.get("files_changed", [])) or "(无)"
        if t_["action"] == "note":
            out.append(f"  turn {t_['turn']} [THINK] {t_['args'].get('text','')[:56]}")
        else:
            cmd = t_["args"].get("cmd", "")[:56]
            out.append(f"  turn {t_['turn']} [ACT]   {cmd}")
            out.append(f"        exit={t_['result'].get('exit_code')}  变更: {changed}")
    out.append(f"  => 判定 {multi['verdict']}，共 {multi['turn_count']} 轮")

    # ---------- 4. 区分力 ----------
    out.append(section("4. 断言的区分力（同一个任务，Agent 不干活就失败）"))
    with tempfile.TemporaryDirectory(prefix="alh-demo-") as td:
        noop = TaskRunner(task_file, workdir=Path(td) / "ws").run(
            lambda rec, tk: (rec.note("不做任何修改"), rec.shell("ls"))
        )
    out.append(f"noop agent 判定: {noop['verdict']}")
    out.append("失败断言:")
    for a in noop["assertions"]:
        if not a["passed"]:
            out.append(f"  [FAIL] {a['kind']:9s} {a['detail']}")

    # ---------- 5. 导出 ----------
    out.append(section("5. 数据导出"))
    exp = REPO_ROOT / "exports" / "fix"
    if exp.exists():
        sft = list((exp / "sft").glob("*.json")) if (exp / "sft").exists() else []
        rl = list((exp / "rl").glob("*.json")) if (exp / "rl").exists() else []
        bench = list((exp / "benchmark").glob("*.json")) if (exp / "benchmark").exists() else []
        out.append(f"  SFT 样本       {len(sft)} 个（只收成功轨迹）")
        out.append(f"  RL 样本        {len(rl)} 个（含 reward 与失败归因）")
        out.append(f"  Benchmark 条目 {len(bench)} 个（任务定义 + 断言集）")
    else:
        out.append("  （尚未生成，执行：python -m runner.exporter_cli --agent fix --out exports/）")

    # ---------- 6. 自测 ----------
    out.append(section("6. 自测结果"))
    for t_name in ["test_m1.py", "test_m2_suite.py", "test_m3_export.py"]:
        p = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / t_name)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(REPO_ROOT),
        )
        last = [ln for ln in p.stdout.strip().splitlines() if "通过" in ln]
        out.append(f"  {t_name:22s} {last[-1] if last else '?'}")

    # ---------- 7. 复现 ----------
    out.append(section("7. 一键复现"))
    out.append(
        "  ./deploy/run.sh --offline     # 离线回放，验证可复现\n"
        "  ./deploy/run.sh --export      # 完整流程并导出数据集\n"
        "  python -m runner.exporter_cli --agent fix --out exports/\n"
        "\n"
        "  仓库: https://github.com/WuXiaoMuer/agent-longhorizon-data"
    )

    text = "\n".join(out) + "\n"
    OUT.write_text(text, encoding="utf-8")
    print(text)
    print(f"已写入: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
