"""
app.py - Interactive Visualization Front-End (Streamlit)
========================================================
Run with:   streamlit run app.py
"""
from __future__ import annotations

from dataclasses import replace

import pandas as pd
import streamlit as st

import plots
from dma_controller_sim import BusParams, MODES, DMAController
from dma_model import (
    KiB, MiB, REPORT_SIZES, SimParams, break_even_cpu, break_even_time, fmt_bytes, fmt_cycles,
    fmt_rate, fmt_time, log_sizes, sensitivity, simulate, sweep_payload,
)

st.set_page_config(page_title="DMA Simulation & Performance Analysis", page_icon="💾", layout="wide")
st.title("💾 DMA Simulation & Performance Analysis")
st.caption("Programmed I/O vs Direct Memory Access - COA project, Uttaranchal Institute of Technology")

# ----------------------------------------------------------------- sidebar
st.sidebar.header("Architectural parameters")
sizes = sorted(set(log_sizes(64, 16 * MiB) + REPORT_SIZES))
n_bytes = st.sidebar.select_slider("Payload size N", options=sizes, value=MiB, format_func=fmt_bytes)
f_ghz = st.sidebar.number_input("CPU clock f_cpu (GHz)", 0.01, 10.0, 1.0, 0.1)
c_pio = st.sidebar.number_input("PIO cost C_pio (cycles/byte)", 0.1, 1000.0, 80.0, 1.0)
c_setup = st.sidebar.number_input("DMA setup C_setup (cycles)", 0.0, 1_000_000.0, 20_000.0, 500.0)
c_int = st.sidebar.number_input("Completion ISR C_int (cycles)", 0.0, 100_000.0, 0.0, 500.0)
r_gbps = st.sidebar.number_input("DMA bus rate R_dma (GB/s)", 0.01, 128.0, 5.0, 0.5)
st.sidebar.caption("Defaults = report baseline (1 MiB, 1 GHz, 80 cyc/B, 20k setup, 5 GB/s). Refresh the page to reset.")

params = SimParams(n_bytes=int(n_bytes), f_cpu=f_ghz * 1e9, c_pio=c_pio,
                   c_setup=c_setup, c_int=c_int, r_dma=r_gbps * 1e9)
m = simulate(params)
sweep_sizes = log_sizes(64, 16 * MiB)
sweep = sweep_payload(params, sweep_sizes)
n_cpu_be = break_even_cpu(params)
n_time_be = break_even_time(params)

tabs = st.tabs(["Single transfer", "Payload sweep", "Break-even", "Sensitivity",
                "Transfer modes (cycle sim)", "Report tables", "About"])

