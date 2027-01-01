"""Compare threegate with Qiskit Aer. Run it with `make bench`.

    python bench/bench.py            run everything (10 to 20 minutes)
    python bench/bench.py --chart    only draw the chart again from results.json

What is timed: only the simulation. threegate reports the time for its gates
(--bench); Aer reports the time it spent on the circuit (`time_taken` of the
experiment). Starting Python, building the circuit and reading files are left out.

Writes bench/results.json (every single time), bench/results.txt (the table)
and bench/chart.png.
"""

import json
import os
import platform
import random
import select
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
WORK = ROOT / "build" / "bench"
NEW, OLD = ROOT / "threegate", BENCH / "old" / "qsim"

SEED = 20270101
RUNS = 5                     # timed runs, after one warm-up
LIMIT = 120                  # seconds for one run

# name: (title for the chart, qubits, largest allowed difference to Aer)
# Random circuits: 1e-5, as in all the tests. The search is about 30,000 gates
# in single precision, so it gets the 2e-4 that stage 2 already used for it.
WORKLOADS = {
    "grover": ("Grover's search: 17 qubits, 29,560 gates", 17, 2e-4),
    "random": ("Random circuit: 24 qubits, 200 gates", 24, 1e-5),
    "large": ("Random circuit: 26 qubits, 200 gates", 26, 1e-5),
}
CONTENDERS = ["threegate stage 2", "threegate now, 1 thread", "threegate now, all cores",
              "Aer, 1 thread", "Aer, all cores"]


# ---------------------------------------------------------------- the circuits

def make_circuits():
    WORK.mkdir(parents=True, exist_ok=True)
    subprocess.run([NEW, "--grover", "10", "700", "--save", path_of("grover")],
                   check=True, stdout=subprocess.DEVNULL)
    for name in ("random", "large"):
        n = WORKLOADS[name][1]
        rng = random.Random(SEED)
        lines = [f"qubits {n}"]
        for _ in range(200):
            gate = rng.choice(["h", "t", "cx"])
            qubits = rng.sample(range(n), 2 if gate == "cx" else 1)
            lines.append(" ".join([gate, *map(str, qubits)]))
        path_of(name).write_text("\n".join(lines) + "\n")


def path_of(name):
    return WORK / f"{name}.txt"


# ---------------------------------------------------------------- Aer

def aer_worker(threads):
    """Runs in a process of its own and answers one request per line.

    The process stays alive between runs, so that Aer's warm-up counts.
    """
    from qiskit import QuantumCircuit
    from qiskit_aer import AerSimulator

    # Everything else keeps its default. 0 threads means all cores.
    simulator = AerSimulator(method="statevector", precision="single",
                             max_parallel_threads=threads)

    def build(name):
        lines = path_of(name).read_text().split("\n")
        circuit = QuantumCircuit(int(lines[0].split()[1]))
        for line in lines[1:-1]:
            gate, *qubits = line.split()
            getattr(circuit, gate)(*map(int, qubits))
        return circuit

    circuits = {}
    for request in sys.stdin:
        request = json.loads(request)
        name = request["circuit"]
        if "state" in request:       # not timed: save the final state
            circuit = build(name)
            circuit.save_statevector()
            state = simulator.run(circuit, shots=1).result().data(0)["statevector"]
            np.asarray(state).astype("<c8").tofile(request["state"])
            print(json.dumps({}), flush=True)
            continue
        if name not in circuits:
            # Aer drops every gate that cannot change a result, so without any
            # result it would run nothing. Asking for one amplitude is the
            # cheapest way to make it run the whole circuit.
            circuits[name] = build(name)
            circuits[name].save_amplitudes([0])
        # run() takes the circuit as it is: the transpiler is not used.
        result = simulator.run(circuits[name], shots=1).result()
        if not result.success:
            raise RuntimeError(result.status)
        experiment = result.to_dict()["results"][0]
        print(json.dumps({"ms": experiment["time_taken"] * 1000,
                          "threads": experiment["metadata"]["parallel_state_update"]}),
              flush=True)


