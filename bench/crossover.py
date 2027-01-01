"""From how many qubits do all cores beat one thread? Writes crossover.txt.

    python bench/crossover.py

The answer is THREADED_FROM in threegate.asm. For each size it times random
circuits of 200 and 2,000 gates, and the searches with n = 8 to 10, with one
thread and with all cores, taking turns in a new order every round.
"""

import os
import random
import statistics
import subprocess

from bench import BENCH, NEW, SEED, WORK, power

RUNS = 9
CORES = len(os.sched_getaffinity(0))


def random_circuit(path, n, count):
    """H on every qubit, then H, T and CNOT. Half of the T gates are in runs."""
    rng = random.Random(SEED + n)
    lines = [f"h {q}" for q in range(n)]
    while len(lines) < count:
        gate = rng.choice(["h", "t", "cx"])
        qubits = rng.sample(range(n), 2 if gate == "cx" else 1)
        length = rng.randint(2, 9) if gate == "t" and rng.random() < 0.5 else 1
        lines += [" ".join([gate, *map(str, qubits)])] * length
    path.write_text("\n".join([f"qubits {n}", *lines[:count]]) + "\n")


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    circuits = []
    for count in (200, 2000):
        for n in range(12, 23):
            path = WORK / f"cross-{n}-{count}.txt"
            random_circuit(path, n, count)
            circuits.append((f"random, {count} gates", n, path))
    for n in (8, 9, 10):
        path = WORK / f"cross-search-{n}.txt"
        subprocess.run([NEW, "--grover", str(n), "1", "--save", path], check=True,
                       stdout=subprocess.DEVNULL)
        circuits.append((f"search, n = {n}", 2 * n - 3, path))

    lines = [f"Power: {power()}. Median of {RUNS} runs in ms (shortest to longest).",
             f"{'circuit':<22}{'qubits':>6}{'1 thread':>28}{f'all {CORES} cores':>28}   faster"]
    print("\n".join(lines), flush=True)
    order = random.Random(SEED)
    for title, n, path in circuits:
        times = {1: [], CORES: []}
        for number in range(RUNS + 1):                  # the first is a warm-up
            turns = list(times)
            order.shuffle(turns)
            for threads in turns:
                result = subprocess.run([NEW, path, "--bench", "--threads", str(threads)],
                                        capture_output=True, text=True, check=True)
                if number:
                    times[threads].append(float(result.stdout))
        cells = [f"{statistics.median(t):,.1f} ({min(t):,.1f} to {max(t):,.1f})"
                 for t in times.values()]
        ratio = statistics.median(times[1]) / statistics.median(times[CORES])
        winner = f"all cores, {ratio:.2f} x" if ratio > 1 else f"1 thread, {1 / ratio:.2f} x"
        lines.append(f"{title:<22}{n:>6}{cells[0]:>28}{cells[1]:>28}   {winner}")
        print(lines[-1], flush=True)
    (BENCH / "crossover.txt").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
