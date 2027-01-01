"""Do denormals slow Aer down in the search? Writes aer_denormals.txt.

    python bench/aer_denormals.py

Aer never changes how the processor treats denormals. So this runs the search
of the benchmark in Aer twice: with the normal setting, and with denormals
treated as zero, the setting threegate uses. Everything else is as in bench.py.

The setting (MXCSR) belongs to a thread, and new threads inherit it. Aer runs
its jobs in one thread, which starts Aer's others. So each combination gets a
process of its own, and the setting is made in that thread before the first job.
Two checks show that it works: the time of a multiplication of denormals in
that same thread, and the number of denormals left in Aer's final state.
"""

import ctypes
import json
import mmap
import random
import statistics
import subprocess
import sys
import time

import numpy as np

from bench import BENCH, RUNS, SEED, make_circuits, path_of, power

NORMAL, ZERO = 0x1F80, 0x9FC0
SETTINGS = {"normal": NORMAL, "denormals as zero": ZERO}


def mxcsr_functions():
    """Two tiny machine code functions: ldmxcsr [rdi]; ret, and stmxcsr."""
    page = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
    page.write(b"\x0f\xae\x17\xc3" b"\x0f\xae\x1f\xc3")
    address = ctypes.addressof(ctypes.c_char.from_buffer(page))
    kind = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_uint32))
    load, store = kind(address), kind(address + 4)

    def write(value):
        load(ctypes.byref(ctypes.c_uint32(value)))

    def read():
        value = ctypes.c_uint32()
        store(ctypes.byref(value))
        return value.value & ~0x3F          # without the record of past events

    write.page = page                       # keep the memory alive
    return write, read


def worker(threads, setting):
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator
    from qiskit_aer.jobs import utils

    write, read = mxcsr_functions()

    def in_aer_thread(function, *args):
        return utils.DEFAULT_EXECUTOR.submit(function, *args).result()

    def multiply_denormals():
        tiny = np.full(2**20, 1e-40, np.float32)
        out = np.empty_like(tiny)
        start = time.perf_counter()
        for _ in range(20):
            np.multiply(tiny, np.float32(0.7), out=out)
        return (time.perf_counter() - start) * 1000

    before = in_aer_thread(read)
    in_aer_thread(write, setting)
    simulator = AerSimulator(method="statevector", precision="single",
                             max_parallel_threads=threads)
    lines = path_of("grover").read_text().split("\n")
    circuit = QuantumCircuit(int(lines[0].split()[1]))
    for line in lines[1:-1]:
        gate, *qubits = line.split()
        getattr(circuit, gate)(*map(int, qubits))
    with_state = circuit.copy()
    circuit.save_amplitudes([0])
    with_state.save_statevector()

    for request in sys.stdin:
        if request == "run\n":
            result = simulator.run(circuit, shots=1).result()
            assert result.success
            print(json.dumps(result.to_dict()["results"][0]["time_taken"] * 1000), flush=True)
            continue
        state = np.asarray(simulator.run(with_state, shots=1).result()
                           .data(0)["statevector"])
        size = np.abs(state.astype("<c8").view("<f4"))
        print(json.dumps({
            "before": before, "after": in_aer_thread(read),
            "multiply_ms": in_aer_thread(multiply_denormals),
            "denormals": int(np.count_nonzero((size > 0) & (size < 2.0**-126))),
            "floats": len(size), "type": str(state.dtype)}), flush=True)


def main():
    make_circuits()
    started = power()
    processes = {}
    for threads, label in ((1, "1 thread"), (0, "all cores")):
        for name, setting in SETTINGS.items():
            processes[label, name] = subprocess.Popen(
                [sys.executable, __file__, "--worker", str(threads), str(setting)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(key, request):
        process = processes[key]
        process.stdin.write(request + "\n")
        process.stdin.flush()
        return json.loads(process.stdout.readline())

    times = {key: [] for key in processes}
    order = random.Random(SEED)
    for number in range(RUNS + 1):                      # the first is a warm-up
        turns = list(processes)
        order.shuffle(turns)
        for key in turns:
            ms = ask(key, "run")
            print(f"  {'warm-up' if not number else f'round {number}'}: "
                  f"Aer, {', '.join(key)}: {ms:,.0f} ms", flush=True)
            if number:
                times[key].append(ms)

    lines = [f"The search of the benchmark in Aer. Power: {started} at the start, "
             f"{power()} at the end.",
             f"Median of {RUNS} runs after one warm-up (shortest to longest)."]
    for key, ms in times.items():
        check = ask(key, "check")
        lines += [
            f"  Aer, {', '.join(key):<30}{statistics.median(ms):>8,.0f} ms  "
            f"({min(ms):,.0f} to {max(ms):,.0f})",
            f"      setting 0x{check['before']:04X} before, 0x{check['after']:04X} after the "
            f"runs; multiplying denormals took {check['multiply_ms']:.0f} ms",
            f"      final state: {check['denormals']:,} of {check['floats']:,} floats are "
            f"denormals ({check['type']})"]
        processes[key].stdin.close()
        processes[key].wait()
    text = "\n".join(lines) + "\n"
    (BENCH / "aer_denormals.txt").write_text(text)
    print("\n" + text)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(int(sys.argv[2]), int(sys.argv[3]))
    else:
        main()
