"""A small state-vector simulator in NumPy, used to check threegate.

Written straight from the gate formulas in BRIEF.md, in double precision.
It never looks at the assembly or at Qiskit, so the three can disagree.

A circuit is a list of tuples: ("h", q), ("t", q) or ("cx", control, target).
"""

import numpy as np


def simulate(num_qubits, gates):
    """Return the final state as an array of 2**num_qubits complex numbers."""
    index = np.arange(2**num_qubits)
    state = np.zeros(2**num_qubits, dtype=np.complex128)
    state[0] = 1

    for name, *qubits in gates:
        if name == "h":
            bit = 2 ** qubits[0]
            i = index[index & bit == 0]  # every index where the qubit is 0
            j = i + bit                  # its partner, where the qubit is 1
            a_i, a_j = state[i], state[j]
            state[i] = (a_i + a_j) / np.sqrt(2)
            state[j] = (a_i - a_j) / np.sqrt(2)
        elif name == "t":
            bit = 2 ** qubits[0]
            state[index & bit != 0] *= (1 + 1j) / np.sqrt(2)
        elif name == "cx":
            control, target = 2 ** qubits[0], 2 ** qubits[1]
            i = index[(index & control != 0) & (index & target == 0)]
            j = i + target
            state[i], state[j] = state[j], state[i]
        else:
            raise ValueError(f"unknown gate {name!r}")
    return state
