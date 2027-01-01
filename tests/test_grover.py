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

    def check_block(self, n, calls, build_ideal, target=0):
        """`calls` is assembly. `build_ideal` adds the true gate to a circuit."""
        from qiskit import QuantumCircuit
        from qiskit.quantum_info import Operator

        code = "\ngrover_circuit:\n" + calls + "\n    ret\n"
        path = WORK / "block.txt"
        with changed_copy("\ngrover_circuit:\n", code) as copy:
            run_ok("--grover", n, target, "--save", path, qsim=copy)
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

    def test_one_round(self):
        """Marking is I - 2|t><t| and amplifying is I - 2|s><s|."""
        for n, targets in [(2, range(4)), (3, range(8)), (4, [0, 6, 15]), (5, [19])]:
            for t in targets:
                with self.subTest(n=n, target=t):
                    size = 2**n
                    mark = np.eye(size)
                    mark[t, t] = -1
                    amplify = np.eye(size) - 2 / size
                    self.check_block(
                        n, "call do_round", target=t, build_ideal=lambda circuit:
                        circuit.unitary(amplify @ mark, range(n)))


# ---------------------------------------------------------------- the full search

ROUNDS = {2: 1, 3: 2, 4: 3, 5: 4, 6: 6, 7: 8, 8: 12, 9: 17, 10: 25}

# Every target for n <= 4, then the two ends and two others.
TARGETS = {2: range(4), 3: range(8), 4: range(16), 5: [0, 31, 19, 6],
           6: [0, 63, 37, 20], 7: [0, 127, 100, 45], 8: [0, 255, 77, 178]}


def formula(n, k):
    """The exact chance of the target after k rounds."""
    return np.sin((2 * k + 1) * np.arcsin(2 ** (-n / 2))) ** 2


def save(n, target):
    """Run a search with --save. Returns (printed text, qubits, gates)."""
    path = WORK / "saved.txt"
    path.unlink(missing_ok=True)
    text = run_ok("--grover", n, target, "--save", path)
    return (text, *read_circuit(path))


def state_of(num_qubits, gates):
    """The final state of a circuit, from the stage 1 mode of qsim."""
    circuit, out = WORK / "circuit.txt", WORK / "out.bin"
    lines = [" ".join(map(str, gate)) + "\n" for gate in gates]
    circuit.write_text(f"qubits {num_qubits}\n" + "".join(lines))
    out.unlink(missing_ok=True)
    run_ok(circuit, out)
    state = np.fromfile(out, dtype="<c8").astype(np.complex128)
    if len(state) != 2**num_qubits:
        raise AssertionError(f"{len(state)} amplitudes for {num_qubits} qubits")
    return state


def chances(n, state):
    """The chance of each search number, whatever the helpers are."""
    return np.sum(np.abs(state.reshape(-1, 2**n)) ** 2, axis=0)


class RightCurve(unittest.TestCase):
    TOLERANCE = 5e-4

    def test_chance_after_every_round(self):
        worst = searches = 0
        for n, targets in TARGETS.items():
            for target in targets:
                with self.subTest(n=n, target=target):
                    _, num_qubits, gates = save(n, target)
                    # H on each qubit, then rounds that all have the same length.
                    length, rest = divmod(len(gates) - n, ROUNDS[n])
                    self.assertEqual(rest, 0)
                    for k in range(ROUNDS[n] + 1):
                        state = state_of(num_qubits, gates[:n + k * length])
                        error = abs(chances(n, state)[target] - formula(n, k))
                        self.assertLessEqual(error, self.TOLERANCE, f"round {k}")
                        worst = max(worst, error)
                    searches += 1
        report(f"[{searches} searches, largest difference {worst:.2g}] ")


class AgainstQiskit(unittest.TestCase):
    TOLERANCE = 2e-4

    def test_final_state(self):
        from qiskit.quantum_info import Statevector

        worst = 0
        for n in range(2, 7):
            for target in TARGETS[n]:
                with self.subTest(n=n, target=target):
                    _, num_qubits, gates = save(n, target)
                    expected = Statevector(qiskit_circuit(num_qubits, gates)).data
                    actual = state_of(num_qubits, gates)
                    self.assertEqual(actual.shape, expected.shape)
                    error = np.max(np.abs(actual - expected))
                    self.assertLessEqual(error, self.TOLERANCE)
                    worst = max(worst, error)
        report(f"[largest difference {worst:.2g}] ")


class SavedCircuit(unittest.TestCase):
    def test_only_three_gates(self):
        for n, targets in TARGETS.items():
            for target in targets:
                with self.subTest(n=n, target=target):
                    save(n, target)
                    text = (WORK / "saved.txt").read_text()
                    self.assertRegex(
                        text, r"\Aqubits \d+\n([ht] \d+\n|cx \d+ \d+\n)+\Z")
                    self.assertEqual(text.split("\n")[0],
                                     f"qubits {max(n, 2 * n - 3)}")

    def test_helpers_are_clean(self):
        worst = 0
        for n in range(4, 9):
            for target in TARGETS[n]:
                with self.subTest(n=n, target=target):
                    _, num_qubits, gates = save(n, target)
                    state = state_of(num_qubits, gates)
                    # Index 2^n and up: at least one helper is 1.
                    dirty = np.sum(np.abs(state[2**n:]) ** 2)
                    self.assertLess(dirty, 1e-6)
                    worst = max(worst, dirty)
        report(f"[probability of a helper being 1: at most {worst:.2g}] ")


if __name__ == "__main__":
    arguments = sys.argv[1:] or ["BuildingBlocks", "RightCurve", "AgainstQiskit", "SavedCircuit"]
    unittest.main(argv=[sys.argv[0], "-v", *arguments])