class Aer:
    def __init__(self, threads):
        self.threads, self.process = threads, None

    def ask(self, limit=None, **request):
        """Send a request. Returns the answer, or None if it took too long."""
        if self.process is None:
            self.process = subprocess.Popen(
                [sys.executable, __file__, "--aer-worker", str(self.threads)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.process.stdin.write(json.dumps(request) + "\n")
        self.process.stdin.flush()
        if limit and not select.select([self.process.stdout], [], [], limit)[0]:
            self.stop()
            return None
        answer = self.process.stdout.readline()
        if not answer:
            raise RuntimeError("Aer stopped")
        return json.loads(answer)

    def stop(self):
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process = None


# ---------------------------------------------------------------- one run

def run_threegate(binary, name, *options):
    """Milliseconds for one run, or None if it was over the limit."""
    try:
        result = subprocess.run([binary, path_of(name), "--bench", *options],
                                capture_output=True, text=True, check=True,
                                timeout=LIMIT)
    except subprocess.TimeoutExpired:
        return None
    return float(result.stdout)


def run_aer(aer, name):
    answer = aer.ask(LIMIT, circuit=name)
    return answer and answer["ms"]


# ---------------------------------------------------------------- checks

def memory():
    """(free memory, used swap) in bytes."""
    values = {}
    for line in open("/proc/meminfo"):
        key, value = line.split(":")
        values[key] = int(value.split()[0]) * 1024
    return values["MemAvailable"], values["SwapTotal"] - values["SwapFree"]


def power():
    """Such as "on mains, Charging 80%": on battery a laptop may run slower."""
    supplies = Path("/sys/class/power_supply")
    online = [f.read_text().strip() for f in supplies.glob("*/online")]
    source = "unknown" if not online else "on mains" if "1" in online else "on battery"
    for battery in supplies.glob("*/capacity"):
        status = (battery.parent / "status").read_text().strip()
        return f"{source}, {status} {battery.read_text().strip()}%"
    return f"{source}, no battery"


def check_state(name, aer):
    """The final states of Aer and threegate must agree. Returns the differences."""
    _, n, tolerance = WORKLOADS[name]
    theirs, ours = WORK / "aer.bin", WORK / "ours.bin"
    differences = {}
    try:
        aer.ask(circuit=name, state=str(theirs))
        for label, command in [("threegate stage 2", [OLD]),
                               ("threegate now, 1 thread", [NEW, "--threads", "1"]),
                               ("threegate now, all cores", [NEW])]:
            subprocess.run([command[0], path_of(name), ours, *command[1:]], check=True)
            a = np.memmap(theirs, "<c8", "r")
            b = np.memmap(ours, "<c8", "r")
            assert len(a) == len(b) == 2**n
            worst = max(float(np.max(np.abs(a[i:i + 2**22] - b[i:i + 2**22])))
                        for i in range(0, 2**n, 2**22))
            largest = max(float(np.max(np.abs(a[i:i + 2**22])))
                          for i in range(0, 2**n, 2**22))
            del a, b
            differences[label] = worst
            verdict = "ok" if worst <= tolerance else "DIFFERENT"
            print(f"  state of {label} against Aer: largest difference {worst:.2g} "
                  f"(limit {tolerance:g}, largest amplitude {largest:.2g}) {verdict}",
                  flush=True)
            if not worst <= tolerance:
                raise SystemExit("The states do not agree, so there is no comparison.")
    finally:
        theirs.unlink(missing_ok=True)
        ours.unlink(missing_ok=True)
    return differences


# ---------------------------------------------------------------- everything

def measure():
    import qiskit
    import qiskit_aer

    make_circuits()
    cores = len(os.sched_getaffinity(0))
    model = next(line.split(":")[1].strip() for line in open("/proc/cpuinfo")
                 if line.startswith("model name"))
    results = {
        "date": time.strftime("%Y-%m-%d"), "processor": model, "cores": cores,
        "kernel": platform.release(), "python": platform.python_version(),
        "qiskit": qiskit.__version__, "aer": qiskit_aer.__version__,
        "power_at_start": power(), "runs": RUNS, "limit_seconds": LIMIT, "workloads": {},
    }
    print(f"{model}, {cores} logical cores, Qiskit {qiskit.__version__}, "
          f"Aer {qiskit_aer.__version__}", flush=True)

    order = random.Random(SEED)
    for name, (title, n, _) in WORKLOADS.items():
        free, swap_before = memory()
        # The state check needs the most: Aer's state, its copy for Python in
        # double precision, and some room.
        needed = 2**n * 8 * 6
        print(f"\n{title}\n  free memory {free / 2**30:.1f} GiB, "
              f"needed {needed / 2**30:.1f} GiB", flush=True)
        if free < needed:
            print("  skipped: not enough free memory", flush=True)
            results["workloads"][name] = {"skipped": "not enough free memory"}
            continue

        checker = Aer(0)
        differences = check_state(name, checker)
        checker.stop()
        one, all_cores = Aer(1), Aer(0)
        run = {
            "threegate stage 2": lambda: run_threegate(OLD, name),
            "threegate now, 1 thread": lambda: run_threegate(NEW, name, "--threads", "1"),
            "threegate now, all cores": lambda: run_threegate(NEW, name),
            "Aer, 1 thread": lambda: run_aer(one, name),
            "Aer, all cores": lambda: run_aer(all_cores, name),
        }
        times = {contender: [] for contender in CONTENDERS}
        warm_up, over = {}, set()
        # Every round runs each contender once, in a new order, so that the
        # heat of the laptop affects all of them alike.
        for number in range(RUNS + 1):
            shuffled = CONTENDERS[:]
            order.shuffle(shuffled)
            for contender in shuffled:
                if contender in over:
                    continue
                ms = run[contender]()
                if ms is None:
                    over.add(contender)
                elif number == 0:
                    warm_up[contender] = ms
                else:
                    times[contender].append(ms)
                shown = "over the limit" if ms is None else f"{ms:.1f} ms"
                print(f"  {'warm-up' if number == 0 else f'round {number}'}: "
                      f"{contender}: {shown}", flush=True)
        one.stop()
        all_cores.stop()
        swapped = memory()[1] - swap_before
        print(f"  swap used during this workload: {max(swapped, 0) / 2**20:.0f} MiB")
        results["workloads"][name] = {
            "title": title, "times_ms": times, "warm_up_ms": warm_up,
            "over_limit": sorted(over), "largest_difference_to_aer": differences,
            "median_ms": {c: None if c in over else statistics.median(times[c])
                          for c in CONTENDERS},
        }
    results["power_at_end"] = power()
    (BENCH / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    return results


def milliseconds(ms):
    if ms is None:
        return "over 2 min"
    return f"{ms:,.0f} ms"


def table(results):
    lines = [f"{results['date']}, {results['processor']}, {results['cores']} logical "
             f"cores, Qiskit {results['qiskit']}, Aer {results['aer']}",
             f"Power: {results['power_at_start']} at the start; "
             f"{results['power_at_end']} at the end",
             f"Median of {results['runs']} runs after one warm-up (shortest to longest).", ""]
    for name, workload in results["workloads"].items():
        lines.append(WORKLOADS[name][0])
        if "skipped" in workload:
            lines += [f"  skipped: {workload['skipped']}", ""]
            continue
        for contender in CONTENDERS:
            median, times = workload["median_ms"][contender], workload["times_ms"][contender]
            spread = f"({min(times):,.0f} to {max(times):,.0f})" if median else ""
            lines.append(f"  {contender:<26}{milliseconds(median):>12}  {spread}".rstrip())
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- the chart

def chart(results):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cream, ink, soft, grid = "#FBF6E9", "#2B2820", "#6B6557", "#E3DBC6"
    # One colour for each program; the name next to each bar says the rest.
    colours = ["#8F897B", "#257DE0", "#257DE0", "#F47230", "#F47230"]
    plt.rcParams["font.family"] = "serif"
    workloads = {k: w for k, w in results["workloads"].items() if "skipped" not in w}
    medians = [m for w in workloads.values() for m in w["median_ms"].values() if m]
    log = max(medians) / min(medians) > 20

    figure, axes = plt.subplots(figsize=(9, 7.2), dpi=160, facecolor=cream)
    axes.set_facecolor(cream)
    y, ticks, names = 0, [], []
    clear = {"facecolor": cream, "edgecolor": "none", "pad": 1.5}  # hides the grid
    left = 10 ** np.floor(np.log10(min(medians))) if log else 0
    for workload in workloads.values():
        axes.text(0, y, workload["title"], transform=axes.get_yaxis_transform(),
                  color=ink, fontsize=11.5, fontweight="bold", va="center",
                  bbox=clear)
        y += 1
        for contender, colour in zip(CONTENDERS, colours):
            ms = workload["median_ms"][contender]
            length = results["limit_seconds"] * 1000 if ms is None else ms
            axes.barh(y, length - left, left=left, height=0.72, color=colour,
                      hatch="//" if ms is None else None, edgecolor=cream, linewidth=0)
            axes.annotate(milliseconds(ms), (length, y), xytext=(5, 0),
                          textcoords="offset points", va="center",
                          color=ink, fontsize=10, bbox=clear)
            ticks.append(y)
            names.append(contender.replace(" stage 2", ", first version"))
            y += 1
        y += 0.7
    axes.set_yticks(ticks, names, fontsize=10, color=ink)
    axes.set_ylim(y - 0.9, -0.8)
    if log:
        axes.set_xscale("log")
    top = max([results["limit_seconds"] * 1000 if None in w["median_ms"].values() else 0
               for w in workloads.values()] + medians)
    axes.set_xlim(left, top * (4 if log else 1.18))
    axes.xaxis.set_major_formatter(lambda value, _: f"{value:,.0f}")
    axes.set_xlabel("Time in milliseconds, shorter is better"
                    + (" (log scale: each line is 10 times the one before)" if log else ""),
                    color=soft, fontsize=10)
    axes.grid(axis="x", color=grid, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(length=0, colors=soft)
    axes.minorticks_off()
    for label in axes.get_yticklabels():
        label.set_color(ink)
    for side in axes.spines.values():
        side.set_visible(False)
    figure.suptitle("The same circuit in threegate and in Qiskit Aer", x=0.02, ha="left",
                    color=ink, fontsize=15, fontweight="bold")
    source = {results[key].split(",")[0] for key in ("power_at_start", "power_at_end")}
    source = source.pop() + " power" if len(source) == 1 else "power source changed"
    figure.text(0.02, 0.925, f"Median of {results['runs']} runs, single precision, on an "
                f"{results['processor'].replace('(R)', '').replace('(TM)', '')} laptop"
                f", {source}", color=soft, fontsize=10)
    figure.text(0.02, 0.018, "One laptop, three circuits and only three gates. Aer is a "
                "general-purpose simulator; Google's qsim was not tested.\n"
                "Aer takes less time in other settings, most of all in the search: about "
                "3 to 5 times threegate's time at its best (see the README).\n"
                "Below 18 qubits, threegate uses one thread unless told otherwise.",
                color=soft, fontsize=9, linespacing=1.4)
    figure.tight_layout(rect=(0, 0.085, 1, 0.95))
    figure.savefig(BENCH / "chart.png", facecolor=cream)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--aer-worker"]:
        aer_worker(int(sys.argv[2]))
    else:
        if sys.argv[1:] == ["--chart"]:
            results = json.loads((BENCH / "results.json").read_text())
        else:
            results = measure()
        text = table(results)
        (BENCH / "results.txt").write_text(text)
        chart(results)
        print("\n" + text)
