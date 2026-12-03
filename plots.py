"""
plots.py - Matplotlib figure builders shared by sweep_runner.py and app.py.
Uses matplotlib.figure.Figure directly (no pyplot), so it works headless
and inside Streamlit.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from matplotlib.figure import Figure

from dma_model import fmt_bytes


def _base(title: str, xlabel: str, ylabel: str):
    fig = Figure(figsize=(7.2, 4.3), dpi=110)
    ax = fig.subplots()
    ax.set_title(title, fontsize=11, fontweight="bold")
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(True, which="both", alpha=0.3)
    return fig, ax


def _xticks(ax, rows: List[Dict]) -> None:
    sizes = [r["n_bytes"] for r in rows]
    step = max(1, len(sizes) // 8)
    ax.set_xticks(sizes[::step])
    ax.set_xticklabels([fmt_bytes(s) for s in sizes[::step]], rotation=30, ha="right", fontsize=8)
    ax.minorticks_off()


def _mark_break_even(ax, n_be: Optional[float]) -> None:
    if n_be:
        ax.axvline(n_be, color="gray", linestyle="--", linewidth=1)
        ax.annotate(f"break-even ~{n_be:.0f} B", (n_be, 1), xycoords=("data", "axes fraction"),
                    xytext=(4, -14), textcoords="offset points", fontsize=8, color="gray")


def plot_latency(rows: List[Dict], n_be: Optional[float] = None) -> Figure:
    fig, ax = _base("Transfer latency: PIO vs DMA", "Payload size N", "Elapsed time (s)")
    x = [r["n_bytes"] for r in rows]
    ax.loglog(x, [r["t_pio"] for r in rows], "o-", label="PIO", color="#c0392b")
    ax.loglog(x, [r["t_dma"] for r in rows], "s-", label="DMA", color="#1f3a8a")
    _mark_break_even(ax, n_be)
    _xticks(ax, rows)
    ax.legend()
    fig.tight_layout()
    return fig


def plot_throughput(rows: List[Dict], r_dma: float) -> Figure:
    fig, ax = _base("Effective throughput", "Payload size N", "Throughput (bytes/s)")
    x = [r["n_bytes"] for r in rows]
    ax.loglog(x, [r["thr_pio"] for r in rows], "o-", label="PIO", color="#c0392b")
    ax.loglog(x, [r["thr_dma"] for r in rows], "s-", label="DMA", color="#1f3a8a")
    ax.axhline(r_dma, color="green", linestyle=":", label="Raw DMA bus rate $R_{dma}$")
    _xticks(ax, rows)
    ax.legend()
    fig.tight_layout()
    return fig


def plot_cpu_cycles(rows: List[Dict]) -> Figure:
    fig, ax = _base("CPU involvement: O(N) vs O(1)", "Payload size N", "CPU cycles")
    x = [r["n_bytes"] for r in rows]
    ax.loglog(x, [r["cycles_pio"] for r in rows], "o-", label="PIO  (N x C_pio)", color="#c0392b")
    ax.loglog(x, [r["cycles_dma_cpu"] for r in rows], "s-", label="DMA  (C_setup + C_int)", color="#1f3a8a")
    _xticks(ax, rows)
    ax.legend()
    fig.tight_layout()
    return fig


def plot_speedup(rows: List[Dict]) -> Figure:
    fig, ax = _base("Wall-clock speedup of DMA over PIO", "Payload size N", "Speedup (x)")
    x = [r["n_bytes"] for r in rows]
    ax.loglog(x, [r["speedup"] for r in rows], "d-", color="#1f3a8a")
    ax.axhline(1.0, color="gray", linestyle="--", linewidth=1)
    _xticks(ax, rows)
    fig.tight_layout()
    return fig


def plot_amortization(rows: List[Dict]) -> Figure:
    fig, ax = _base("Amortization efficiency (bus time / total DMA time)", "Payload size N", "Bus utilisation (%)")
    x = [r["n_bytes"] for r in rows]
    ax.semilogx(x, [r["bus_util_pct"] for r in rows], "o-", color="#1f3a8a")
    ax.set_ylim(0, 105)
    _xticks(ax, rows)
    fig.tight_layout()
    return fig
