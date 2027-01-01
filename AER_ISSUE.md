# Single-precision statevector is about 12 times slower when amplitudes become denormal

### Informations

- **Qiskit Aer version**: 0.18.4 (wheel from PyPI)
- **Qiskit version**: 2.6.3
- **Python version**: 3.14.4
- **Operating system**: Ubuntu 26.04 on WSL2, x86-64
- **Processor**: Intel Core Ultra 5 125H

### What is the current behavior?

With `precision="single"`, the statevector method gets much slower when many amplitudes are denormal (below about 1.2e-38). Double precision, the default, isn't affected in the circuits I tried.

### Steps to reproduce the problem

```python
from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator


def milliseconds(precision, angle):
    circuit = QuantumCircuit(18)
    for _ in range(20):                         # Ising model, 20 time steps
        circuit.rx(angle, range(18))
        for q in range(17):
            circuit.rzz(0.1, q, q + 1)
    circuit.save_amplitudes([0])
    simulator = AerSimulator(method="statevector", precision=precision,
                             max_parallel_threads=1)
    return simulator.run(circuit).result().results[0].time_taken * 1000


cases = [(p, a) for p in ("single", "double") for a in (1.0, 2e-5)]
times = {case: [] for case in cases}
for _ in range(5):                              # take turns, so drift hits every case
    for case in cases:
        times[case].append(milliseconds(*case))
for (precision, angle), t in times.items():
    print(f"{precision}, angle {angle:g}: {sorted(t)[2]:,.0f} ms")
```

Each pair runs the same gates, and only the rotation angle differs.

| median of 5, 1 thread | Core Ultra 5 125H | Xeon 2.10 GHz (cloud VM, Python 3.12) |
|---|---|---|
| single, angle 1 | 420 ms | 563 ms |
| **single, angle 2e-5** | **5,030 ms** | **6,659 ms** |
| double, angle 1 | 344 ms | 476 ms |
| double, angle 2e-5 | 343 ms | 476 ms |

To check the cause, I switched on flush-to-zero and denormals-are-zero in Aer's job thread before the first run. In a separate run of the same circuits on the laptop, the slow case dropped from 4,959 ms to 423 ms, and the other three barely changed.

I first hit this with an ordinary circuit, Grover's search on 17 qubits in H, T and CNOT gates. It took 10,563 ms in single precision, 808 ms in double, and 769 ms in single with the two flags on. The denormals there are rounding leftovers in amplitudes that should be exactly 0.

### What is the expected behavior?

Single precision should take about the same time whatever the amplitudes are.

### Suggested solutions

Before 0.10.4, Aer was built with `-ffast-math`, which with GCC also turns on flush-to-zero when the library loads. #1469 removed it for a good reason: the setting leaked into the rest of the process (#1461). So I'd expect older versions not to have this slowdown, but I couldn't test that.

I'm not suggesting bringing `-ffast-math` back. Aer could turn the two flags on only while it simulates, on every thread it uses, and restore the old value afterwards. It could be limited to single precision. Amplitude parts below about 1.2e-38 would become exactly 0.

I found this while benchmarking a small simulator of my own, and used Claude Code to track down the cause. I've run the script above myself.
