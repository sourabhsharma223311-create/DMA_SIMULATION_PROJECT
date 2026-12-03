"""Unit tests: verify the model reproduces the numbers printed in the report.
Run from the project root:  python -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dma_controller_sim import BusParams, DMAController, MODES  # noqa: E402
from dma_model import (  # noqa: E402
    MiB, SimParams, break_even_cpu, break_even_time, log_sizes, sensitivity, simulate,
)


class TestBenchmark1MiB(unittest.TestCase):
    def setUp(self):
        self.m = simulate(SimParams())

    def test_pio(self):
        self.assertEqual(self.m["cycles_pio"], 83_886_080)
        self.assertAlmostEqual(self.m["t_pio"], 0.08388608, places=8)
        self.assertAlmostEqual(self.m["thr_pio"], 12_500_000, places=0)

    def test_dma(self):
        self.assertAlmostEqual(self.m["t_setup"], 20e-6, places=12)
        self.assertAlmostEqual(self.m["t_bus"] * 1e6, 209.7152, places=3)
        self.assertAlmostEqual(self.m["t_dma"] * 1e6, 229.7152, places=3)
        self.assertAlmostEqual(self.m["thr_dma"] / 1e9, 4.565, places=3)

    def test_ratios(self):
        self.assertAlmostEqual(self.m["speedup"], 365.17, places=2)
        self.assertAlmostEqual(self.m["cycle_savings_pct"], 99.976, places=3)
        self.assertAlmostEqual(self.m["raw_bus_pct"], 91.29, places=2)


class TestBreakEven(unittest.TestCase):
    def test_baseline(self):
        p = SimParams()
        self.assertAlmostEqual(break_even_cpu(p), 250.0)
        self.assertAlmostEqual(break_even_time(p), 250.63, places=2)

    def test_with_interrupt(self):
        self.assertAlmostEqual(break_even_cpu(SimParams(c_int=5000)), 312.5)

    def test_parity_at_break_even(self):
        self.assertAlmostEqual(simulate(SimParams(n_bytes=250))["cycle_savings_pct"], 0.0)

    def test_no_time_break_even(self):
        self.assertIsNone(break_even_time(SimParams(c_pio=0.1)))


class TestSmallAndSweep(unittest.TestCase):
    def test_64_bytes_penalty(self):
        m = simulate(SimParams(n_bytes=64))
        self.assertAlmostEqual(m["cycle_savings_pct"], -290.625, places=3)
        self.assertAlmostEqual(m["speedup"], 0.26, places=2)

    def test_1mib_with_isr(self):
        m = simulate(SimParams(c_int=5000))
        self.assertAlmostEqual(m["t_dma"] * 1e6, 234.7152, places=3)
        self.assertAlmostEqual(m["thr_dma"] / 1e9, 4.467, places=3)

    def test_log_sizes(self):
        s = log_sizes(64, 16 * MiB)
        self.assertEqual((s[0], s[-1]), (64, 16 * MiB))

    def test_sensitivity_table8(self):
        rows = {r["scenario"]: r for r in sensitivity(SimParams())}
        self.assertAlmostEqual(rows["Baseline Reference"]["speedup"], 158.36, places=2)
        self.assertAlmostEqual(rows["Optimized Word-Wide PIO"]["speedup"], 39.59, places=2)
        self.assertAlmostEqual(rows["Low-Overhead DMAC Setup"]["speedup"], 347.05, places=2)
        self.assertAlmostEqual(rows["High-Clock Server CPU"]["speedup"], 72.39, places=2)
        self.assertAlmostEqual(rows["Legacy Peripheral Bus"]["speedup"], 34.70, places=2)

    def test_invalid_params(self):
        for bad in ({"n_bytes": 0}, {"f_cpu": 0}, {"c_pio": -1}, {"r_dma": 0}, {"c_setup": -1}):
            with self.assertRaises(ValueError):
                SimParams(**bad)


class TestControllerSim(unittest.TestCase):
    def test_all_units_transferred(self):
        bp = BusParams(n_units=500)
        for mode in MODES:
            c = DMAController()
            r = c.run(bp, mode)
            self.assertEqual(r.dma_transfer_cycles, 500)
            self.assertEqual(c.wcr, 0)
            self.assertTrue(c.status["TC"])
            self.assertEqual(c.mar, bp.base_address + 500 * bp.unit_bytes)

    def test_mode_characteristics(self):
        bp = BusParams(n_units=1000, cpu_bus_demand=0.3)
        burst, steal, transp = (DMAController().run(bp, m) for m in MODES)
        self.assertLess(burst.total_cycles, transp.total_cycles)
        self.assertLess(transp.total_cycles, steal.total_cycles)
        self.assertEqual(transp.cpu_stall_cycles, 0)
        self.assertGreater(burst.cpu_stall_cycles, 0)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            BusParams(cpu_bus_demand=1.0)
        with self.assertRaises(ValueError):
            DMAController().run(BusParams(), "bogus")


if __name__ == "__main__":
    unittest.main()
