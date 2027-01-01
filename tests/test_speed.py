"""The tests for the fast code paths (stage 3).

    python tests/test_speed.py                 everything
    python tests/test_speed.py ClassName       one group of tests

Every path must give the same answer as Qiskit, whichever qubits the gates
act on. Small states are normally too small to share between threads, so
these tests use a build where the smallest piece of work is one step.

The environment variable THREEGATE_SOURCE selects another source file for that
build. The BrokenCopies tests use it to run this file on a broken simulator.
"""

import hashlib
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
THREEGATE = str(ROOT / "threegate")
SOURCE = Path(os.environ.get("THREEGATE_SOURCE", ROOT / "threegate.asm"))
CORES = len(os.sched_getaffinity(0))

SEED = 20270103
TOLERANCE = 1e-5              # largest allowed |difference| of an amplitude

# Name of each path: the build it uses and the options that select it.
PATHS = {
    "scalar": ("shared", ["--scalar"]),
    "AVX2, 1 thread": ("shared", ["--threads", "1"]),
    "AVX2, 2 threads": ("shared", ["--threads", "2"]),
    f"AVX2, all {CORES} cores": ("shared", ["--threads", str(CORES)]),
    "no AVX2 in the processor": ("no-avx2", []),
}
BUILD_FLAGS = {"shared": "-DMIN_PIECE=1", "no-avx2": "-DNO_AVX2"}


# ---------------------------------------------------------------- helpers

def report(text):
    """Show figures next to the test name, which unittest prints on stderr."""
    print(text, end="", file=sys.stderr, flush=True)


def setUpModule():
    global WORK
    BUILD.mkdir(exist_ok=True)
    WORK = Path(tempfile.mkdtemp(prefix="speed-", dir=BUILD))
    build_all(SOURCE, WORK)


def build_all(source, folder):
    """Build every version in BUILD_FLAGS from one source file."""
    for name, flag in BUILD_FLAGS.items():
        subprocess.run(["nasm", "-f", "elf64", flag, "-o", folder / "test.o", source],
                       check=True)
        subprocess.run(["ld", "-static", "-o", folder / name, folder / "test.o"],
                       check=True)


def tearDownModule():
    shutil.rmtree(WORK)


def circuit_text(num_qubits, gates):
    lines = [f"qubits {num_qubits}"]
    lines += [" ".join(map(str, gate)) for gate in gates]
    return "\n".join(lines) + "\n"


