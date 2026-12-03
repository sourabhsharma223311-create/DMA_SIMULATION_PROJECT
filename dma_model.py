"""
dma_model.py - Analytical Model Module
======================================
Pure, stateless functions implementing the PIO vs. DMA model from the
project report (Sections 6-9).  No UI or plotting dependencies.

Symbols
-------
N        payload size (bytes)
f_cpu    CPU clock frequency (Hz)
C_pio    PIO cost (CPU cycles per byte)
C_setup  DMA setup cost (CPU cycles)
C_int    DMA completion-interrupt cost (CPU cycles)
R_dma    effective DMA bus rate (bytes / second)

Run this file directly to print the 1 MiB benchmark of Section 8.2:
    python dma_model.py
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence

KiB = 1024
MiB = 1024 * 1024

# --------------------------------------------------------------------------
# Parameters
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SimParams:
    """Input parameters of the simulation (defaults = report baseline, Sec. 8.1)."""

    n_bytes: int = MiB          # N
    f_cpu: float = 1e9          # Hz  (1 GHz -> 1 cycle = 1 ns)
    c_pio: float = 80.0         # cycles / byte
    c_setup: float = 20_000.0   # cycles
    c_int: float = 0.0          # cycles (baseline ignores ISR cost; Sec. 8.5 adds it)
    r_dma: float = 5e9          # bytes / second (5 GB/s)

    def __post_init__(self) -> None:
        # Step 1 of Algorithm 1: validate input domain
        if self.n_bytes <= 0:
            raise ValueError("n_bytes must be > 0")
        if self.f_cpu <= 0:
            raise ValueError("f_cpu must be > 0")
        if self.c_pio <= 0:
            raise ValueError("c_pio must be > 0")
        if self.r_dma <= 0:
            raise ValueError("r_dma must be > 0")
        if self.c_setup < 0 or self.c_int < 0:
            raise ValueError("c_setup and c_int must be >= 0")


# --------------------------------------------------------------------------
# Core equations (Section 7.2)
# --------------------------------------------------------------------------


def pio_cycles(p: SimParams) -> float:
    """Cycles_pio = N x C_pio"""
    return p.n_bytes * p.c_pio


def pio_time(p: SimParams) -> float:
    """T_pio = Cycles_pio / f_cpu  (CPU is 100 % busy for this whole time)"""
    return pio_cycles(p) / p.f_cpu


def pio_throughput(p: SimParams) -> float:
    """Theta_pio = N / T_pio = f_cpu / C_pio  (independent of N)"""
    return p.n_bytes / pio_time(p)


def dma_cpu_cycles(p: SimParams) -> float:
    """Cycles_dma_cpu = C_setup + C_int  (O(1) in N)"""
    return p.c_setup + p.c_int


def dma_times(p: SimParams) -> Dict[str, float]:
    """Return T_setup, T_bus, T_int and T_dma_elapsed (seconds)."""
    t_setup = p.c_setup / p.f_cpu
    t_int = p.c_int / p.f_cpu
    t_bus = p.n_bytes / p.r_dma
    return {
        "t_setup": t_setup,
        "t_bus": t_bus,
        "t_int": t_int,
        "t_dma": t_setup + t_bus + t_int,
    }


def simulate(p: SimParams) -> Dict[str, float]:
    """Algorithm 1 - Parametric PIO vs. DMA Simulation Kernel.

    Returns a flat metrics dictionary suitable for tables and plotting.
    """
    c_pio_total = pio_cycles(p)
    t_pio = c_pio_total / p.f_cpu
    thr_pio = p.n_bytes / t_pio

    c_dma = dma_cpu_cycles(p)
    t = dma_times(p)
    thr_dma = p.n_bytes / t["t_dma"]

    speedup = t_pio / t["t_dma"]
    cycle_savings_pct = (c_pio_total - c_dma) / c_pio_total * 100.0
    cycle_ratio = c_pio_total / c_dma if c_dma > 0 else float("inf")
    bus_util_pct = t["t_bus"] / t["t_dma"] * 100.0   # amortization efficiency x 100

    return {
        "n_bytes": p.n_bytes,
        # PIO
        "cycles_pio": c_pio_total,
        "t_pio": t_pio,
        "thr_pio": thr_pio,
        # DMA
        "cycles_dma_cpu": c_dma,
        "t_dma_cpu": c_dma / p.f_cpu,
        "t_setup": t["t_setup"],
        "t_bus": t["t_bus"],
        "t_int": t["t_int"],
        "t_dma": t["t_dma"],
        "thr_dma": thr_dma,
        # comparisons
        "speedup": speedup,
        "cycle_savings_pct": cycle_savings_pct,
        "cycle_ratio": cycle_ratio,
        "bus_util_pct": bus_util_pct,                 # eta_amort x 100
        "offload_efficiency": cycle_savings_pct / 100.0,  # eta_offload (fraction)
        "raw_bus_pct": thr_dma / p.r_dma * 100.0,     # % of raw interconnect achieved
    }


# --------------------------------------------------------------------------
# Break-even analysis (Section 9.3)
# --------------------------------------------------------------------------


def break_even_cpu(p: SimParams) -> float:
    """N where PIO CPU cycles == DMA CPU cycles:  (C_setup + C_int) / C_pio."""
    return (p.c_setup + p.c_int) / p.c_pio


def break_even_time(p: SimParams) -> Optional[float]:
    """N where T_pio == T_dma:  (C_setup + C_int) / (C_pio - f_cpu / R_dma).

    Returns None when C_pio <= f_cpu / R_dma (PIO is never slower than the bus).
    """
    denom = p.c_pio - p.f_cpu / p.r_dma
    if denom <= 0:
        return None
    return (p.c_setup + p.c_int) / denom


# --------------------------------------------------------------------------
# Sweeps and sensitivity (Sections 6.4, 8.3, 8.4)
# --------------------------------------------------------------------------

#: Block sizes used in report Table 7
REPORT_SIZES: List[int] = [
    64, 250, 1 * KiB, 4 * KiB, 16 * KiB, 64 * KiB, 256 * KiB, 512 * KiB, 1 * MiB, 4 * MiB,
]


def log_sizes(start: int = 64, stop: int = 16 * MiB) -> List[int]:
    """Powers-of-two payload vector from `start` up to `stop` (inclusive)."""
    if start <= 0 or stop < start:
        raise ValueError("need 0 < start <= stop")
    sizes, n = [], start
    while n <= stop:
        sizes.append(n)
        n *= 2
    return sizes


def sweep_payload(base: SimParams, sizes: Sequence[int]) -> List[Dict[str, float]]:
    """Run the kernel across a list of payload sizes."""
    return [simulate(replace(base, n_bytes=int(n))) for n in sizes]


#: Report Table 8 scenarios: (name, description, overrides)
SCENARIOS = [
    ("Baseline Reference", "1 GHz, 80 cyc/B, 20k setup, 5 GB/s", {}),
    ("Optimized Word-Wide PIO", "C_pio = 20 cycles/B", {"c_pio": 20.0}),
    ("Low-Overhead DMAC Setup", "C_setup = 2,000 cycles", {"c_setup": 2_000.0}),
    ("High-Clock Server CPU", "f_cpu = 4.0 GHz", {"f_cpu": 4e9}),
    ("Legacy Peripheral Bus", "R_dma = 500 MB/s", {"r_dma": 500e6}),
    ("Ultra-Fast PCIe Gen5 Link", "R_dma = 32 GB/s", {"r_dma": 32e9}),
]


def sensitivity(base: SimParams, n_bytes: int = 64 * KiB, scenarios=SCENARIOS) -> List[Dict]:
    """Table 8 style sensitivity matrix at a fixed payload size."""
    rows = []
    for name, desc, overrides in scenarios:
        m = simulate(replace(base, n_bytes=n_bytes, **overrides))
        rows.append({
            "scenario": name,
            "modified": desc,
            "t_pio": m["t_pio"],
            "t_dma": m["t_dma"],
            "thr_dma": m["thr_dma"],
            "speedup": m["speedup"],
            "setup_share_pct": m["t_setup"] / m["t_dma"] * 100.0,
        })
    return rows


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------


def fmt_time(seconds: float) -> str:
    if seconds >= 1:
        return f"{seconds:.3f} s"
    if seconds >= 1e-3:
        return f"{seconds * 1e3:.2f} ms"
    if seconds >= 1e-6:
        return f"{seconds * 1e6:.2f} us"
    return f"{seconds * 1e9:.2f} ns"


def fmt_rate(bytes_per_s: float) -> str:
    if bytes_per_s >= 1e9:
        return f"{bytes_per_s / 1e9:.2f} GB/s"
    if bytes_per_s >= 1e6:
        return f"{bytes_per_s / 1e6:.2f} MB/s"
    if bytes_per_s >= 1e3:
        return f"{bytes_per_s / 1e3:.2f} KB/s"
    return f"{bytes_per_s:.2f} B/s"


def fmt_bytes(n: int) -> str:
    n = int(n)
    if n >= MiB and n % MiB == 0:
        return f"{n // MiB} MiB"
    if n >= KiB and n % KiB == 0:
        return f"{n // KiB} KiB"
    return f"{n} B"


def fmt_cycles(c: float) -> str:
    return f"{c:,.0f}"


# --------------------------------------------------------------------------
# Demo
# --------------------------------------------------------------------------


def _demo() -> None:
    p = SimParams()
    m = simulate(p)
    print("=== 1 MiB benchmark (report Section 8.2) ===")
    print(f"PIO cycles          : {fmt_cycles(m['cycles_pio'])}")
    print(f"PIO time            : {fmt_time(m['t_pio'])}  (CPU 100% busy)")
    print(f"PIO throughput      : {fmt_rate(m['thr_pio'])}")
    print(f"DMA setup time      : {fmt_time(m['t_setup'])}")
    print(f"DMA bus time        : {fmt_time(m['t_bus'])}")
    print(f"DMA total time      : {fmt_time(m['t_dma'])}")
    print(f"DMA throughput      : {fmt_rate(m['thr_dma'])}  ({m['raw_bus_pct']:.2f}% of raw bus)")
    print(f"Wall-clock speedup  : {m['speedup']:.2f}x")
    print(f"CPU cycle reduction : {m['cycle_savings_pct']:.3f}%")
    print(f"Break-even (CPU)    : {break_even_cpu(p):.2f} bytes")
    bt = break_even_time(p)
    print(f"Break-even (time)   : {bt:.2f} bytes" if bt else "Break-even (time)   : n/a")


if __name__ == "__main__":
    _demo()
