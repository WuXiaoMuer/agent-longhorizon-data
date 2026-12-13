"""每个任务的参考解法，用于验证任务本身是可解的。

原则：参考解法只做最小修改。如果参考解法跑不出 PASS，
说明任务定义有问题（断言过严或缺陷不可达），必须修任务而不是改解法。
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from runner.recorder import Recorder  # noqa: E402


def _patch(rec: Recorder, old: str, new: str, path: str = "src/uart.c") -> None:
    """用 python 做精确字符串替换（避免 shell 引号转义问题）。"""
    rec.shell(
        "python -c \"import pathlib;"
        f"p=pathlib.Path('{path}');"
        "t=p.read_text(encoding='utf-8');"
        f"t=t.replace('{old}','{new}');"
        "p.write_text(t,encoding='utf-8');"
        "print('patched')\""
    )


def solve_uart_baud_fix(rec: Recorder, task: dict) -> None:
    _patch(rec, "0x8B", "0x2D9")


def solve_uart_clock_assumption(rec: Recorder, task: dict) -> None:
    _patch(rec, "0x16C", "0x2D9")


def solve_uart_zero_brr(rec: Recorder, task: dict) -> None:
    _patch(rec, "0x0;", "0x2D9;")


def solve_uart_missing_te(rec: Recorder, task: dict) -> None:
    _patch(
        rec,
        "USART1->CR1 = USART_CR1_RE | USART_CR1_UE;",
        "USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;",
    )


def solve_uart_no_clock(rec: Recorder, task: dict) -> None:
    _patch(
        rec,
        "/* 时钟未使能 */",
        "RCC->APB2ENR |= RCC_APB2ENR_USART1EN;",
    )


def solve_link_missing_symbol(rec: Recorder, task: dict) -> None:
    """把 sensor.c 加入 Makefile 的编译列表。"""
    rec.shell(
        "python -c \"import pathlib;"
        "p=pathlib.Path('Makefile');"
        "t=p.read_text(encoding='utf-8');"
        "t=t.replace('SRCS := src/uart.c src/main.c src/host_sim.c',"
        "'SRCS := src/uart.c src/main.c src/host_sim.c src/sensor.c');"
        "p.write_text(t,encoding='utf-8');"
        "print('patched')\""
    )


def solve_stack_overflow(rec: Recorder, task: dict) -> None:
    """把 8KB 栈数组改为合理大小（64 字节，够用）。"""
    rec.shell(
        "python -c \"import pathlib;"
        "p=pathlib.Path('src/main.c');"
        "t=p.read_text(encoding='utf-8');"
        "t=t.replace('char frame[8192];','char frame[64];');"
        "p.write_text(t,encoding='utf-8');"
        "print('patched')\""
    )


def solve_irq_priority(rec: Recorder, task: dict) -> None:
    _patch(
        rec,
        "NVIC_SetPriority(USART1_IRQn, IRQ_PRIORITY_LOW)",
        "NVIC_SetPriority(USART1_IRQn, IRQ_PRIORITY_HIGH)",
    )


def solve_rtos_stack(rec: Recorder, task: dict) -> None:
    _patch(rec, "TASK_STACK_BYTES 128", "TASK_STACK_BYTES 512")


def solve_integer_overflow(rec: Recorder, task: dict) -> None:
    _patch(rec, "static uint32_t total_len", "static uint64_t total_len")


SOLVERS = {
    "uart-baud-fix": solve_uart_baud_fix,
    "uart-clock-assumption": solve_uart_clock_assumption,
    "uart-zero-brr": solve_uart_zero_brr,
    "uart-missing-te": solve_uart_missing_te,
    "uart-no-clock": solve_uart_no_clock,
    "link-missing-symbol": solve_link_missing_symbol,
    "stack-overflow-fix": solve_stack_overflow,
    "irq-priority-inversion": solve_irq_priority,
    "rtos-task-stack": solve_rtos_stack,
    "integer-overflow-length": solve_integer_overflow,
}


def get_solver(task_id: str):
    return SOLVERS.get(task_id)
