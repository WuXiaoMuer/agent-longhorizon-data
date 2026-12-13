"""Layer 1 · Environment

环境层职责：
- 构建可重置的工作区快照
- 提供 reset() 并校验 state_hash == initial_hash
- 提供受控的 shell 执行入口

设计要点见 docs/decisions.md ADR-0003：reset 后哈希不一致必须判为 ENV_FAULT，
而不是模型失败，否则会污染训练数据。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class EnvFault(RuntimeError):
    """环境故障：与模型能力无关，该轨迹不得进入训练集。"""


def _find_posix_shell() -> str | None:
    """定位一个 POSIX shell。

    Windows 上 subprocess(shell=True) 默认走 cmd.exe，无法解析
    `2>/dev/null`、`&&`、`|` 等 POSIX 语法，会让任务脚本行为与 Linux 不一致。
    这里优先寻找 bash / sh，保证跨平台任务定义可移植。
    """
    if os.name != "nt":
        return None  # POSIX 系统直接用默认 shell

    candidates = [
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"D:\mingw\w64devkit\bin\bash.exe",
        r"C:\msys64\usr\bin\bash.exe",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    # 退化为 PATH 查找
    for name in ("bash", "sh"):
        found = shutil.which(name)
        if found:
            return found
    return None


_POSIX_SHELL = _find_posix_shell()


def tree_hash(root: Path, ignore: tuple[str, ...] = (".git", "__pycache__")) -> str:
    """对目录内容做内容寻址哈希，用于 reset 契约校验。"""
    h = hashlib.sha256()
    if not root.exists():
        return "sha256:EMPTY"
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if any(part in ignore for part in rel.parts):
            continue
        if path.is_dir():
            h.update(f"D:{rel.as_posix()}\n".encode())
        else:
            h.update(f"F:{rel.as_posix()}:{path.stat().st_size}\n".encode())
            with path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    h.update(chunk)
    return "sha256:" + h.hexdigest()


@dataclass
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    cmd: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "cmd": self.cmd,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_ms": self.duration_ms,
        }


@dataclass
class Workspace:
    """一个可重置的工作区。

    当前实现使用本地目录 + 快照副本，保证跨平台可跑。
    M4 阶段将替换为容器镜像 + 文件系统快照。
    """

    root: Path
    _snapshot_dir: Path | None = field(default=None, repr=False)
    _initial_hash: str | None = field(default=None, repr=False)

    # ---------- 生命周期 ----------

    @classmethod
    def from_template(cls, template: Path, workdir: Path | None = None) -> "Workspace":
        """从模板目录创建可重置工作区。"""
        template = Path(template).resolve()
        if not template.is_dir():
            raise EnvFault(f"模板目录不存在: {template}")

        base = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="alh-ws-"))
        base.mkdir(parents=True, exist_ok=True)

        snap = base / "_snapshot"
        live = base / "work"

        for d in (snap, live):
            if d.exists():
                shutil.rmtree(d)
        shutil.copytree(template, snap)
        shutil.copytree(template, live)

        ws = cls(root=live, _snapshot_dir=snap)
        ws._initial_hash = tree_hash(snap)
        return ws

    def reset(self) -> str:
        """恢复到初始状态，并校验 reset 契约。"""
        if self._snapshot_dir is None or self._initial_hash is None:
            raise EnvFault("工作区未通过 from_template 初始化，无法 reset")

        if self.root.exists():
            shutil.rmtree(self.root)
        shutil.copytree(self._snapshot_dir, self.root)

        actual = tree_hash(self.root)
        if actual != self._initial_hash:
            raise EnvFault(
                f"reset 契约失败: 期望 {self._initial_hash}, 实际 {actual}"
            )
        return actual

    def state_hash(self) -> str:
        return tree_hash(self.root)

    def is_pristine(self) -> bool:
        return self.state_hash() == self._initial_hash

    # ---------- 执行 ----------

    def exec(
        self,
        cmd: str,
        timeout_s: float = 120.0,
        env_extra: dict[str, str] | None = None,
    ) -> ExecResult:
        """在工作区内执行 shell 命令，捕获 stdout/stderr/退出码/耗时。"""
        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        if env_extra:
            env.update(env_extra)

        started = time.monotonic()
        try:
            if _POSIX_SHELL:
                # 用 bash -c 保证任务脚本在 Windows 与 Linux 行为一致
                proc = subprocess.run(
                    [_POSIX_SHELL, "-c", cmd],
                    cwd=str(self.root),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    env=env,
                    encoding="utf-8",
                    errors="replace",
                )
            else:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=str(self.root),
                    capture_output=True,
                    text=True,
                    timeout=timeout_s,
                    env=env,
                    encoding="utf-8",
                    errors="replace",
                )
            elapsed = int((time.monotonic() - started) * 1000)
            return ExecResult(
                exit_code=proc.returncode,
                stdout=proc.stdout or "",
                stderr=proc.stderr or "",
                duration_ms=elapsed,
                cmd=cmd,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = int((time.monotonic() - started) * 1000)
            return ExecResult(
                exit_code=124,
                stdout=(exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                stderr=f"TIMEOUT after {timeout_s}s",
                duration_ms=elapsed,
                cmd=cmd,
            )

    # ---------- 副作用 ----------

    def changed_files(self) -> list[str]:
        """相对初始快照，返回被修改/新增/删除的文件列表。"""
        if self._snapshot_dir is None:
            return []

        def index(base: Path) -> dict[str, tuple[int, str]]:
            out: dict[str, tuple[int, str]] = {}
            if not base.exists():
                return out
            for p in sorted(base.rglob("*")):
                if p.is_file():
                    rel = p.relative_to(base).as_posix()
                    out[rel] = (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
            return out

        before = index(self._snapshot_dir)
        after = index(self.root)

        changed: list[str] = []
        for rel, meta in after.items():
            if rel not in before:
                changed.append(f"+ {rel}")
            elif before[rel][1] != meta[1]:
                changed.append(f"~ {rel}")
        for rel in before:
            if rel not in after:
                changed.append(f"- {rel}")
        return changed

    def cleanup(self) -> None:
        base = self.root.parent
        if base.exists() and base.name.startswith("alh-ws-"):
            shutil.rmtree(base, ignore_errors=True)


def load_task(task_path: Path) -> dict[str, Any]:
    """读取 YAML 任务定义。优先 PyYAML，缺失时给出明确提示。"""
    task_path = Path(task_path)
    text = task_path.read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "需要 PyYAML 解析任务定义：pip install pyyaml"
        ) from exc
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError(f"任务定义格式错误: {task_path}")
    return data


def dump_json(obj: Any, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