def run_state(num_qubits, gates, options, threegate=THREEGATE):
    """Run a circuit with an output file and return the state it wrote."""
    circuit, out = WORK / "circuit.txt", WORK / "out.bin"
    circuit.write_text(circuit_text(num_qubits, gates))
    out.unlink(missing_ok=True)
    result = subprocess.run([threegate, circuit, out, *options],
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
        for path, (build, options) in PATHS.items():
            state = run_state(num_qubits, gates, options, WORK / build)
            difference = np.max(np.abs(state.astype(np.complex128) - expected))
            if not difference <= TOLERANCE:       # so that NaN fails too
                self.fail(f"{path} differs from Qiskit by {difference:.3g}\n"
                          "circuit: " + "; ".join(
                              circuit_text(num_qubits, gates).split("\n")))
            worst[path] = max(worst.get(path, 0), difference)

    def report_worst(self, count, worst):
        report(f"\n  {count} circuits for each path, largest difference:\n")
        for path, value in worst.items():
            report(f"    {path}: {value:.2g}\n")
        report("  ")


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


# ---------------------------------------------------------------- 4. race conditions

class NoRaces(unittest.TestCase):
    def test_100_runs_are_identical(self):
        """One 20-qubit circuit, 100 times with all cores, byte for byte."""
        gates = [("h", q) for q in range(20)]
        gates += random_gates(random.Random(SEED + 2), 20, 100)
        outputs = {hashlib.sha256(run_state(20, gates, ["--threads", str(CORES)]))
                   .hexdigest() for _ in range(100)}
        self.assertEqual(len(outputs), 1)
        # The pieces do not change the arithmetic, so one thread gives it too.
        alone = run_state(20, gates, ["--threads", "1"])
        self.assertEqual(outputs, {hashlib.sha256(alone).hexdigest()})
        report(f"[{CORES} threads] ")


# ---------------------------------------------------------------- 5. leftovers

class NoLeftovers(unittest.TestCase):
    """After threegate ends, in any way, no process or thread of it is alive."""

    def setUp(self):
        # A copy with a name of its own: a threegate that someone else is running
        # cannot be mistaken for ours.
        # Delete the last copy first: for some milliseconds after any program
        # with many threads has ended, the kernel refuses to overwrite its file.
        self.threegate = WORK / "leftover-check"
        self.threegate.unlink(missing_ok=True)
        shutil.copy(THREEGATE, self.threegate)
        self.circuit = WORK / "long.txt"
        self.circuit.write_text("qubits 24\n" + "h 0\nh 23\n" * 5000)

    def alive(self):
        """The processes that have a thread with the name of our copy."""
        found = set()
        for name in Path("/proc").glob("[0-9]*/task/*/comm"):
            try:
                if name.read_text().strip() == self.threegate.name:
                    found.add(name.parts[2])
            except OSError:          # it has just ended
                pass
        return sorted(found)

    def start(self, *args):
        """Start threegate and wait until all its threads are there."""
        process = subprocess.Popen([self.threegate, *args], stdout=subprocess.DEVNULL)
        tasks = Path(f"/proc/{process.pid}/task")
        deadline = time.time() + 10
        while len(list(tasks.iterdir())) < CORES and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(list(tasks.iterdir())), CORES)
        self.assertEqual(self.alive(), [str(process.pid)])
        return process

    def test_normal_run(self):
        short = WORK / "short.txt"
        short.write_text("qubits 20\n" + "h 0\nh 19\n" * 20)
        result = subprocess.run([self.threegate, short, WORK / "out.bin"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.alive(), [])

    def test_bad_input(self):
        bad = WORK / "bad.txt"
        bad.write_text("qubits 20\nh 0\nh 20\n")
        result = subprocess.run([self.threegate, bad], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.alive(), [])

    def test_error_while_workers_exist(self):
        """The output fails after the gates, when the workers are waiting."""
        short = WORK / "short.txt"
        short.write_text("qubits 20\n" + "h 0\nh 19\n" * 20)
        result = subprocess.run([self.threegate, short, "/dev/full"], capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"cannot write", result.stderr)
        self.assertEqual(self.alive(), [])

    def test_interrupted(self):
        """Ctrl+C sends SIGINT; also try SIGTERM and SIGKILL."""
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
            with self.subTest(signal=number.name):
                process = self.start(self.circuit, "--bench")
                process.send_signal(number)
                self.assertEqual(process.wait(timeout=5), -number)
                self.assertEqual(self.alive(), [])


# ---------------------------------------------------------------- 6. bad options

class BadOptions(unittest.TestCase):
    def test_threads(self):
        circuit = WORK / "small.txt"
        circuit.write_text("qubits 2\nh 0\n")
        for command in ([circuit], ["--grover", "3", "1"]):
            for value in (["0"], ["65"], ["x"], [], ["-1"], ["2x"], [""],
                          [str(2**64 + 1)], ["--scalar"]):
                with self.subTest(command=command, value=value):
                    result = subprocess.run([THREEGATE, *command, "--threads", *value],
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, "threegate: --threads needs a whole "
                                                    "number from 1 to 64\n")

    def test_good_options(self):
        """Options may stand anywhere, and the limits themselves are fine."""
        circuit = WORK / "small.txt"
        circuit.write_text("qubits 2\nh 0\ncx 0 1\n")
        expected = subprocess.run([THREEGATE, circuit], capture_output=True).stdout
        self.assertEqual(expected.count(b"\n"), 2)
        for args in (["--threads", "1", circuit], [circuit, "--threads", "64"],
                     ["--scalar", circuit, "--threads", "2"]):
            result = subprocess.run([THREEGATE, *args], capture_output=True)
            self.assertEqual((result.returncode, result.stdout), (0, expected))

    def test_bench(self):
        """--bench prints one number, and takes no output file or search."""
        circuit = WORK / "small.txt"
        circuit.write_text("qubits 2\nh 0\n")
        result = subprocess.run([THREEGATE, circuit, "--bench"], capture_output=True, text=True)
        self.assertRegex(result.stdout, r"\A\d+\.\d{3}\n\Z")
        for args in ([circuit, WORK / "out", "--bench"], ["--grover", "3", "1", "--bench"]):
            result = subprocess.run([THREEGATE, *args], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("usage", result.stderr)


# ---------------------------------------------------------------- 7. denormals

class NoDenormals(unittest.TestCase):
    """Floats too small for the normal format must become 0, on every thread.

    The circuit is a search with n = 9, which is long enough to make thousands.
    """

    MAIN = "_start:\n    ldmxcsr [no_denormals]"
    WORKER = "worker:\n    ldmxcsr [no_denormals]"

    def setUp(self):
        self.circuit = WORK / "search.txt"
        subprocess.run([THREEGATE, "--grover", "9", "1", "--save", self.circuit],
                       check=True, stdout=subprocess.DEVNULL)

    def count(self, folder):
        """How many denormals each path leaves, with the builds in a folder."""
        counts = {}
        for path, (build, options) in PATHS.items():
            out = WORK / "out.bin"
            out.unlink(missing_ok=True)
            subprocess.run([folder / build, self.circuit, out, *options], check=True)
            self.assertEqual(out.stat().st_size, 2**15 * 8)
            size = np.fromfile(out, dtype="<u4") & 0x7FFFFFFF     # without the sign
            counts[path] = int(np.count_nonzero((size > 0) & (size < 0x00800000)))
        return counts

    def count_in_copy(self, *changes):
        source = SOURCE.read_text()
        for old, new in changes:
            self.assertEqual(source.count("\n" + old + " "), 1)
            source = source.replace("\n" + old + " ", "\n" + new + " ")
        with tempfile.TemporaryDirectory(prefix="broken-", dir=BUILD) as name:
            folder = Path(name)
            (folder / "copy.asm").write_text(source)
            build_all(folder / "copy.asm", folder)
            return self.count(folder)

    def test_every_path_has_none(self):
        self.assertEqual(self.count(WORK), dict.fromkeys(PATHS, 0))

    def test_without_the_setting_there_are_many(self):
        """Otherwise the test above would prove nothing."""
        counts = self.count_in_copy((self.MAIN, "_start:\n"), (self.WORKER, "worker:\n"))
        for path, found in counts.items():
            self.assertGreater(found, 1000, path)
        report(f"[{min(counts.values())} to {max(counts.values())}] ")

    def test_a_worker_without_it_is_caught(self):
        """A new thread inherits the setting, so put the normal one back."""
        normal = ("worker:\n    push 0x1F80\n    ldmxcsr [rsp]\n    add rsp, 8\n")
        for path, found in self.count_in_copy((self.WORKER, normal)).items():
            if "2 threads" in path or "cores" in path:
                self.assertGreater(found, 0, path)
            else:
                self.assertEqual(found, 0, path)


# ---------------------------------------------------------------- 8. test the tests

class BrokenCopies(unittest.TestCase):
    """Break the AVX2 version of H for qubit 1 only. The tests must notice."""

    LINE = "KERNEL kernel_h1,    H_INSIDE 0x4E\n"

    def run_suite_on_copy(self, new):
        """Returns (exit code, output) of the first two groups on a copy."""
        source = (ROOT / "threegate.asm").read_text()
        self.assertEqual(source.count(self.LINE), 1)
        with tempfile.TemporaryDirectory(prefix="broken-", dir=BUILD) as folder:
            copy = Path(folder) / "copy.asm"
            copy.write_text(source.replace(self.LINE, new))
            result = subprocess.run(
                [sys.executable, __file__, "EveryPath", "EveryPosition"],
                env={**os.environ, "THREEGATE_SOURCE": str(copy)},
                capture_output=True, text=True)
        self.assertFalse(Path(folder).exists())
        # An ERROR would mean the run itself went wrong, which proves nothing.
        self.assertNotRegex(result.stderr, r"(?m)^ERROR: ")
        return result.returncode, result.stderr

    def test_unchanged_copy_passes(self):
        code, output = self.run_suite_on_copy(self.LINE)
        self.assertEqual(code, 0, output[-2000:])

    def test_broken_h_on_qubit_1_is_caught(self):
        code, output = self.run_suite_on_copy(
            self.LINE.replace("0x4E", "0xB1"))      # the order for qubit 0
        self.assertNotEqual(code, 0)
        failed = sorted(set(re.findall(r"^FAIL: (\w+)", output, re.M)))
        self.assertIn("test_200_random_circuits", failed)
        self.assertIn("test_h", failed)
        # The scalar path has its own H, so it must not be the one that failed.
        paths = set(re.findall(r"AssertionError: (.*) differs from Qiskit", output))
        self.assertEqual(paths, {"AVX2, 1 thread"})
        report(f"[caught by {', '.join(failed)}] ")


if __name__ == "__main__":
    groups = sys.argv[1:] or ["EveryPath", "EveryPosition", "BiggerStates", "NoRaces",
                              "NoLeftovers", "BadOptions", "NoDenormals", "BrokenCopies"]
    unittest.main(argv=[sys.argv[0], "-v", *groups])
