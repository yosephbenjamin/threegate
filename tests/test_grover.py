"""The tests for `threegate --grover` (stage 2).

    python tests/test_grover.py                everything except n = 10
    python tests/test_grover.py --big          only n = 10
    python tests/test_grover.py ClassName      one group of tests

The environment variable THREEGATE selects another binary to test. The
BrokenCopies test uses it to run this same file on a broken simulator.
"""

import collections
import contextlib
import fcntl
import os
import pty
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
THREEGATE = os.environ.get("THREEGATE", str(ROOT / "threegate"))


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


def run(*args, threegate=None):
    return subprocess.run([threegate or THREEGATE, *map(str, args)],
                          capture_output=True, text=True)


def run_ok(*args, threegate=None):
    result = run(*args, threegate=threegate)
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
    source = (ROOT / "threegate.asm").read_text()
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
            run_ok("--grover", n, target, "--save", path, threegate=copy)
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
    """The final state of a circuit, from the stage 1 mode of threegate."""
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


Output = collections.namedtuple(
    "Output", "frames measured chance rounds tries gates qubits search helpers")
# One frame: {label: (bar length, percentage)} and the label marked with >.
Frame = collections.namedtuple("Frame", "rows marked")


def read_output(text):
    """Take the printed text apart. Any line out of place is an error."""
    def take(pattern):
        match = re.match(pattern, take.rest)
        if not match:
            raise AssertionError(f"expected {pattern!r}, found {take.rest[:80]!r}")
        take.rest = take.rest[match.end():]
        return match

    take.rest = text
    title = take(r"Looking for (\d+) among (\d+) numbers, using only H, T and CNOT\n\n")
    target, frames, k = int(title[1]), [], 0
    while take.rest.startswith("Round "):
        last = int(take(rf"Round {k} of (\d+)\n\n")[1])
        rows, marked = {}, []
        while take.rest[0] != "\n":
            row = take(r"([> ]) +(\d+|others) \|(#* *)\| *(\d+\.\d)%\n")
            if len(row[3]) != 42:
                raise AssertionError(f"bar of {len(row[3])} characters")
            rows[row[2]] = (row[3].count("#"), float(row[4]))
            marked += [row[2]] if row[1] == ">" else []
        take(r"\n")
        frames.append(Frame(rows, marked))
        k += 1
    if k != last + 1:
        raise AssertionError(f"{k} frames for {last} rounds")
    measured = take(r"Measured: (\d+) \((the|not the) number we were looking for.*\)\n")
    if (measured[2] == "the") != (int(measured[1]) == target):
        raise AssertionError(measured[0])
    chance = float(take(rf"Final chance of {target}: (\d+\.\d{{4}})%\n")[1]) / 100
    rounds = int(take(r"Rounds: (\d+)\n")[1])
    tries = float(take(r"Tries an ordinary search needs on average: (\d+\.5)\n")[1])
    gates = int(take(r"Gates: (\d+) \(only H, T and CNOT\)\n")[1])
    qubits = take(r"Qubits: (\d+) \(search: (\d+), helpers: (\d+)\)\n")
    take(r"Rounds are not time: .*\n\Z")
    return Output(frames, int(measured[1]), chance, rounds, tries, gates,
                  *map(int, qubits.groups()))


class RightCurve(unittest.TestCase):
    TOLERANCE = 5e-4

    def test_chance_after_every_round(self):
        worst = searches = 0
        for n, targets in TARGETS.items():
            for target in targets:
                with self.subTest(n=n, target=target):
                    text, num_qubits, gates = save(n, target)
                    printed = read_output(text)
                    # H on each qubit, then rounds that all have the same length.
                    length, rest = divmod(len(gates) - n, ROUNDS[n])
                    self.assertEqual(rest, 0)
                    for k in range(ROUNDS[n] + 1):
                        state = state_of(num_qubits, gates[:n + k * length])
                        every = chances(n, state)
                        self.check_frame(n, target, printed.frames[k], every)
                        error = abs(every[target] - formula(n, k))
                        self.assertLessEqual(error, self.TOLERANCE, f"round {k}")
                        worst = max(worst, error)
                    searches += 1
                    self.assertLessEqual(abs(printed.chance - formula(n, k)),
                                         self.TOLERANCE)
                    self.assertEqual(
                        printed[3:], (ROUNDS[n], (2**n + 1) / 2, len(gates),
                                      num_qubits, n, num_qubits - n))
        report(f"[{searches} searches, largest difference {worst:.2g}] ")


    def check_frame(self, n, target, frame, every):
        """A frame must show exactly the chances of the state, rounded."""
        first, count = 0, 2**n
        if n > 5:
            first, count = min(max(target - 3, 0), 2**n - 8), 8
        expected = {str(i): every[i] for i in range(first, first + count)}
        if n > 5:
            expected["others"] = np.sum(every) - sum(expected.values())
        self.assertEqual(list(frame.rows), list(expected))
        self.assertEqual(frame.marked, [str(target)])
        for label, (bar, percentage) in frame.rows.items():
            self.assertLessEqual(abs(percentage - 100 * expected[label]), 0.0501)
            self.assertLessEqual(abs(bar - 42 * expected[label]), 0.501)