# ---------------------------------------------------------- single transfer
with tabs[0]:
    st.subheader(f"Transfer of {fmt_bytes(params.n_bytes)}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("PIO time", fmt_time(m["t_pio"]))
    c2.metric("DMA time", fmt_time(m["t_dma"]))
    c3.metric("Speedup", f"{m['speedup']:.2f}x")
    c4.metric("CPU cycle savings", f"{m['cycle_savings_pct']:.3f}%")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("PIO throughput", fmt_rate(m["thr_pio"]))
    c2.metric("DMA throughput", fmt_rate(m["thr_dma"]))
    c3.metric("PIO CPU cycles", fmt_cycles(m["cycles_pio"]))
    c4.metric("DMA CPU cycles", fmt_cycles(m["cycles_dma_cpu"]))

    left, right = st.columns(2)
    with left:
        st.markdown("**DMA time breakdown**")
        st.bar_chart(pd.DataFrame({"seconds": [m["t_setup"], m["t_bus"], m["t_int"]]},
                                  index=["T_setup", "T_bus", "T_interrupt"]))
    with right:
        st.markdown("**Derived values**")
        st.table(pd.DataFrame({
            "Metric": ["Amortization efficiency (bus time / DMA time)", "% of raw bus rate achieved",
                       "Offload efficiency (CPU cycles saved)", "PIO CPU busy time", "DMA CPU busy time"],
            "Value": [f"{m['bus_util_pct']:.2f}%", f"{m['raw_bus_pct']:.2f}%",
                      f"{m['offload_efficiency']:.5f}", fmt_time(m["t_pio"]), fmt_time(m["t_dma_cpu"])],
        }))
    if params.n_bytes < n_cpu_be:
        st.warning("Below the CPU break-even size: PIO needs fewer CPU cycles than programming the DMA controller.")
    else:
        st.success("Above the CPU break-even size: DMA saves CPU cycles.")

# ------------------------------------------------------------- payload sweep
with tabs[1]:
    st.subheader("Payload sweep (64 B - 16 MiB)")
    a, b = st.columns(2)
    a.pyplot(plots.plot_latency(sweep, n_time_be))
    b.pyplot(plots.plot_throughput(sweep, params.r_dma))
    a.pyplot(plots.plot_cpu_cycles(sweep))
    b.pyplot(plots.plot_speedup(sweep))
    a.pyplot(plots.plot_amortization(sweep))
    df = pd.DataFrame(sweep)
    df.insert(0, "N", [fmt_bytes(s) for s in sweep_sizes])
    with st.expander("Raw sweep data"):
        st.dataframe(df, use_container_width=True)
    st.download_button("Download sweep CSV", df.to_csv(index=False), "payload_sweep.csv", "text/csv")

# ---------------------------------------------------------------- break-even
with tabs[2]:
    st.subheader("Amortization break-even analysis")
    st.latex(r"N_{CPU} = \frac{C_{setup}+C_{int}}{C_{pio}}")
    st.latex(r"N_{time} = \frac{C_{setup}+C_{int}}{C_{pio}-f_{cpu}/R_{dma}}")
    c1, c2 = st.columns(2)
    c1.metric("CPU-effort break-even", f"{n_cpu_be:.2f} bytes")
    c2.metric("Wall-clock break-even", f"{n_time_be:.2f} bytes" if n_time_be else "n/a")
    st.caption("Below these sizes Programmed I/O is cheaper; above them DMA wins.")

# --------------------------------------------------------------- sensitivity
with tabs[3]:
    st.subheader("Sensitivity analysis (report Table 8)")
    sens_n = st.select_slider("Payload for sensitivity matrix", options=sizes, value=64 * KiB, format_func=fmt_bytes)
    rows = sensitivity(params, int(sens_n))
    st.dataframe(pd.DataFrame([{
        "Scenario": r["scenario"], "Modified parameter": r["modified"],
        "PIO time": fmt_time(r["t_pio"]), "DMA time": fmt_time(r["t_dma"]),
        "DMA throughput": fmt_rate(r["thr_dma"]), "Speedup": f"{r['speedup']:.2f}x",
        "Setup share of DMA time": f"{r['setup_share_pct']:.1f}%",
    } for r in rows]), use_container_width=True)
    st.info("On very fast buses the fixed setup cost dominates: optimise C_setup before widening the bus.")

# ------------------------------------------------------- cycle-level modes
with tabs[4]:
    st.subheader("Cycle-level DMA controller: Burst vs Cycle Stealing vs Transparent")
    c1, c2, c3, c4 = st.columns(4)
    units = c1.number_input("Units to transfer (WCR)", 16, 100_000, 1024, 16)
    arb = c2.number_input("Arbitration cycles", 0, 20, 2)
    demand = c3.slider("CPU bus demand", 0.0, 0.95, 0.30, 0.05)
    seed = c4.number_input("Random seed", 0, 10_000, 42)
    bp = BusParams(n_units=int(units), arb_cycles=int(arb), cpu_bus_demand=float(demand), seed=int(seed))
    results = [DMAController().run(bp, mode) for mode in MODES]
    st.dataframe(pd.DataFrame([r.as_dict() for r in results]), use_container_width=True)
    st.bar_chart(pd.DataFrame({"total cycles": [r.total_cycles for r in results],
                               "CPU stall cycles": [r.cpu_stall_cycles for r in results]},
                              index=list(MODES)))
    pick = st.selectbox("Show register / lifecycle trace for mode", MODES)
    trace = next(r for r in results if r.mode == pick).log
    st.dataframe(pd.DataFrame([{
        "cycle": e.cycle, "stage": e.stage, "MAR": f"0x{e.mar:04X}", "WCR": e.wcr, "event": e.message,
    } for e in trace]), use_container_width=True)

# ------------------------------------------------------------ report tables
with tabs[5]:
    st.subheader("Table 7 - multi-scale comparison")
    t7 = sweep_payload(params, REPORT_SIZES)
    st.dataframe(pd.DataFrame([{
        "N": fmt_bytes(r["n_bytes"]), "PIO CPU cycles": fmt_cycles(r["cycles_pio"]),
        "PIO time": fmt_time(r["t_pio"]), "DMA cycles": fmt_cycles(r["cycles_dma_cpu"]),
        "DMA time": fmt_time(r["t_dma"]), "DMA throughput": fmt_rate(r["thr_dma"]),
        "CPU savings": f"{r['cycle_savings_pct']:.2f}%", "Speedup": f"{r['speedup']:.2f}x",
    } for r in t7]), use_container_width=True)

# --------------------------------------------------------------------- about
with tabs[6]:
    st.markdown("""
**Model (burst-mode DMA)**

- PIO: `Cycles = N x C_pio`, `T_pio = Cycles / f_cpu`, `Throughput = f_cpu / C_pio`
- DMA: `T_dma = (C_setup + C_int)/f_cpu + N/R_dma`, CPU cycles = `C_setup + C_int` (O(1))
- Speedup = `T_pio / T_dma`; cycle savings = `(Cycles_pio - Cycles_dma) / Cycles_pio`

All numbers are an illustrative analytical baseline, not measurements from real hardware.
""")
