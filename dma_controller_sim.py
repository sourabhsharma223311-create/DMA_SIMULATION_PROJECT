"""
dma_controller_sim.py - Cycle-level DMA Controller Simulator
============================================================
Implements the architectural extensions described in report Sections 4-5
and the "Future Enhancement Roadmap" (11.2): a bus-cycle simulation of a
single-channel DMA controller (DMAC) with internal registers (MAR, WCR,
Control, Status) running the five-stage lifecycle of Table 4 in one of the
three transfer modes of Table 5:

    * burst            - hold the bus until the whole block is moved
    * cycle_stealing   - steal one bus cycle per unit, then release
    * transparent      - transfer only in cycles the CPU is NOT using the bus

Simplifications (documented on purpose):
  * One bus cycle moves one data unit (single-hop I/O -> memory transfer).
  * The CPU "wants" the bus in each cycle with probability `cpu_bus_demand`.
  * Arbitration (HRQ/HLDA handshake) costs `arb_cycles` bus cycles.
  * The peripheral always has data ready (DREQ always asserted).

Run directly for a demo:   python dma_controller_sim.py
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List

MODES = ("burst", "cycle_stealing", "transparent")


@dataclass
class BusParams:
    n_units: int = 1024          # words/bytes to transfer (initial WCR)
    unit_bytes: int = 4          # width of one unit (MAR increment)
    base_address: int = 0x1000   # initial MAR
    arb_cycles: int = 2          # HRQ -> HLDA handshake cost (bus cycles)
    cpu_bus_demand: float = 0.30 # P(CPU wants the bus in a given cycle)
    seed: int = 42

    def __post_init__(self) -> None:
        if self.n_units <= 0:
            raise ValueError("n_units must be > 0")
        if self.arb_cycles < 0:
            raise ValueError("arb_cycles must be >= 0")
        if not 0.0 <= self.cpu_bus_demand < 1.0:
            raise ValueError("cpu_bus_demand must be in [0, 1)")


@dataclass
class Event:
    cycle: int
    stage: str
    message: str
    mar: int
    wcr: int


@dataclass
class SimResult:
    mode: str
    total_cycles: int
    dma_transfer_cycles: int
    arbitration_cycles: int
    cpu_stall_cycles: int
    cpu_served_cycles: int
    log: List[Event] = field(default_factory=list)

    @property
    def cpu_stall_pct(self) -> float:
        return self.cpu_stall_cycles / self.total_cycles * 100.0

    @property
    def dma_utilization_pct(self) -> float:
        return self.dma_transfer_cycles / self.total_cycles * 100.0

    @property
    def units_per_cycle(self) -> float:
        return self.dma_transfer_cycles / self.total_cycles

    def as_dict(self) -> Dict[str, float]:
        return {
            "mode": self.mode,
            "total_cycles": self.total_cycles,
            "dma_transfer_cycles": self.dma_transfer_cycles,
            "arbitration_cycles": self.arbitration_cycles,
            "cpu_stall_cycles": self.cpu_stall_cycles,
            "cpu_served_cycles": self.cpu_served_cycles,
            "cpu_stall_pct": round(self.cpu_stall_pct, 2),
            "dma_utilization_pct": round(self.dma_utilization_pct, 2),
            "units_per_cycle": round(self.units_per_cycle, 4),
        }


class DMAController:
    """Single-channel DMA controller with the four registers of Section 4.2."""

    def __init__(self) -> None:
        self.mar = 0                       # Memory Address Register
        self.wcr = 0                       # Word Count Register
        self.control = {"direction": "io_to_mem", "mode": "burst", "unit_bytes": 4}
        self.status = {"TC": False, "busy": False, "error": False}
        self.log: List[Event] = []
        self.cycle = 0

    # -- helpers -----------------------------------------------------------
    def _log(self, stage: str, message: str) -> None:
        self.log.append(Event(self.cycle, stage, message, self.mar, self.wcr))

    def _transfer_unit(self) -> None:
        """Stage 03 + 04: move one unit, then update MAR / WCR in hardware."""
        self.mar += self.control["unit_bytes"]
        self.wcr -= 1
        if self.wcr == 0:
            self.status["TC"] = True       # terminal count comparator fires

    # -- lifecycle ---------------------------------------------------------
    def program(self, bp: BusParams, mode: str) -> None:
        """Stage 01 - CPU setup (writes MAR, WCR, control register)."""
        self.mar, self.wcr = bp.base_address, bp.n_units
        self.control.update(mode=mode, unit_bytes=bp.unit_bytes)
        self.status.update(TC=False, busy=True, error=False)
        self.cycle = 0
        self.log = []
        self._log("01 CPU Setup", f"CPU programs MAR=0x{self.mar:X}, WCR={self.wcr}, mode={mode}")

    def run(self, bp: BusParams, mode: str) -> SimResult:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        rng = random.Random(bp.seed)
        self.program(bp, mode)

        stall = served = arb_total = dma_cycles = arb_count = 0

        def cpu_wants() -> bool:
            return rng.random() < bp.cpu_bus_demand

        def arbitrate() -> None:
            """Stage 02 - DREQ -> HRQ -> (CPU finishes cycle) -> HLDA."""
            nonlocal stall, arb_total, arb_count
            arb_count += 1
            if arb_count <= 2:                     # keep the trace short
                self._log("02 Arbitration", "DREQ asserted -> HRQ raised; CPU floats bus, HLDA granted")
            for _ in range(bp.arb_cycles):
                self.cycle += 1
                arb_total += 1
                if cpu_wants():
                    stall += 1

        if mode == "burst":
            arbitrate()
            while self.wcr > 0:
                if dma_cycles < 2 or self.wcr == 1:
                    self._log("03/04 Transfer", "DACK + IOR/MEMW; MAR++, WCR--")
                self.cycle += 1
                dma_cycles += 1
                self._transfer_unit()
                if cpu_wants():
                    stall += 1                     # CPU needed the bus but DMAC holds it

        elif mode == "cycle_stealing":
            while self.wcr > 0:
                arbitrate()                        # re-request the bus for every unit
                if dma_cycles < 2 or self.wcr == 1:
                    self._log("03/04 Transfer", "steal 1 cycle; MAR++, WCR--; release bus")
                self.cycle += 1
                dma_cycles += 1
                self._transfer_unit()
                if cpu_wants():
                    stall += 1                     # CPU blocked during the stolen cycle
                # bus returned to CPU for one cycle
                self.cycle += 1
                if cpu_wants():
                    served += 1

        else:  # transparent
            self._log("02 Arbitration", "Transparent: DMAC snoops bus-idle windows (no HRQ needed)")
            while self.wcr > 0:
                self.cycle += 1
                if cpu_wants():
                    served += 1                    # CPU keeps the bus; DMAC waits
                else:
                    dma_cycles += 1
                    if dma_cycles <= 2 or self.wcr == 1:
                        self._log("03/04 Transfer", "idle window used; MAR++, WCR--")
                    self._transfer_unit()

        # Stage 05 - completion
        self.status["busy"] = False
        self._log("05 Completion", "WCR=0 (TC) -> HRQ de-asserted, bus returned, INTR raised")

        return SimResult(
            mode=mode,
            total_cycles=self.cycle,
            dma_transfer_cycles=dma_cycles,
            arbitration_cycles=arb_total,
            cpu_stall_cycles=stall,
            cpu_served_cycles=served,
            log=list(self.log),
        )


def compare_modes(bp: BusParams) -> List[SimResult]:
    """Run all three transfer modes with identical parameters."""
    return [DMAController().run(bp, m) for m in MODES]


def _demo() -> None:
    bp = BusParams()
    print(f"DMA transfer modes: {bp.n_units} units, arbitration={bp.arb_cycles} cycles, "
          f"CPU bus demand={bp.cpu_bus_demand:.0%}\n")
    header = f"{'mode':<16}{'total':>8}{'dma':>8}{'arb':>8}{'cpu stall':>11}{'stall %':>9}"
    print(header)
    print("-" * len(header))
    for r in compare_modes(bp):
        print(f"{r.mode:<16}{r.total_cycles:>8}{r.dma_transfer_cycles:>8}"
              f"{r.arbitration_cycles:>8}{r.cpu_stall_cycles:>11}{r.cpu_stall_pct:>8.1f}%")
    print("\nBurst-mode lifecycle trace:")
    for e in compare_modes(bp)[0].log:
        print(f"  cycle {e.cycle:>5} | {e.stage:<14} | MAR=0x{e.mar:04X} WCR={e.wcr:<5} | {e.message}")


if __name__ == "__main__":
    _demo()
