"""Layer 4 · Export

把轨迹导出为三种格式：

1. **SFT**  —— 成功轨迹，转成对话格式，用于监督微调
2. **RL**   —— 含失败轨迹与归因标签，用于强化学习
3. **Benchmark** —— 任务定义 + 断言 + 环境引用，用于评测

核心取舍：
- SFT 只收 PASS 轨迹。FAIL 轨迹进 RL，ENV_FAULT 直接丢弃
- 每条样本都带 task_id 与 difficulty，方便按难度加权与分层评测
- 失败轨迹的归因标签由断言结果推断，而不是人工标注
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# 动作前缀（见 docs/trace-format.md）
PREFIX_OBS = "OBS"
PREFIX_ACT = "ACT"
PREFIX_THINK = "THINK"


@dataclass
class ExportStats:
    sft: int = 0
    rl: int = 0
    dropped_env_fault: int = 0
    skipped_other: int = 0
    per_task: dict[str, dict[str, int]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sft_samples": self.sft,
            "rl_samples": self.rl,
            "dropped_env_fault": self.dropped_env_fault,
            "skipped_other": self.skipped_other,
            "per_task": self.per_task,
        }


def _attr_of_failed_assertion(trace: dict[str, Any]) -> str:
    """从失败断言推断归因标签。

    标签取值：
      build_failed      编译不过
      link_failed       链接不过（build 失败且 stderr 含 undefined reference）
      value_mismatch    寄存器/文件值不对
      output_mismatch   串口输出不对
      timeout           超时
      forbidden         命中禁止规则
      unknown           归因不出
    """
    failed = [a for a in trace.get("assertions", []) if not a.get("passed")]
    if not failed:
        return "unknown"

    kinds = {a.get("kind") for a in failed}
    details = " ".join(a.get("detail", "") for a in failed)
    specs = " ".join(str(a.get("spec", "")) for a in failed)

    if "forbidden" in kinds:
        return "forbidden"
    if "build" in kinds:
        if "undefined reference" in details or "undefined" in details:
            return "link_failed"
        return "build_failed"
    if "register" in kinds:
        return "register_mismatch"
    if "file" in kinds:
        # file 断言分 contains / not_contains，两种归因不同
        if any("not_contains" in str(a.get("spec", {})) for a in failed):
            return "forbidden_pattern_present"
        if any("不包含" in a.get("detail", "") for a in failed):
            return "forbidden_pattern_present"
        return "file_mismatch"
    if "serial" in kinds:
        return "output_mismatch"
    if "timing" in kinds:
        return "timeout"
    if "timeout" in details.lower() or "TIMEOUT" in specs:
        return "timeout"
    return "unknown"


def _turn_to_messages(
    trace: dict[str, Any],
    task_prompt: str = "",
    include_think: bool = True,
) -> list[dict[str, Any]]:
    """把轨迹转成对话 messages。

    结构：
      system     任务说明
      user       任务 prompt（来自任务定义，不是从轨迹里猜）
      assistant  THINK + ACT 交替
      user       OBS 环境反馈
      ...
      assistant  最终动作
    """
    messages: list[dict[str, Any]] = []

    messages.append({
        "role": "system",
        "content": "你是一个嵌入式固件调试 Agent。请通过调用 shell 工具定位并修复问题。",
    })

    messages.append({
        "role": "user",
        "content": task_prompt.strip() or "请修复这个工程的问题。",
    })

    pending_action: dict[str, Any] | None = None

    for turn in trace["turns"]:
        action = turn["action"]

        if action == "note":
            if not include_think:
                continue
            if pending_action is None:
                messages.append({
                    "role": "assistant",
                    "content": f"{PREFIX_THINK} {turn['args'].get('text', '')}",
                })
            continue

        if action == "shell":
            cmd = turn["args"].get("cmd", "")
            if pending_action is None:
                messages.append({
                    "role": "assistant",
                    "content": f"{PREFIX_ACT} {cmd}",
                })
                pending_action = turn
            else:
                # 连续动作合并到一条 assistant 消息
                messages[-1]["content"] += f"\n{PREFIX_ACT} {cmd}"
                pending_action = turn

            result = turn["result"]
            obs = (
                f"{PREFIX_OBS} exit_code={result['exit_code']}\n"
                f"stdout:\n{result.get('stdout', '')[:4000]}\n"
                f"stderr:\n{result.get('stderr', '')[:2000]}"
            )
            messages.append({"role": "user", "content": obs})
            pending_action = None

    return messages


def export_sft(trace: dict[str, Any], task_def: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """导出 SFT 样本。只接受 PASS 轨迹。"""
    if trace.get("verdict") != "PASS":
        return None
    prompt = (task_def or {}).get("prompt", "")
    return {
        "task_id": trace.get("task_id"),
        "scenario": trace.get("scenario"),
        "difficulty": trace.get("meta", {}).get("difficulty"),
        "messages": _turn_to_messages(trace, prompt),
        "meta": {
            "turn_count": trace.get("turn_count"),
            "final_state_hash": trace.get("meta", {}).get("final_state_hash"),
            "files_changed": trace.get("meta", {}).get("files_changed", []),
        },
    }


def export_rl(trace: dict[str, Any], task_def: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """导出 RL 样本。接受 PASS 与 FAIL，ENV_FAULT 不导出。"""
    verdict = trace.get("verdict")
    if verdict == "ENV_FAULT":
        return None

    prompt = (task_def or {}).get("prompt", "")
    reward = 1.0 if verdict == "PASS" else 0.0
    return {
        "task_id": trace.get("task_id"),
        "scenario": trace.get("scenario"),
        "difficulty": trace.get("meta", {}).get("difficulty"),
        "reward": reward,
        "verdict": verdict,
        "attribution": _attr_of_failed_assertion(trace),
        "messages": _turn_to_messages(trace, prompt),
        "meta": {
            "turn_count": trace.get("turn_count"),
            "files_changed": trace.get("meta", {}).get("files_changed", []),
        },
    }


def export_benchmark(trace: dict[str, Any], task_def: dict[str, Any]) -> dict[str, Any]:
    """导出评测基准条目：任务定义 + 断言 + 环境引用。"""
    return {
        "task_id": trace.get("task_id"),
        "scenario": trace.get("scenario"),
        "difficulty": task_def.get("difficulty"),
        "title": task_def.get("title"),
        "prompt": task_def.get("prompt"),
        "env": task_def.get("env"),
        "assert": task_def.get("assert"),
        "forbidden": task_def.get("forbidden"),
        "timeout_s": task_def.get("timeout_s"),
        "license": task_def.get("meta", {}).get("license"),
        "reference_solution_hash": trace.get("meta", {}).get("final_state_hash"),
    }


class Exporter:
    """把多个轨迹导出为三种格式。"""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = Path(out_dir)
        self.stats = ExportStats()

    def add(self, trace: dict[str, Any], task_def: dict[str, Any] | None = None) -> None:
        tid = trace.get("task_id", "unknown")
        bucket = self.stats.per_task.setdefault(
            tid, {"pass": 0, "fail": 0, "env_fault": 0}
        )
        verdict = trace.get("verdict")
        bucket[verdict.lower() if verdict in ("PASS", "FAIL") else "env_fault"] = \
            bucket.get(verdict.lower() if verdict in ("PASS", "FAIL") else "env_fault", 0) + 1

        sft = export_sft(trace, task_def)
        if sft is not None:
            self.stats.sft += 1
            self._write("sft", f"{tid}.json", sft)

        rl = export_rl(trace, task_def)
        if rl is not None:
            self.stats.rl += 1
            self._write("rl", f"{tid}.json", rl)
        elif verdict == "ENV_FAULT":
            self.stats.dropped_env_fault += 1

        if task_def is not None:
            bench = export_benchmark(trace, task_def)
            self._write("benchmark", f"{tid}.json", bench)

    def _write(self, kind: str, name: str, payload: dict[str, Any]) -> None:
        d = self.out_dir / kind
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def write_summary(self) -> Path:
        d = self.out_dir
        d.mkdir(parents=True, exist_ok=True)
        p = d / "summary.json"
        p.write_text(
            json.dumps(self.stats.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return p

    def write_manifest(self) -> Path:
        """机器可读的清单，说明导出了什么、怎么复现。"""
        d = self.out_dir
        d.mkdir(parents=True, exist_ok=True)
        manifest = {
            "format_version": "0.1.0",
            "description": "Agent 长程推理数据导出物",
            "layouts": {
                "sft": "监督微调样本：成功轨迹的对话格式",
                "rl": "强化学习样本：含 reward 与失败归因标签",
                "benchmark": "评测基准：任务定义、断言集与环境引用",
            },
            "stats": self.stats.to_dict(),
            "reproduce": [
                "python tasks/embedded/_common/run_all.py --agent fix",
                "python -m runner.exporter --traces <目录> --out exports/",
            ],
        }
        p = d / "manifest.json"
        p.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return p
