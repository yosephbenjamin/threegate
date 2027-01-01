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
