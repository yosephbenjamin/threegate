"""The tests for `qsim --grover` (stage 2).

    python tests/test_grover.py                everything except n = 10
    python tests/test_grover.py --big          only n = 10
    python tests/test_grover.py ClassName      one group of tests

The environment variable QSIM selects another binary to test. The
BrokenCopies test uses it to run this same file on a broken simulator.
"""

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
QSIM = os.environ.get("QSIM", str(ROOT / "qsim"))


# ---------------------------------------------------------------- helpers

def report(text):
    """Show figures next to the test name, which unittest prints on stderr."""
    print(text, end="", file=sys.stderr, flush=True)


def setUpModule():
    """Make a private folder for circuit and state files."""
    global WORK
    BUILD.mkdir(exist_ok=True)
    WORK = Path(tempfile.mkdtemp(prefix="grover-", dir=BUILD))


def tearDownModule():
    shutil.rmtree(WORK)


def run(*args, qsim=None):
    return subprocess.run([qsim or QSIM, *map(str, args)],
                          capture_output=True, text=True)


def run_ok(*args, qsim=None):
    result = run(*args, qsim=qsim)
    if result.returncode != 0 or result.stderr:
        raise AssertionError(f"{args}: exit code {result.returncode}: {result.stderr}")
    return result.stdout


def read_circuit(path):
    """Read a saved circuit, accepting only qubits, h, t and cx lines."""
    lines = path.read_text().splitlines()
    first = re.fullmatch(r"qubits (\d+)", lines[0])
    if not first:
        raise AssertionError(f"first line: {lines[0]!r}")
    gates = []
    for line in lines[1:]:
        if not re.fullmatch(r"[ht] \d+|cx \d+ \d+", line):
            raise AssertionError(f"not one of the three gates: {line!r}")
        name, *qubits = line.split()
        gates.append((name, *map(int, qubits)))
    return int(first[1]), gates


def qiskit_circuit(num_qubits, gates):
    from qiskit import QuantumCircuit

    circuit = QuantumCircuit(num_qubits)
    for name, *qubits in gates:
        getattr(circuit, name)(*qubits)
    return circuit


@contextlib.contextmanager
def changed_copy(old, new):
    """Build a temporary simulator with `old` replaced by `new` in its source."""
    source = (ROOT / "qsim.asm").read_text()
    if source.count(old) != 1:
        raise AssertionError(f"{old!r} must appear exactly once")
    with tempfile.TemporaryDirectory(prefix="copy-", dir=BUILD) as name:
        folder = Path(name)
        (folder / "copy.asm").write_text(source.replace(old, new))
        subprocess.run(["nasm", "-f", "elf64", "-o", folder / "copy.o",
                        folder / "copy.asm"], check=True)
        subprocess.run(["ld", "-static", "-o", folder / "copy",
                        folder / "copy.o"], check=True)
        yield folder / "copy"
    assert not folder.exists()


# ---------------------------------------------------------------- building blocks

class BuildingBlocks(unittest.TestCase):
    """Each block alone, as a full matrix, against Qiskit's own version.

    The blocks cannot be reached from the command line, so each test builds a
    temporary copy of the simulator whose circuit is that one block.
    """

    def check_block(self, n, calls, build_ideal):
        """`calls` is assembly. `build_ideal` adds the true gate to a circuit."""
        from qiskit import QuantumCircuit
        from qiskit.quantum_info import Operator

        code = "\ngrover_circuit:\n" + calls + "\n    ret\n"
        path = WORK / "block.txt"
        with changed_copy("\ngrover_circuit:\n", code) as copy:
            run_ok("--grover", n, 0, "--save", path, qsim=copy)
        num_qubits, gates = read_circuit(path)
        ideal = QuantumCircuit(num_qubits)
        build_ideal(ideal)
        # Helpers start at 0, so only the columns with all helpers 0 matter.
        # In those the helpers must come back to 0, which the ideal also says.
        actual = Operator(qiskit_circuit(num_qubits, gates)).data[:, :2**n]
        expected = Operator(ideal).data[:, :2**n]
        self.assertLess(np.max(np.abs(actual - expected)), 1e-9)

    def test_x(self):
        for q in range(3):
            self.check_block(3, f"mov edi, {q}\n call do_x", lambda c: c.x(q))

    def test_toffoli(self):
        for a, b, c in [(0, 1, 2), (1, 0, 2), (0, 2, 1), (2, 1, 0)]:
            self.check_block(
                3, f"mov edi, {a}\n mov esi, {b}\n mov edx, {c}\n call do_toffoli",
                lambda circuit: circuit.ccx(a, b, c))

    def test_mcz(self):
        for n in range(2, 8):
            with self.subTest(n=n):
                # H, multi-controlled X, H: Qiskit's own version, no helpers.
                def ideal(circuit):
                    circuit.h(n - 1)
                    circuit.mcx(list(range(n - 1)), n - 1)
                    circuit.h(n - 1)
                self.check_block(n, "call do_mcz", ideal)


if __name__ == "__main__":
    arguments = sys.argv[1:] or ["BuildingBlocks"]
    unittest.main(argv=[sys.argv[0], "-v", *arguments])
