"""Layer 3 · Verify

验证层职责：
- 执行任务定义的断言集
- 区分「模型失败」与「环境故障」
- 命中 forbidden 规则直接判失败

断言类型见 docs/task-schema.md
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .environment import EnvFault, Workspace


@dataclass
class AssertionResult:
    kind: str
    spec: dict[str, Any]
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "spec": self.spec,
            "passed": self.passed,
            "detail": self.detail,
        }


@dataclass
class Verdict:
    verdict: str  # PASS / FAIL / ENV_FAULT
    assertions: list[AssertionResult] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "reason": self.reason,
            "assertions": [a.to_dict() for a in self.assertions],
        }


class Verifier:
    def __init__(self, workspace: Workspace, task: dict[str, Any]) -> None:
        self.ws = workspace
        self.task = task

    # ---------- 断言实现 ----------

    def _check_build(self, spec: dict[str, Any]) -> AssertionResult:
        """编译类断言：执行命令并检查退出码。"""
        cmd = spec.get("cmd")
        if not cmd:
            return AssertionResult("build", spec, False, "缺少 cmd")
        expect = int(spec.get("exit_code", 0))
        r = self.ws.exec(cmd, timeout_s=float(spec.get("timeout_s", 300)))
        ok = r.exit_code == expect
        detail = f"exit={r.exit_code} (期望 {expect})"
        if not ok and spec.get("stderr_contains"):
            ok = spec["stderr_contains"] in r.stderr
            detail += f"; stderr 含 '{spec['stderr_contains']}'={ok}"
        return AssertionResult("build", spec, ok, detail)

    def _check_serial(self, spec: dict[str, Any]) -> AssertionResult:
        """串口类断言：执行命令，匹配输出。"""
        cmd = spec.get("cmd")
        expect = spec.get("expect", "")
        if not cmd:
            return AssertionResult("serial", spec, False, "缺少 cmd")
        r = self.ws.exec(cmd, timeout_s=float(spec.get("timeout_ms", 3000)) / 1000)
        blob = r.stdout + r.stderr
        if spec.get("regex"):
            ok = re.search(expect, blob) is not None
        else:
            ok = expect in blob
        return AssertionResult("serial", spec, ok, f"输出{'匹配' if ok else '不匹配'} '{expect}'")

    def _check_file(self, spec: dict[str, Any]) -> AssertionResult:
        """文件类断言：存在 / 包含 / 不包含。"""
        rel = spec.get("path")
        if not rel:
            return AssertionResult("file", spec, False, "缺少 path")
        p = self.ws.root / rel
        if not p.exists():
            return AssertionResult("file", spec, False, f"文件不存在: {rel}")
        if "contains" in spec:
            text = p.read_text(encoding="utf-8", errors="replace")
            ok = spec["contains"] in text
            return AssertionResult("file", spec, ok, f"内容{'包含' if ok else '不包含'}指定串")
        if "not_contains" in spec:
            text = p.read_text(encoding="utf-8", errors="replace")
            ok = spec["not_contains"] not in text
            return AssertionResult("file", spec, ok, f"内容{'不含' if ok else '仍含'}禁用串")
        return AssertionResult("file", spec, True, "文件存在")

    def _check_register(self, spec: dict[str, Any]) -> AssertionResult:
        """寄存器类断言：通过任务提供的读取脚本取值比对。

        真实实现中由 QEMU/调试器读取；M1 阶段用任务自带的读取命令模拟。
        """
        cmd = spec.get("cmd")
        if not cmd:
            return AssertionResult("register", spec, False, "缺少 cmd（寄存器读取命令）")
        r = self.ws.exec(cmd, timeout_s=30)
        want = str(spec.get("equals", "")).lower()
        got = r.stdout.strip().lower()
        ok = want in got
        return AssertionResult("register", spec, ok, f"读到 '{got}' 期望含 '{want}'")

    def _check_timing(self, spec: dict[str, Any]) -> AssertionResult:
        """时序类断言：命令耗时上限。"""
        cmd = spec.get("cmd")
        limit = float(spec.get("max_ms", 5000))
        if not cmd:
            return AssertionResult("timing", spec, False, "缺少 cmd")
        r = self.ws.exec(cmd, timeout_s=limit / 1000 + 5)
        ok = r.duration_ms <= limit
        return AssertionResult("timing", spec, ok, f"{r.duration_ms}ms (上限 {limit}ms)")

    # ---------- 主流程 ----------

    def _dispatch(self, spec: dict[str, Any]) -> AssertionResult:
        kind = next((k for k in spec if k in {
            "build", "serial", "file", "register", "timing"
        }), None)
        if kind is None:
            return AssertionResult("unknown", spec, False, f"未知断言: {spec}")

        inner = spec[kind]
        if kind == "file":
            payload = dict(inner) if isinstance(inner, dict) else {"path": inner}
        elif kind in ("build", "serial", "register", "timing"):
            payload = dict(inner) if isinstance(inner, dict) else {}
            if isinstance(inner, str):
                payload["cmd"] = inner
        else:
            payload = {}

        fn = {
            "build": self._check_build,
            "serial": self._check_serial,
            "file": self._check_file,
            "register": self._check_register,
            "timing": self._check_timing,
        }[kind]
        return fn(payload)

    def _check_forbidden(self) -> AssertionResult | None:
        """检查工作区是否命中禁止行为。"""
        rules = self.task.get("forbidden") or []
        if not rules:
            return None
        changed = self.ws.changed_files()
        for rule in rules:
            pattern = rule.get("pattern") if isinstance(rule, dict) else str(rule)
            if not pattern:
                continue
            for item in changed:
                if pattern in item:
                    return AssertionResult(
                        "forbidden", rule, False, f"命中禁止规则 '{pattern}': {item}"
                    )
        return AssertionResult("forbidden", {"rules": rules}, True, "未命中禁止规则")

    def run(self) -> Verdict:
        try:
            if not self.ws.is_pristine() and self.task.get("assert") and not self.task.get("allow_dirty"):
                # 工作区已改动是正常现象（Agent 改代码），这里不做拦截
                pass
        except EnvFault as exc:
            return Verdict("ENV_FAULT", [], str(exc))

        results: list[AssertionResult] = []

        fb = self._check_forbidden()
        if fb is not None:
            results.append(fb)
            if not fb.passed:
                return Verdict("FAIL", results, "命中禁止行为")

        for spec in self.task.get("assert") or []:
            try:
                results.append(self._dispatch(spec))
            except EnvFault as exc:
                return Verdict("ENV_FAULT", results, str(exc))
            except Exception as exc:  # 断言自身异常 → 环境故障
                return Verdict("ENV_FAULT", results, f"断言执行异常: {exc}")

        if not results:
            return Verdict("FAIL", results, "任务未定义任何断言")

        all_pass = all(r.passed for r in results)
        failed = [r for r in results if not r.passed]
        reason = "全部断言通过" if all_pass else f"{len(failed)} 项断言失败"
        return Verdict("PASS" if all_pass else "FAIL", results, reason)
