"""
sweep_runner.py - Parameter Sweep & Benchmark Engine (console mode)
===================================================================
Runs the report's experiments and exports CSV tables + PNG plots.

Examples
--------
    python sweep_runner.py                          # baseline parameters
    python sweep_runner.py --cpio 40 --rdma-gbps 8  # custom parameters
    python sweep_runner.py --no-plots --out my_results
"""
from __future__ import annotations

import argparse
import csv
import os
from dataclasses import replace
from typing import Dict, List

from dma_model import (
    KiB, MiB, REPORT_SIZES, SimParams, break_even_cpu, break_even_time, fmt_bytes, fmt_cycles,
    fmt_rate, fmt_time, log_sizes, simulate, sensitivity, sweep_payload,
)


def write_csv(path: str, rows: List[Dict]) -> None:
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def print_table7(rows: List[Dict]) -> None:
    head = (f"{'N':>10}{'PIO cycles':>16}{'PIO time':>12}{'DMA time':>12}"
            f"{'DMA thr':>13}{'CPU saving':>12}{'Speedup':>11}")
    print(head)
    print("-" * len(head))
    for r in rows:
        print(f"{fmt_bytes(r['n_bytes']):>10}{fmt_cycles(r['cycles_pio']):>16}"
              f"{fmt_time(r['t_pio']):>12}{fmt_time(r['t_dma']):>12}"
              f"{fmt_rate(r['thr_dma']):>13}{r['cycle_savings_pct']:>11.2f}%"
              f"{r['speedup']:>10.2f}x")


def main() -> None:
    ap = argparse.ArgumentParser(description="DMA vs PIO parameter sweep")
    ap.add_argument("--fcpu-ghz", type=float, default=1.0, help="CPU clock in GHz (default 1)")
    ap.add_argument("--cpio", type=float, default=80.0, help="PIO cycles per byte (default 80)")
    ap.add_argument("--csetup", type=float, default=20_000.0, help="DMA setup cycles (default 20000)")
    ap.add_argument("--cint", type=float, default=0.0, help="Completion ISR cycles (default 0)")
    ap.add_argument("--rdma-gbps", type=float, default=5.0, help="DMA rate in GB/s (default 5)")
    ap.add_argument("--start", type=int, default=64, help="Sweep start size in bytes (default 64)")
    ap.add_argument("--stop", type=int, default=16 * MiB, help="Sweep stop size in bytes (default 16 MiB)")
    ap.add_argument("--out", default="results", help="Output folder (default: results)")
    ap.add_argument("--no-plots", action="store_true", help="Skip PNG plot generation")
    args = ap.parse_args()

    base = SimParams(f_cpu=args.fcpu_ghz * 1e9, c_pio=args.cpio, c_setup=args.csetup,
                     c_int=args.cint, r_dma=args.rdma_gbps * 1e9)
    os.makedirs(args.out, exist_ok=True)

    print("=" * 72)
    print("DMA vs PIO - parametric simulation")
    print(f"f_cpu={base.f_cpu/1e9:g} GHz | C_pio={base.c_pio:g} cyc/B | C_setup={base.c_setup:g} | "
          f"C_int={base.c_int:g} | R_dma={base.r_dma/1e9:g} GB/s")
    print("=" * 72)

    # 1) 1 MiB benchmark (Section 8.2)
    m = simulate(replace(base, n_bytes=MiB))
    print("\n[1] 1 MiB benchmark")
    print(f"  PIO : {fmt_cycles(m['cycles_pio'])} cycles, {fmt_time(m['t_pio'])}, {fmt_rate(m['thr_pio'])}")
    print(f"  DMA : {fmt_time(m['t_dma'])}, {fmt_rate(m['thr_dma'])} ({m['raw_bus_pct']:.2f}% of raw bus)")
    print(f"  Speedup {m['speedup']:.2f}x | CPU cycle reduction {m['cycle_savings_pct']:.3f}%")

    # 2) Break-even (Section 9.3)
    n_cpu = break_even_cpu(base)
    n_time = break_even_time(base)
    print("\n[2] Break-even payload")
    print(f"  CPU-effort : {n_cpu:.2f} bytes")
    print(f"  Wall-clock : {n_time:.2f} bytes" if n_time else "  Wall-clock : none (PIO never slower than bus)")

    # 3) Table 7 style sweep
    t7 = sweep_payload(base, REPORT_SIZES)
    print("\n[3] Multi-scale sweep (report Table 7 sizes)")
    print_table7(t7)
    write_csv(os.path.join(args.out, "table7_report_sizes.csv"), t7)

    # 4) Full log sweep (Section 6.4)
    sizes = log_sizes(args.start, args.stop)
    sweep = sweep_payload(base, sizes)
    write_csv(os.path.join(args.out, "payload_sweep.csv"), sweep)

    # 5) Sensitivity (Table 8)
    sens = sensitivity(base, 64 * KiB)
    print("\n[4] Sensitivity at 64 KiB (report Table 8)")
    for r in sens:
        print(f"  {r['scenario']:<26} PIO {fmt_time(r['t_pio']):>10}  DMA {fmt_time(r['t_dma']):>10}  "
              f"{fmt_rate(r['thr_dma']):>10}  {r['speedup']:>8.2f}x")
    write_csv(os.path.join(args.out, "table8_sensitivity.csv"), sens)

    # 6) Plots
    if not args.no_plots:
        try:
            import plots
            figs = {
                "latency.png": plots.plot_latency(sweep, n_time),
                "throughput.png": plots.plot_throughput(sweep, base.r_dma),
                "cpu_cycles.png": plots.plot_cpu_cycles(sweep),
                "speedup.png": plots.plot_speedup(sweep),
                "amortization.png": plots.plot_amortization(sweep),
            }
            for name, fig in figs.items():
                fig.savefig(os.path.join(args.out, name))
            print(f"\n[5] Saved {len(figs)} plots")
        except ImportError:
            print("\n[5] matplotlib not installed - skipping plots (pip install matplotlib)")

    print(f"\nResults written to: {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
