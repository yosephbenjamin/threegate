"""Do denormals slow Aer down in the search?

    python bench/aer_denormals.py                single precision, 1 thread and
                                                 all cores: aer_denormals.txt
    python bench/aer_denormals.py --precision    1 thread, single and double
                                                 precision: aer_precision.txt
    python bench/aer_denormals.py --best         all three circuits, threegate
                                                 against Aer in each setting that
                                                 could be its best: aer_best.txt

Aer never changes how the processor treats denormals. So this runs the search
of the benchmark in Aer twice: with the normal setting, and with denormals
treated as zero, the setting threegate uses. Everything else is as in bench.py.

The setting (MXCSR) belongs to a thread, and new threads inherit it. Aer runs
its jobs in one thread, which starts Aer's others. So each combination gets a
process of its own, and the setting is made in that thread before the first job.
Two checks show that it works: the time of a multiplication of denormals in
that same thread, and the number of denormals in Aer's state, after a quarter of
the gates and at the end.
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

from bench import (BENCH, NEW, RUNS, SEED, WORKLOADS, make_circuits, memory, path_of,
                   power, run_threegate)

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


def worker(name, threads, precision, setting):
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator
    from qiskit_aer.jobs import utils

    write, read = mxcsr_functions()
    real, cplx = {"single": ("<f4", "<c8"), "double": ("<f8", "<c16")}[precision]
    limit = np.finfo(real).tiny             # anything smaller is a denormal

    def in_aer_thread(function, *args):
        return utils.DEFAULT_EXECUTOR.submit(function, *args).result()

    def multiply_denormals():
        tiny = np.full(2**20, limit / 100, real)
        out = np.empty_like(tiny)
        start = time.perf_counter()
        for _ in range(20):
            np.multiply(tiny, tiny.dtype.type(0.7), out=out)
        return (time.perf_counter() - start) * 1000

    before = in_aer_thread(read)
    in_aer_thread(write, setting)
    simulator = AerSimulator(method="statevector", precision=precision,
                             max_parallel_threads=threads)
    lines = path_of(name).read_text().split("\n")
    gates = [line.split() for line in lines[1:-1]]

    def build(count):
        circuit = QuantumCircuit(int(lines[0].split()[1]))
        for gate, *qubits in gates[:count]:
            getattr(circuit, gate)(*map(int, qubits))
        return circuit

    def look_at_state(count):
        """(denormals, smallest number that is not 0) after the first gates."""
        circuit = build(count)
        circuit.save_statevector()
        state = simulator.run(circuit, shots=1).result().data(0)["statevector"]
        size = np.abs(np.asarray(state).astype(cplx).view(real))
        size = size[size > 0]
        return int(np.count_nonzero(size < limit)), float(size.min())

    circuit = build(len(gates))
    circuit.save_amplitudes([0])

    for request in sys.stdin:
        if request == "run\n":
            result = simulator.run(circuit, shots=1).result()
            assert result.success
            print(json.dumps(result.to_dict()["results"][0]["time_taken"] * 1000), flush=True)
            continue
        if request == "setting\n":
            print(json.dumps(in_aer_thread(read)), flush=True)
            continue
        print(json.dumps({
            "before": before, "after": in_aer_thread(read),
            "multiply_ms": in_aer_thread(multiply_denormals),
            "quarter": look_at_state(len(gates) // 4), "end": look_at_state(len(gates)),
            "floats": 2 ** circuit.num_qubits * 2}), flush=True)


def start(name, threads, precision, setting):
    return subprocess.Popen(
        [sys.executable, __file__, "--worker", name, str(threads), precision, str(setting)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def ask(process, request):
    process.stdin.write(request + "\n")
    process.stdin.flush()
    return json.loads(process.stdout.readline())


def best_settings():
    """threegate against Aer in every setting that could be its best."""
    make_circuits()
    lines = ["threegate against Aer in the settings that could be its best. "
             f"Power: {power()} at the start.",
             f"Median of {RUNS} runs after one warm-up (shortest to longest)."]
    random_settings = {
        "Aer, single, denormals as zero, all cores": (0, "single", ZERO),
        "Aer, double, all cores": (0, "double", NORMAL)}
    settings = {
        "grover": {
            "Aer, single, denormals as zero, 1 thread": (1, "single", ZERO),
            "Aer, double, 1 thread": (1, "double", NORMAL),
            "Aer, double, all cores": (0, "double", NORMAL)},
        "random": random_settings, "large": random_settings}
    order = random.Random(SEED)
    for name, choices in settings.items():
        title, n, _ = WORKLOADS[name]
        assert memory()[0] > 2**n * 16 * 4, "not enough free memory"
        processes = {key: start(name, *choice) for key, choice in choices.items()}
        times = {"threegate": [], **{key: [] for key in processes}}
        for number in range(RUNS + 1):                  # the first is a warm-up
            turns = list(times)
            order.shuffle(turns)
            for key in turns:
                ms = ask(processes[key], "run") if key in processes else run_threegate(NEW, name)
                if number:
                    times[key].append(ms)
        medians = {key: statistics.median(ms) for key, ms in times.items()}
        lines += ["", title]
        for key, ms in times.items():
            note = ""
            if key in processes:
                assert ask(processes[key], "setting") == choices[key][2]
                processes[key].stdin.close()
                processes[key].wait()
                note = f"  {medians[key] / medians['threegate']:.1f} times threegate"
            lines.append(f"  {key:<42}{medians[key]:>7,.0f} ms  "
                         f"({min(ms):,.0f} to {max(ms):,.0f}){note}")
        print("\n".join(lines[-len(times) - 1:]), flush=True)
    lines += ["", f"Power at the end: {power()}"]
    (BENCH / "aer_best.txt").write_text("\n".join(lines) + "\n")


def main(by_precision):
    make_circuits()
    started = power()
    processes = {}
    if by_precision:
        kinds = [("single precision", 1, "single"), ("double precision", 1, "double")]
        what, file = "on 1 thread", "aer_precision.txt"
    else:
        kinds = [("1 thread", 1, "single"), ("all cores", 0, "single")]
        what, file = "in single precision", "aer_denormals.txt"
    for label, threads, precision in kinds:
        for name, setting in SETTINGS.items():
            processes[label, name] = start("grover", threads, precision, setting)

    times = {key: [] for key in processes}
    order = random.Random(SEED)
    for number in range(RUNS + 1):                      # the first is a warm-up
        turns = list(processes)
        order.shuffle(turns)
        for key in turns:
            ms = ask(processes[key], "run")
            print(f"  {'warm-up' if not number else f'round {number}'}: "
                  f"Aer, {', '.join(key)}: {ms:,.0f} ms", flush=True)
            if number:
                times[key].append(ms)

    lines = [f"The search of the benchmark in Aer, {what}. Power: {started} at the start, "
             f"{power()} at the end.",
             f"Median of {RUNS} runs after one warm-up (shortest to longest)."]
    for key, ms in times.items():
        check = ask(processes[key], "check")
        lines += [
            f"  Aer, {', '.join(key):<36}{statistics.median(ms):>8,.0f} ms  "
            f"({min(ms):,.0f} to {max(ms):,.0f})",
            f"      setting 0x{check['before']:04X} before, 0x{check['after']:04X} after the "
            f"runs; multiplying denormals took {check['multiply_ms']:.0f} ms",
            f"      denormals: {check['quarter'][0]:,} of {check['floats']:,} floats after a "
            f"quarter of the gates, {check['end'][0]:,} at the end",
            f"      smallest number that is not 0: {check['quarter'][1]:.1e} and "
            f"{check['end'][1]:.1e}"]
        processes[key].stdin.close()
        processes[key].wait()
    text = "\n".join(lines) + "\n"
    (BENCH / file).write_text(text)
    print("\n" + text)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker(sys.argv[2], int(sys.argv[3]), sys.argv[4], int(sys.argv[5]))
    elif sys.argv[1:] == ["--best"]:
        best_settings()
    elif sys.argv[1:] in ([], ["--precision"]):
        main(by_precision=bool(sys.argv[1:]))
    else:
        raise SystemExit(__doc__)
