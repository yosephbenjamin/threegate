<!-- A draft. It has not been posted anywhere. -->

# Statevector simulation in single precision is about 12 times slower when amplitudes become denormal

### Informations

- **Qiskit Aer version**: 0.18.4 (wheel from PyPI)
- **Qiskit version**: 2.6.3
- **Python version**: 3.14.4
- **Operating system**: Ubuntu 26.04 on WSL2, x86-64
- **Processor**: Intel Core Ultra 5 125H

### What is the current behavior?

With `precision="single"`, the statevector method gets much slower when the state holds many denormal numbers
(below about 1.2e-38). The processor handles arithmetic on those in slow microcode.

**Double precision isn't affected** in either circuit I tried: the times are the same with and without denormals
treated as zero. Its limit is about 2.2e-308, which is much harder to reach. As double is Aer's default, this only
concerns people who choose single precision.

### Steps to reproduce the problem

```python
"""Single precision is about 12 times slower when amplitudes become denormal."""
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
    times = [simulator.run(circuit).result().results[0].time_taken for _ in range(5)]
    return sorted(times)[2] * 1000              # the median


for precision in ("single", "double"):
    for angle in (1.0, 2e-5):                   # the same gates, only the angle differs
        print(f"{precision}, angle {angle:g}: {milliseconds(precision, angle):,.0f} ms")
```

Each pair runs the same gates, and only the rotation angle differs. Output on my machine:

```
single, angle 1: 421 ms
single, angle 2e-05: 4,959 ms
double, angle 1: 342 ms
double, angle 2e-05: 342 ms
```

To check the cause, I ran the same script with flush-to-zero and denormals-are-zero (FTZ and DAZ, two bits in the
MXCSR register) switched on in Aer's job thread before the first run. The slow case went away and nothing else
changed:

| time in ms, 1 thread, median of 5 | normal | FTZ and DAZ on |
|---|---|---|
| single, angle 1 | 421 | 422 |
| **single, angle 2e-5** | **4,959** | **423** |
| double, angle 1 | 342 | 343 |
| double, angle 2e-5 | 342 | 346 |

It also happens in a circuit that wasn't made for this: Grover's search on 17 qubits, compiled to 29,560 H, T and CNOT
gates. There the denormals are rounding leftovers in amplitudes that should be exactly 0. After a quarter of the
gates they are 34% of all the floats in the single-precision state. In double precision I found none, either there or
at the end, and the smallest value that wasn't 0 was 2e-47.

| time in ms, 1 thread, median of 5 | normal | FTZ and DAZ on |
|---|---|---|
| **single** | **10,563** | **769** |
| double | 808 | 801 |

So for this circuit, choosing single precision makes the simulation 13 times slower than double.

### What is the expected behavior?

Single precision should take about the same time whatever the amplitudes are.

### Background: what changed in 0.10.4

Up to 0.10.3, `CMakeLists.txt` added `-ffast-math`. With GCC, that flag also switches on flush-to-zero when the library
is loaded. #1469 removed it, and 0.10.4 was the first release without it. The reason was a good one: the setting
leaked out of Aer and affected every other floating-point operation in the process. In #1461 it showed up as NumPy
warnings that the smallest subnormal is zero.

The benchmarks in #1469 (RealAmplitudes and QuantumVolume) showed no regression. My guess is that those circuits make
few denormals. I also expect that 0.10.3 on Linux doesn't have this slowdown, but I haven't tested that version.

### Suggested solutions

I'm not asking for `-ffast-math` back. Aer could switch the two bits on only while it simulates, and put the old value
back afterwards. Then nothing leaks into user code:

```cpp
// Treats denormals as zero on this thread, until the end of the scope.
class FlushDenormals {
public:
  FlushDenormals() : saved_(_mm_getcsr()) { _mm_setcsr(saved_ | 0x8040); }
  ~FlushDenormals() { _mm_setcsr(saved_); }
  FlushDenormals(const FlushDenormals &) = delete;
  FlushDenormals &operator=(const FlushDenormals &) = delete;

private:
  unsigned int saved_;
};
```

- **Every thread needs it.** The setting belongs to one thread, so the OpenMP threads need the guard too, inside the
  parallel regions. They outlive a run, so they have to restore it as well.
- **It also restores after an exception**, because the destructor does it.
- **Results can change slightly.** Amplitude parts below about 1.2e-38 become exactly 0. It could be limited to single
  precision, since double gained nothing here.
- **Other processors need their own version.** This one is for x86. On ARM the matching bit is FZ in the FPCR
  register.

This class is only a sketch. I haven't compiled it or tried it inside Aer. What I measured is the effect of the two bits
themselves, set from outside before the first run and never restored.
