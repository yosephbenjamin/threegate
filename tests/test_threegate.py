"""All the tests for threegate.

    python tests/test_threegate.py                  everything except the big run
    python tests/test_threegate.py --big            only the 28-qubit run
    python tests/test_threegate.py ClassName        one group of tests

The environment variable THREEGATE selects another binary to test. The
BrokenCopies tests use it to run this same file on broken simulators.
"""

import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from reference import simulate

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
THREEGATE = os.environ.get("THREEGATE", str(ROOT / "threegate"))

SEED = 20270101
TOLERANCE = 1e-5              # largest allowed |difference| of an amplitude
PROBABILITY_TOLERANCE = 1e-4  # largest allowed |sum of |a|^2 - 1|


# ---------------------------------------------------------------- helpers

def report(text):
    """Show figures next to the test name, which unittest prints on stderr."""
    print(text, end="", file=sys.stderr, flush=True)


def setUpModule():
    """Make a private folder for circuit and state files."""
    global WORK
    BUILD.mkdir(exist_ok=True)
    WORK = Path(tempfile.mkdtemp(prefix="test-", dir=BUILD))


def tearDownModule():
    shutil.rmtree(WORK)


def circuit_text(num_qubits, gates):
    lines = [f"qubits {num_qubits}"]
    lines += [" ".join(map(str, gate)) for gate in gates]
    return "\n".join(lines) + "\n"


def run_threegate(*args):
    return subprocess.run([THREEGATE, *map(str, args)], capture_output=True, text=True)


def threegate_state(num_qubits, gates):
    """Run threegate with an output file and return the state it wrote."""
    circuit, out = WORK / "circuit.txt", WORK / "out.bin"
    circuit.write_text(circuit_text(num_qubits, gates))
    out.unlink(missing_ok=True)
    result = run_threegate(circuit, out)
    if result.returncode != 0:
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


class StateTest(unittest.TestCase):
    """Adds the comparison used by all the correctness tests."""

    def assert_close(self, actual, expected, label):
        expected = np.asarray(expected)
        self.assertEqual(actual.shape, expected.shape)
        difference = np.max(np.abs(actual.astype(np.complex128) - expected))
        # Written so that NaN fails too.
        if not difference <= TOLERANCE:
            self.fail(f"differs from {label} by {difference:.3g}")
        return difference

    def check(self, num_qubits, gates):
        """Compare threegate with the reference and with Qiskit."""
        state = threegate_state(num_qubits, gates)
        try:
            a = self.assert_close(state, simulate(num_qubits, gates), "reference.py")
            b = self.assert_close(state, qiskit_state(num_qubits, gates), "Qiskit")
        except AssertionError as error:
            text = circuit_text(num_qubits, gates).replace("\n", "; ")
            raise AssertionError(f"{error}\ncircuit: {text}") from None
        return state, max(a, b)


# ---------------------------------------------------------------- 1. single gates

def preparation(num_qubits):
    """H and T gates that give every qubit its own, non-trivial state."""
    gates = []
    for q in range(num_qubits):
        t_count = [1, 2, 3, 5, 6][q]
        gates += [("h", q)] + [("t", q)] * t_count + [("h", q), ("t", q)]
    return gates


class SingleGates(StateTest):
    def check_all(self, name, pairs=False):
        count, worst = 0, 0
        for n in range(1, 6):
            for a in range(n):
                others = [b for b in range(n) if b != a] if pairs else [None]
                for b in others:
                    gate = (name, a) if b is None else (name, a, b)
                    with self.subTest(qubits=n, gate=gate):
                        _, difference = self.check(n, preparation(n) + [gate])
                        worst = max(worst, difference)
                        count += 1
        report(f"[{count} circuits, largest difference {worst:.2g}] ")

    def test_h(self):
        self.check_all("h")

    def test_t(self):
        self.check_all("t")

    def test_cx(self):
        self.check_all("cx", pairs=True)


# ---------------------------------------------------------------- 2. known answers

