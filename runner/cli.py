"""M1 执行器：reset → 执行 → 记录 → 验证 → 导出

用法：
    python -m runner.cli run tasks/embedded/uart-echo-baud/task.yaml --workdir <工作目录>
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from .environment import EnvFault, Workspace, load_task
from .recorder import Recorder, Trace
from .verifier import Verifier

REPO_ROOT = Path(__file__).resolve().parent.parent


class TaskRunner:
    def __init__(self, task_path: Path, workdir: Path | None = None) -> None:
        self.task_path = Path(task_path)
        self.task = load_task(self.task_path)
        self.workdir = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="alh-run-"))

    def run(self, agent: Callable[[Recorder, dict[str, Any]], None]) -> dict[str, Any]:
        """执行完整链路。agent 是一个回调，模拟被测 Agent 的动作。"""
        task = self.task
        template = self.task_path.parent / (task.get("env", {}).get("template") or "")

        if not task.get("env", {}).get("template"):
            raise ValueError("任务定义缺少 env.template（M1 使用本地目录模板）")

        trace = Trace(
            task_id=task.get("id", "unknown"),
            scenario=task.get("scenario", "unknown"),
            meta={
                "task_file": str(self.task_path),
                "difficulty": task.get("difficulty"),
                "timeout_s": task.get("timeout_s"),
            },
        )

        # Layer 1 · 环境
        ws = Workspace.from_template(template, workdir=self.workdir)

        try:
            # reset 契约校验
            initial_hash = ws.reset()
            trace.meta["initial_state_hash"] = initial_hash

            rec = Recorder(ws, trace)

            # Agent 执行
            agent(rec, task)

            # Layer 3 · 验证
            verdict = Verifier(ws, task).run()
            trace.assertions = [a.to_dict() for a in verdict.assertions]
            trace.meta["verdict_reason"] = verdict.reason
            trace.meta["final_state_hash"] = ws.state_hash()
            trace.meta["files_changed"] = ws.changed_files()
            trace.finish(verdict.verdict)

            return trace.to_dict()

        except EnvFault as exc:
            trace.meta["env_fault"] = str(exc)
            trace.finish("ENV_FAULT")
            return trace.to_dict()
        finally:
            ws.cleanup()


# ---------- 内置演示 Agent ----------

def demo_agent_fix_baud(rec: Recorder, task: dict[str, Any]) -> None:
    """演示 Agent：定位并修复波特率错误。

    模拟真实 Agent 的动作序列：探查 → 定位 → 修改 → 编译 → 验证。
    """
    rec.note("先看工程结构和当前波特率配置")
    rec.shell("ls -la src include 2>/dev/null || ls -la")

    rec.note("读 uart 初始化代码，找 BRR 计算逻辑")
    r = rec.shell("cat src/uart.c 2>/dev/null || cat uart.c")
    if r.exit_code != 0:
        rec.note("工程结构与预期不同，改用递归查找")
        rec.shell("find . -name '*uart*' -o -name '*serial*' | head -20")

    rec.note("定位 BRR 赋值行，确认当前值与目标波特率不符")
    rec.shell("grep -rn 'BRR' src include 2>/dev/null | head -20")

    rec.note("修正 BRR 值为 0x2D9（84MHz/115200 = 729.16 ≈ 0x2D9）")
    rec.shell(
        "python -c \"import pathlib;p=pathlib.Path('src/uart.c');"
        "t=p.read_text(encoding='utf-8');"
        "p.write_text(t.replace('0x8B','0x2D9'),encoding='utf-8');"
        "print('patched')\""
    )

    rec.note("编译验证")
    rec.shell("make 2>&1 | tail -20 || echo 'make skipped'")

    rec.note("串口回环验证：运行固件，确认收到 OK")
    rec.shell("./build/firmware || ./build/firmware.exe")


def demo_agent_noop(rec: Recorder, task: dict[str, Any]) -> None:
    """什么都不做的 Agent，用于验证 FAIL 路径。"""
    rec.note("不做任何修改，直接提交")
    rec.shell("ls")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="runner.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="执行一个任务")
    p_run.add_argument("task", type=Path, help="任务 YAML 路径")
    p_run.add_argument("--workdir", type=Path, default=None)
    p_run.add_argument("--agent", default="fix", choices=["fix", "noop", "sglang"])
    p_run.add_argument("--out", type=Path, default=None, help="轨迹输出路径")
    p_run.add_argument("--json", action="store_true", help="只输出 JSON")
    p_run.add_argument("--sglang-base-url", default=None, help="SGLang OpenAI 兼容端点")
    p_run.add_argument("--sglang-model", default=None, help="SGLang 模型名")
    p_run.add_argument("--max-turns", type=int, default=24, help="SGLang Agent 最大轮数")

    p_show = sub.add_parser("show", help="打印已有轨迹摘要")
    p_show.add_argument("trace", type=Path)

    args = parser.parse_args(argv)

    if args.command == "show":
        data = json.loads(args.trace.read_text(encoding="utf-8"))
        print(f"任务: {data['task_id']}")
        print(f"判定: {data['verdict']}")
        print(f"轮数: {data.get('turn_count', 0)}")
        for a in data.get("assertions", []):
            mark = "PASS" if a["passed"] else "FAIL"
            print(f"  [{mark}] {a['kind']}: {a['detail']}")
        return 0

    if args.command == "run":
        if args.agent == "sglang":
            from .sglang_agent import make_sglang_agent

            agent = make_sglang_agent(
                base_url=args.sglang_base_url,
                model=args.sglang_model,
                max_turns=args.max_turns,
            )
        else:
            agent = demo_agent_fix_baud if args.agent == "fix" else demo_agent_noop
        runner = TaskRunner(args.task, workdir=args.workdir)
        result = runner.run(agent)

        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(
                json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"任务: {result['task_id']}")
            print(f"判定: {result['verdict']}")
            print(f"轮数: {result['turn_count']}")
            print(f"原因: {result['meta'].get('verdict_reason', '')}")
            print("断言:")
            for a in result["assertions"]:
                mark = "PASS" if a["passed"] else "FAIL"
                print(f"  [{mark}] {a['kind']}: {a['detail']}")
            if result["meta"].get("files_changed"):
                print("变更文件:")
                for f in result["meta"]["files_changed"]:
                    print(f"  {f}")
            if args.out:
                print(f"轨迹已保存: {args.out}")

        return 0 if result["verdict"] == "PASS" else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
