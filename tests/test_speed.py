"""The tests for the fast code paths (stage 3).

    python tests/test_speed.py                 everything
    python tests/test_speed.py ClassName       one group of tests

Every path must give the same answer as Qiskit, whichever qubits the gates
act on.
"""

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
QSIM = str(ROOT / "qsim")

SEED = 20270103
TOLERANCE = 1e-5              # largest allowed |difference| of an amplitude

# Name of each path: the options that select it.
PATHS = {"scalar": ["--scalar"], "merged": []}


# ---------------------------------------------------------------- helpers

def report(text):
    """Show figures next to the test name, which unittest prints on stderr."""
    print(text, end="", file=sys.stderr, flush=True)


def setUpModule():
    global WORK
    BUILD.mkdir(exist_ok=True)
    WORK = Path(tempfile.mkdtemp(prefix="speed-", dir=BUILD))


def tearDownModule():
    shutil.rmtree(WORK)


def circuit_text(num_qubits, gates):
    lines = [f"qubits {num_qubits}"]
    lines += [" ".join(map(str, gate)) for gate in gates]
    return "\n".join(lines) + "\n"


def run_state(num_qubits, gates, options, qsim=QSIM):
    """Run a circuit with an output file and return the state it wrote."""
    circuit, out = WORK / "circuit.txt", WORK / "out.bin"
    circuit.write_text(circuit_text(num_qubits, gates))
    out.unlink(missing_ok=True)
    result = subprocess.run([qsim, circuit, out, *options],
                            capture_output=True, text=True)
    if result.returncode != 0 or result.stderr:
        raise AssertionError(f"exit code {result.returncode}: {result.stderr}")
    state = np.fromfile(out, dtype="<c8")
    if len(state) != 2**num_qubits:
        raise AssertionError(f"{len(state)} amplitudes for {num_qubits} qubits")
    return state


def qiskit_state(num_qubits, gates):
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Statevector

    circuit = QuantumCircuit(num_qubits)
    for name, *qubits in gates:
        getattr(circuit, name)(*qubits)
    return Statevector(circuit).data


def random_gates(rng, num_qubits, count):
    """Random gates. Half of the T gates come in runs, as in the search."""
    gates = []
    while len(gates) < count:
        name = rng.choice(["h", "t", "cx"] if num_qubits > 1 else ["h", "t"])
        qubits = rng.sample(range(num_qubits), 2 if name == "cx" else 1)
        length = rng.randint(2, 9) if name == "t" and rng.random() < 0.5 else 1
        gates += [(name, *qubits)] * length
    return gates


class PathTest(unittest.TestCase):
    def check_paths(self, num_qubits, gates, expected, worst):
        """Run every path; `worst` collects the largest difference of each."""
        for path, options in PATHS.items():
            state = run_state(num_qubits, gates, options)
            difference = np.max(np.abs(state.astype(np.complex128) - expected))
            if not difference <= TOLERANCE:       # so that NaN fails too
                self.fail(f"{path} differs from Qiskit by {difference:.3g}\n"
                          "circuit: " + "; ".join(
                              circuit_text(num_qubits, gates).split("\n")))
            worst[path] = max(worst.get(path, 0), difference)

    def report_worst(self, count, worst):
        figures = ", ".join(f"{path} {value:.2g}" for path, value in worst.items())
        report(f"\n  [{count} circuits for each path; largest difference: {figures}] ")


# ---------------------------------------------------------------- 1. every path

class EveryPath(PathTest):
    def test_200_random_circuits(self):
        rng = random.Random(SEED)
        worst, sizes = {}, set()
        for _ in range(200):
            n = rng.randint(1, 12)
            gates = random_gates(rng, n, rng.randint(1, 100))
            self.check_paths(n, gates, qiskit_state(n, gates), worst)
            sizes.add(n)
        self.assertEqual(sizes, set(range(1, 13)))
        self.report_worst(200, worst)


# ---------------------------------------------------------------- 2. every position

def preparation(num_qubits):
    """A state where every amplitude is different from zero and uneven."""
    gates = []
    for q in range(num_qubits):
        t_count = [3, 2, 1, 5, 6, 7, 1, 3][q]
        gates += [("h", q)] + [("t", q)] * t_count + [("h", q), ("t", q)]
    for q in range(num_qubits - 1):
        gates += [("cx", q, q + 1), ("t", q), ("h", q)]
    # End with an H, so that a run of T in a test starts from nothing.
    return gates + [("t", 0), ("h", 0)]


class EveryPosition(PathTest):
    def check_all(self, make_tests):
        worst, count = {}, 0
        for n in range(1, 9):
            before = qiskit_state(n, preparation(n))
            for test in make_tests(n):
                with self.subTest(qubits=n, gates=test):
                    gates = preparation(n) + test
                    expected = qiskit_state(n, gates)
                    if len(test) != 8:    # eight T gates do nothing
                        change = np.max(np.abs(expected - before))
                        self.assertGreater(change, 1e-3, "the gate does nothing")
                    self.check_paths(n, gates, expected, worst)
                    count += 1
        self.report_worst(count, worst)

    def test_h(self):
        self.check_all(lambda n: [[("h", q)] for q in range(n)])

    def test_t_runs(self):
        self.check_all(lambda n: [[("t", q)] * k
                                  for q in range(n) for k in range(1, 9)])

    def test_cx(self):
        self.check_all(lambda n: [[("cx", c, t)] for c in range(n)
                                  for t in range(n) if c != t])


# ---------------------------------------------------------------- 3. bigger states

class BiggerStates(unittest.TestCase):
    def test_20_qubits(self):
        """Ten random circuits: the fast and the scalar output agree."""
        rng = random.Random(SEED + 1)
        worst = 0
        for _ in range(10):
            gates = random_gates(rng, 20, 100)
            slow = run_state(20, gates, ["--scalar"])
            fast = run_state(20, gates, [])
            difference = np.max(np.abs(fast - slow))
            self.assertLessEqual(difference, TOLERANCE)
            self.assertGreater(np.count_nonzero(slow), 1)
            worst = max(worst, difference)
        report(f"[largest difference {worst:.2g}] ")


if __name__ == "__main__":
    groups = sys.argv[1:] or ["EveryPath", "EveryPosition", "BiggerStates"]
    unittest.main(argv=[sys.argv[0], "-v", *groups])