class KnownAnswers(StateTest):
    R = 1 / np.sqrt(2)

    def test_start_state(self):
        for n in range(1, 6):
            state, _ = self.check(n, [])
            self.assert_close(state, np.eye(2**n)[0], "index 0 = 1")

    def test_bell(self):
        state, _ = self.check(2, [("h", 0), ("cx", 0, 1)])
        self.assert_close(state, [self.R, 0, 0, self.R], "the Bell state")

    def test_ghz_5(self):
        gates = [("h", 0)] + [("cx", q, q + 1) for q in range(4)]
        expected = np.zeros(32)
        expected[0] = expected[31] = self.R
        state, _ = self.check(5, gates)
        self.assert_close(state, expected, "the GHZ state")

    def test_h_twice(self):
        for q in range(3):
            state, _ = self.check(3, [("h", q), ("h", q)])
            self.assert_close(state, np.eye(8)[0], "the start state")

    def test_t_eight_times(self):
        for q in range(3):
            before = threegate_state(3, preparation(3))
            after, _ = self.check(3, preparation(3) + [("t", q)] * 8)
            self.assert_close(after, before, "the state before the T gates")

    def test_qubit_order(self):
        # H T T T T H turns 0 into 1. On qubit 0 of 2 that is index 1, not 2.
        gates = [("h", 0)] + [("t", 0)] * 4 + [("h", 0)]
        state, _ = self.check(2, gates)
        self.assert_close(state, [0, 1, 0, 0], "index 1 = 1")

    def test_printed_output(self):
        """The printed amplitudes are exactly the non-zero ones in the file."""
        gates = preparation(5) + [("cx", 0, 3), ("h", 2), ("cx", 4, 1)]
        # 12 qubits print about 180 KB, more than threegate's 64 KiB buffer.
        many = [("h", q) for q in range(12)] + [("t", 3), ("t", 7), ("h", 3)]
        for n, gates in [(1, []), (2, [("h", 0), ("cx", 0, 1)]), (5, gates), (12, many)]:
            state = threegate_state(n, gates)
            result = run_threegate(WORK / "circuit.txt")
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            printed = {}
            for line in result.stdout.splitlines():
                match = re.fullmatch(
                    r"\|([01]+)> ([+-]\d\.\d{10}) ([+-]\d\.\d{10})i", line)
                self.assertTrue(match, line)
                self.assertEqual(len(match[1]), n)
                printed[int(match[1], 2)] = complex(float(match[2]), float(match[3]))
            self.assertEqual(list(printed), list(np.flatnonzero(state)))
            for index, value in printed.items():
                self.assertLess(abs(value - state[index]), 1e-9)


# ---------------------------------------------------------------- 3, 4. random circuits

class RandomCircuits(StateTest):
    def test_200_random_circuits(self):
        rng = random.Random(SEED)
        worst = worst_probability = total_gates = 0
        sizes = set()
        for number in range(200):
            n = rng.randint(1, 12)
            gates = []
            for _ in range(rng.randint(1, 100)):
                name = rng.choice(["h", "t", "cx"] if n > 1 else ["h", "t"])
                gates.append((name, *rng.sample(range(n), 2 if name == "cx" else 1)))
            state, difference = self.check(n, gates)
            worst = max(worst, difference)

            parts = state.view("<f4").astype(np.float64)
            error = abs(np.sum(parts**2) - 1)
            self.assertLessEqual(error, PROBABILITY_TOLERANCE, f"circuit {number}")
            worst_probability = max(worst_probability, error)
            total_gates += len(gates)
            sizes.add(n)
        self.assertEqual(sizes, set(range(1, 13)))
        report(f"[{total_gates} gates, largest difference {worst:.2g}, "
               f"probability off by at most {worst_probability:.2g}] ")


# ---------------------------------------------------------------- 5. bad input

