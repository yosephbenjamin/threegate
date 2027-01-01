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
