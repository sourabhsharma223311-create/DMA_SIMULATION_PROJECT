# DMA Simulation & Performance Analysis

COA project (Uttaranchal Institute of Technology): a parameter-driven simulation comparing
**Programmed I/O (PIO)** with **Direct Memory Access (DMA)**, based on the project report.

## Files
| File | Purpose |
|---|---|
| `dma_model.py` | Analytical model: PIO/DMA equations, speedup, break-even, sweeps, sensitivity (Sections 6-9) |
| `dma_controller_sim.py` | Cycle-level DMA controller (MAR/WCR/Control/Status registers, 5-stage lifecycle) in Burst, Cycle-Stealing and Transparent modes (Sections 4-5, roadmap 11.2) |
| `sweep_runner.py` | Console benchmark + parameter sweeps; exports CSV tables and PNG plots |
| `plots.py` | Matplotlib figure builders |
| `app.py` | Streamlit interactive dashboard with sliders and live charts |
| `tests/test_dma_model.py` | Unit tests checking the numbers printed in the report |

## Setup (VS Code)
1. Open this folder in VS Code (`File > Open Folder`).
2. Open a terminal (`Ctrl + ~`) and create a virtual environment:
   ```
   python -m venv .venv
   .venv\Scripts\activate        # Windows
   source .venv/bin/activate     # macOS / Linux
   pip install -r requirements.txt
   ```
3. Pick the `.venv` interpreter (`Ctrl+Shift+P` > *Python: Select Interpreter*).

## Run
```
python dma_model.py                 # 1 MiB benchmark from Section 8.2
python sweep_runner.py              # all tables + plots -> ./results
python sweep_runner.py --cpio 40 --rdma-gbps 8 --csetup 5000
python dma_controller_sim.py        # Burst vs Cycle Stealing vs Transparent
streamlit run app.py                # interactive dashboard (opens in browser)
python -m unittest discover -s tests -v
```
Ready-made run/debug entries are in `.vscode/launch.json` (Run and Debug panel).

## Expected baseline output (1 MiB, 1 GHz, 80 cyc/B, 20k setup, 5 GB/s)
PIO 83.89 ms, 12.50 MB/s | DMA 229.72 us, 4.565 GB/s | speedup 365.17x |
CPU cycle reduction 99.976% | break-even 250 bytes.

## Notes
* Values are an illustrative analytical model, not hardware measurements.
* `cpu_stall` metrics in the cycle simulator are a simplified probabilistic CPU-bus-demand model.