class BadInput(unittest.TestCase):
    def assert_error(self, *args, message):
        result = run_threegate(*args)
        self.assertEqual(result.returncode, 1, result)  # a crash is negative
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"\Athreegate: [^\n]+\n\Z")
        self.assertIn(message, result.stderr)

    def test_bad_circuits(self):
        cases = [
            # text, part of the expected message
            ("", "no 'qubits' line"),
            ("# only a comment\n", "no 'qubits' line"),
            ("qubits 0\n", "from 1 to 28"),
            ("qubits 29\n", "from 1 to 28"),
            ("qubits 18446744073709551617\n", "from 1 to 28"),  # 2^64 + 1
            ("qubits\n", "whole number"),
            ("qubits -1\n", "whole number"),
            ("qubits two\n", "whole number"),
            ("qubits 2\nqubits 2\n", "only once"),
            ("h 0\nqubits 1\n", "before any gate"),
            ("qubits 2\nx 0\n", "line 2: unknown gate"),
            ("qubits 2\nH 0\n", "unknown gate"),
            ("qubits 2\nhh 0\n", "unknown gate"),
            ("qubits 2\n" + "h" * 100000 + " 0\n", "unknown gate"),
            ("qubits 2\n\x00\x01\x7f\n", "unknown gate"),
            ("qubits 2\nh 2\n", "out of range"),
            ("qubits 2\nt 2\n", "out of range"),
            ("qubits 2\ncx 2 0\n", "out of range"),
            ("qubits 2\ncx 0 2\n", "out of range"),
            ("qubits 2\nh 18446744073709551616\n", "out of range"),  # 2^64
            ("qubits 2\nh\n", "whole number"),
            ("qubits 2\nh", "whole number"),
            ("qubits 2\nh 1x\n", "whole number"),
            ("qubits 2\ncx 0\n", "whole number"),
            ("qubits 2\ncx 1 1\n", "same qubit"),
            ("qubits 2\nh 0 1\n", "unexpected text"),
            ("qubits 2\n\n# comment\nh 0\nh 5", "line 5: qubit out of range"),
        ]
        for text, message in cases:
            with self.subTest(text=text[:40]):
                path, out = WORK / "bad.txt", WORK / "bad.bin"
                path.write_text(text)
                self.assert_error(path, message=message)
                self.assert_error(path, out, message=message)
                self.assertFalse(out.exists(), "an output file was created")

    def test_bad_files(self):
        good, big = WORK / "good.txt", WORK / "big.txt"
        good.write_text("qubits 2\nh 0\n")
        big.write_bytes(b"#" * (16 * 1024 * 1024 + 1))
        self.assert_error(message="usage")
        self.assert_error(good, WORK / "out", "extra", message="usage")
        self.assert_error(WORK / "missing.txt", message="cannot open")
        self.assert_error(WORK, message="cannot read")
        self.assert_error(big, message="larger than 16 MiB")
        self.assert_error(good, WORK / "no" / "out.bin", message="cannot create")
        self.assert_error(good, "/dev/full", message="cannot write")

    def test_accepted_formats(self):
        """Comments, blank lines, tabs, CR and a missing last newline are fine."""
        path = WORK / "odd.txt"
        path.write_bytes(b"# c\n\n  \t\n  # c\nqubits\t2\r\n h  0 \r\ncx 0\t1")
        result = run_threegate(path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([line[:4] for line in result.stdout.splitlines()],
                         ["|00>", "|11>"])


# ---------------------------------------------------------------- 6. test the tests

class BrokenCopies(unittest.TestCase):
    """Break the simulator on purpose and check that the tests above notice."""

    def run_suite_on_copy(self, old, new):
        """Build a copy with `old` replaced by `new`; run the other tests on it."""
        source = (ROOT / "threegate.asm").read_text()
        self.assertEqual(source.count(old), 1, f"{old!r} must appear exactly once")
        with tempfile.TemporaryDirectory(prefix="broken-", dir=BUILD) as folder:
            folder = Path(folder)
            (folder / "copy.asm").write_text(source.replace(old, new))
            subprocess.run(["nasm", "-f", "elf64", "-o", folder / "copy.o",
                            folder / "copy.asm"], check=True)
            subprocess.run(["ld", "-static", "-o", folder / "copy",
                            folder / "copy.o"], check=True)
            result = subprocess.run(
                [sys.executable, __file__, "SingleGates", "KnownAnswers",
                 "RandomCircuits", "BadInput"],
                env={**os.environ, "THREEGATE": str(folder / "copy")},
                capture_output=True, text=True)
        self.assertFalse(folder.exists())
        failed = sorted(set(re.findall(r"^FAIL: (\w+)", result.stderr, re.M)))
        errors = re.findall(r"^ERROR: .*", result.stderr, re.M)
        # An ERROR would mean the run itself went wrong, which proves nothing.
        self.assertEqual(errors, [], result.stderr[-2000:])
        return result.returncode, failed

    def test_unchanged_copy_passes(self):
        """Without a change the copy passes, so a failure is due to the change."""
        code, failed = self.run_suite_on_copy("\ngate_h:\n", "\ngate_h:\n")
        self.assertEqual((code, failed), (0, []))

    def test_wrong_sign_in_h_is_caught(self):
        code, failed = self.run_suite_on_copy("subps xmm2, xmm1", "addps xmm2, xmm1")
        self.assertNotEqual(code, 0)
        for name in ["test_h", "test_h_twice", "test_200_random_circuits"]:
            self.assertIn(name, failed)
        report(f"[caught by {len(failed)} tests] ")

    def test_swapped_cx_is_caught(self):
        code, failed = self.run_suite_on_copy(
            "\ngate_cx:\n", "\ngate_cx:\n    xchg rdi, rsi\n")
        self.assertNotEqual(code, 0)
        for name in ["test_cx", "test_bell", "test_200_random_circuits"]:
            self.assertIn(name, failed)
        report(f"[caught by {len(failed)} tests] ")


# ---------------------------------------------------------------- 7. big run

class BigRun(unittest.TestCase):
    """28 qubits with H on each: every amplitude must be 2^-14."""

    def test_28_qubits(self):
        n, size = 28, 2**28 * 8
        meminfo = Path("/proc/meminfo").read_text()
        free = int(re.search(r"MemAvailable:\s+(\d+) kB", meminfo)[1]) * 1024
        disk = shutil.disk_usage(WORK).free
        report(f"\n  free memory {free / 2**30:.1f} GiB, "
               f"free disk {disk / 2**30:.1f} GiB, state {size / 2**30:.1f} GiB\n")
        self.assertGreater(free, size + 2**29, "not enough free memory")
        self.assertGreater(disk, size + 2**29, "not enough free disk space")

        circuit, out = WORK / "big.txt", WORK / "big.bin"
        circuit.write_text(circuit_text(n, [("h", q) for q in range(n)]))
        try:
            start = time.time()
            result = run_threegate(circuit, out)
            report(f"  threegate took {time.time() - start:.1f} s\n")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(out.stat().st_size, size)

            worst, probability, count = 0.0, 0.0, 0
            with open(out, "rb") as file:
                while data := file.read(2**26):  # 64 MiB at a time
                    chunk = np.frombuffer(data, dtype="<c8").astype(np.complex128)
                    worst = max(worst, np.max(np.abs(chunk - 2.0**-14)))
                    probability += np.sum(chunk.real**2 + chunk.imag**2)
                    count += len(chunk)
        finally:
            out.unlink(missing_ok=True)
        report(f"  {count} amplitudes, expected {2.0**-14:.10f}, "
               f"largest difference {worst:.2g}\n  total probability {probability:.9f}\n  ")
        self.assertEqual(count, 2**n)
        # 1e-5 is large next to 2^-14 = 6.1e-5, so ask for much more here.
        self.assertLessEqual(worst, 1e-9)
        self.assertLessEqual(abs(probability - 1), PROBABILITY_TOLERANCE)


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments == ["--big"]:
        arguments = ["BigRun"]
    elif not arguments:
        arguments = ["SingleGates", "KnownAnswers", "RandomCircuits",
                     "BadInput", "BrokenCopies"]
    unittest.main(argv=[sys.argv[0], "-v", *arguments])
