"""SGLang Agent：用本地 SGLang 服务驱动长程任务。

核心设计：
SGLang 的 OpenAI 兼容端点支持 function calling，这里把「执行 shell 命令」
暴露成一个工具，让模型自主决定下一步动作。每一轮的工具调用与结果
都会被 Recorder 落盘，形成可回放轨迹。

全程离线：推理由本机自建服务完成，不访问任何外部 API。
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable

from .environment import Workspace
from .recorder import Recorder

SYSTEM_PROMPT = """你是一个嵌入式固件调试 Agent。

你的工作目录里有一个真实的 C 工程。当前固件存在缺陷，串口没有回显。

规则：
1. 每次只做一个动作，然后等待环境反馈。
2. 你可以调用 shell 工具执行命令（make、grep、cat、编辑文件等）。
3. 找到根因后修改代码，注意不要修改 Makefile。
4. 改完必须重新编译确认。
5. 最终运行程序，输出里应出现 OK。

参考：USART1 的 APB2 时钟是 84MHz，目标波特率 115200，
BRR = fCK / baud。
"""


TOOL_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "shell",
            "description": "在工作目录执行一条 shell 命令，返回退出码、stdout、stderr。",
            "parameters": {
                "type": "object",
                "properties": {
                    "cmd": {"type": "string", "description": "要执行的 shell 命令"}
                },
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "任务完成时调用，说明修复方式。",
            "parameters": {
                "type": "object",
                "properties": {
                    "summary": {"type": "string", "description": "根因与修复摘要"}
                },
                "required": ["summary"],
            },
        },
    },
]


@dataclass
class SGLangConfig:
    base_url: str = "http://127.0.0.1:30000/v1"
    model: str = "qwen4-35b-a3b"
    temperature: float = 0.2
    max_turns: int = 24
    timeout_s: float = 120.0
    request_timeout_s: float = 180.0


class SGLangAgent:
    """基于 SGLang OpenAI 兼容接口的长程 Agent。"""

    def __init__(self, config: SGLangConfig | None = None) -> None:
        self.cfg = config or SGLangConfig()
        self._messages: list[dict[str, Any]] = []

    # ---------- 服务调用 ----------

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        import urllib.request

        url = self.cfg.base_url.rstrip("/") + path
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.cfg.request_timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def health_check(self) -> bool:
        import urllib.error
        import urllib.request

        url = self.cfg.base_url.rstrip("/").removesuffix("/v1") + "/health"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                return resp.status == 200
        except Exception:
            return False

    # ---------- 主循环 ----------

    def run(self, rec: Recorder, task: dict[str, Any]) -> dict[str, Any]:
        if not self.health_check():
            raise RuntimeError(
                f"SGLang 服务不可用: {self.cfg.base_url} —— 请先执行 ./run.sh 启动服务"
            )

        prompt = task.get("prompt", "").strip()
        self._messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ]

        summary = ""
        for turn in range(1, self.cfg.max_turns + 1):
            resp = self._post(
                "/chat/completions",
                {
                    "model": self.cfg.model,
                    "messages": self._messages,
                    "tools": TOOL_SCHEMA,
                    "tool_choice": "auto",
                    "temperature": self.cfg.temperature,
                },
            )

            msg = resp["choices"][0]["message"]
            calls = msg.get("tool_calls") or []

            if not calls:
                # 模型直接回话：当作思考记录，若含 finish 意图则收尾
                content = (msg.get("content") or "").strip()
                if content:
                    rec.note(content[:500])
                    self._messages.append({"role": "assistant", "content": content})
                if turn >= self.cfg.max_turns:
                    break
                # 提醒模型继续用工具
                self._messages.append(
                    {
                        "role": "user",
                        "content": "请继续使用 shell 工具操作，直到程序输出 OK。",
                    }
                )
                continue

            self._messages.append(msg)

            for call in calls:
                fn = call["function"]
                name = fn["name"]
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}

                if name == "finish":
                    summary = args.get("summary", "")
                    rec.note(f"Agent 声明完成: {summary}")
                    return {"summary": summary, "turns": turn, "finished": True}

                cmd = args.get("cmd", "").strip()
                if not cmd:
                    continue

                result = rec.shell(cmd, timeout_s=self.cfg.timeout_s)
                observation = (
                    f"exit_code={result.exit_code}\n"
                    f"stdout:\n{result.stdout[-4000:]}\n"
                    f"stderr:\n{result.stderr[-2000:]}"
                )
                self._messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": observation,
                    }
                )

        return {"summary": summary, "turns": turn, "finished": False}


def make_sglang_agent(
    base_url: str | None = None,
    model: str | None = None,
    max_turns: int = 24,
) -> Callable[[Recorder, dict[str, Any]], None]:
    """返回一个可传给 TaskRunner.run 的 agent 回调。"""

    cfg = SGLangConfig(
        base_url=base_url or os.environ.get("SGLANG_BASE_URL", "http://127.0.0.1:30000/v1"),
        model=model or os.environ.get("SGLANG_MODEL", "qwen4-35b-a3b"),
        max_turns=max_turns,
    )

    def agent(rec: Recorder, task: dict[str, Any]) -> None:
        SGLangAgent(cfg).run(rec, task)

    return agent