class AgainstQiskit(unittest.TestCase):
    TOLERANCE = 2e-4

    def test_final_state(self):
        from qiskit.quantum_info import Statevector

        worst = worst_chance = 0
        for n in range(2, 7):
            for target in TARGETS[n]:
                with self.subTest(n=n, target=target):
                    text, num_qubits, gates = save(n, target)
                    expected = Statevector(qiskit_circuit(num_qubits, gates)).data
                    actual = state_of(num_qubits, gates)
                    self.assertEqual(actual.shape, expected.shape)
                    error = np.max(np.abs(actual - expected))
                    self.assertLessEqual(error, self.TOLERANCE)
                    worst = max(worst, error)
                    # The chance that --grover itself printed.
                    printed = read_output(text)
                    difference = abs(printed.chance - chances(n, expected)[target])
                    self.assertLessEqual(difference, self.TOLERANCE)
                    worst_chance = max(worst_chance, difference)
        report(f"[largest difference {worst:.2g}, "
               f"in the printed chance {worst_chance:.2g}] ")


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


# ---------------------------------------------------------------- the terminal

def run_in_terminal(rows, columns, *args):
    """Run threegate in a pretend terminal. Returns (output, seconds)."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("4H", rows, columns, 0, 0))
    start = time.time()
    process = subprocess.Popen([THREEGATE, *map(str, args)], stdout=slave)
    os.close(slave)
    output = b""
    with contextlib.suppress(OSError):  # Linux reports the end as an error
        while data := os.read(master, 65536):
            output += data
    os.close(master)
    if process.wait() != 0:
        raise AssertionError(f"exit code {process.returncode}")
    return output.decode().replace("\r\n", "\n"), time.time() - start


def final_screen(output):
    """What is left on the screen after every 'cursor up' has been followed."""
    lines, row = [""], 0
    for part in re.split(r"(\x1b\[\d+A|\n)", output):
        if part == "\n":
            row += 1
            if row == len(lines):
                lines.append("")
        elif part.startswith("\x1b"):
            row -= int(part[2:-1])
            assert row >= 0
        elif part:
            # New text covers the old; a longer old line would stick out.
            lines[row] = part + lines[row][len(part):]
    return "\n".join(lines)


class Terminal(unittest.TestCase):
    def test_redraws_in_place(self):
        for n, target, frame_lines in [(5, 19, 34), (4, 3, 18), (6, 40, 11)]:
            with self.subTest(n=n):
                output, seconds = run_in_terminal(60, 100, "--grover", n, target)
                self.assertEqual(re.findall(r"\x1b.{4}", output),
                                 [f"\x1b[{frame_lines}A"] * ROUNDS[n])
                self.assertGreater(seconds, 0.45 * ROUNDS[n])
                self.assertLess(seconds, 0.45 * ROUNDS[n] + 2)
                # The screen ends as the title, the last frame and the summary.
                title, rest = run_ok("--grover", n, target).split("\n\n", 1)
                last = rest[rest.index(f"Round {ROUNDS[n]} of"):]
                expected = f"{title}\n\n{last}"
                # The measurement is random, so leave that line out.
                clean = lambda text: re.sub(r"Measured: .*", "", text)
                self.assertEqual(clean(final_screen(output)), clean(expected))

    def test_small_window(self):
        """A frame that does not fit is printed below the last one instead."""
        for rows, columns in [(34, 100), (60, 50)]:
            output, seconds = run_in_terminal(rows, columns, "--grover", 5, 19)
            self.assertNotIn("\x1b", output)
            self.assertEqual(len(read_output(output).frames), 5)
            self.assertGreater(seconds, 0.45 * 4)

    def test_piped(self):
        start = time.time()
        text = run_ok("--grover", 5, 19)
        self.assertLess(time.time() - start, 0.4)
        self.assertNotIn("\x1b", text)


# ---------------------------------------------------------------- the measurement

class Randomness(unittest.TestCase):
    def test_300_runs(self):
        """The chance is 0.9453, so about 284 hits. 300 would be suspicious."""
        target = 5
        counts = collections.Counter(
            read_output(run_ok("--grover", 3, target)).measured for _ in range(300))
        report(f"[{dict(sorted(counts.items()))}] ")
        self.assertLessEqual(set(counts), set(range(8)))
        self.assertGreaterEqual(counts[target], 260)
        self.assertLessEqual(counts[target], 299)


# ---------------------------------------------------------------- bad input

class BadInput(unittest.TestCase):
    def assert_error(self, *args, message):
        result = run(*args)
        self.assertEqual(result.returncode, 1, result)  # a crash is negative
        self.assertEqual(result.stdout, "")
        self.assertRegex(result.stderr, r"\Athreegate: [^\n]+\n\Z")
        self.assertIn(message, result.stderr)

    def test_bad_arguments(self):
        search, target = "number of search qubits must be", "target must be"
        cases = [
            ((), "usage"), ((5,), "usage"), ((5, 19, 1), "usage"),
            ((5, 19, "--save"), "usage"), ((5, 19, "--svae", "x"), "usage"),
            ((5, 19, "--save", "x", "y"), "usage"),
            ((1, 0), search), ((11, 0), search), ((0, 0), search),
            ((-5, 1), search), (("five", 1), search), (("", 1), search),
            (("5x", 1), search), (("5.0", 1), search), (("+5", 1), search),
            ((2**64 + 5, 1), search),
            ((5, 32), target), ((2, 4), target), ((10, 1024), target),
            ((5, -1), target), ((5, "x"), target), ((5, ""), target),
            ((5, "1 "), target), ((5, 2**64), target), ((5, 2**64 + 1), target),
        ]
        for args, message in cases:
            with self.subTest(args=args):
                self.assert_error("--grover", *args, message=message)

    def test_bad_files(self):
        out = WORK / "bad.txt"
        self.assert_error("--grover", 5, 32, "--save", out, message="target must be")
        self.assertFalse(out.exists(), "a file was created")
        self.assert_error("--grover", 5, 1, "--save", WORK, message="cannot create")
        self.assert_error("--grover", 5, 1, "--save", WORK / "no" / "x",
                          message="cannot create")
        self.assert_error("--grover", 5, 1, "--save", "/dev/full",
                          message="cannot write")


# ---------------------------------------------------------------- test the tests

class BrokenCopies(unittest.TestCase):
    """Break the search on purpose and check that the tests above notice."""

    def run_suite_on_copy(self, old, new):
        """Returns (exit code, names of the failed tests)."""
        with changed_copy(old, new) as copy:
            result = subprocess.run(
                [sys.executable, __file__, "RightCurve", "AgainstQiskit",
                 "SavedCircuit", "Randomness", "BadInput"],
                env={**os.environ, "THREEGATE": str(copy)},
                capture_output=True, text=True)
        # An ERROR would mean the run itself went wrong, which proves nothing.
        errors = re.findall(r"^ERROR: .*", result.stderr, re.M)
        self.assertEqual(errors, [], result.stderr[-2000:])
        return result.returncode, sorted(
            set(re.findall(r"^FAIL: (\w+)", result.stderr, re.M)))

    def test_unchanged_copy_passes(self):
        code, failed = self.run_suite_on_copy("\nflip_zeros:\n", "\nflip_zeros:\n")
        self.assertEqual((code, failed), (0, []))

    def test_missing_x_gates_are_caught(self):
        """Without the X gates in the marking step, it marks 2^n - 1."""
        code, failed = self.run_suite_on_copy(
            "\nflip_zeros:\n", "\nflip_zeros:\n    ret\n")
        self.assertNotEqual(code, 0)
        self.assertIn("test_chance_after_every_round", failed)
        self.assertIn("test_300_runs", failed)
        report(f"[caught by {', '.join(failed)}] ")


# ---------------------------------------------------------------- n = 10

class BigGrover(unittest.TestCase):
    TOLERANCE = 1e-3

    def test_10_qubits(self):
        n = 10
        for target in [0, 777, 1023]:
            with self.subTest(target=target):
                start = time.time()
                text, num_qubits, gates = save(n, target)
                seconds = time.time() - start
                printed = read_output(text)
                state = state_of(num_qubits, gates)
                chance = chances(n, state)[target]
                dirty = np.sum(np.abs(state[2**n:]) ** 2)
                report(f"\n  target {target}: {len(gates)} gates on {num_qubits} "
                       f"qubits, {seconds:.1f} s\n"
                       f"    chance {chance:.6f}, printed {printed.chance:.6f}, "
                       f"formula {formula(n, ROUNDS[n]):.6f}\n"
                       f"    probability of a helper being 1: {dirty:.2g}\n")
                self.assertEqual((num_qubits, printed.qubits), (17, 17))
                self.assertEqual(printed.gates, len(gates))
                for value in (chance, printed.chance):
                    self.assertLessEqual(abs(value - formula(n, ROUNDS[n])),
                                         self.TOLERANCE)
                self.assertLess(dirty, 1e-6)


if __name__ == "__main__":
    arguments = sys.argv[1:]
    if arguments == ["--big"]:
        arguments = ["BigGrover"]
    elif not arguments:
        arguments = ["BuildingBlocks", "RightCurve", "AgainstQiskit", "SavedCircuit",
                     "Terminal", "Randomness", "BadInput", "BrokenCopies"]
    unittest.main(argv=[sys.argv[0], "-v", *arguments])
