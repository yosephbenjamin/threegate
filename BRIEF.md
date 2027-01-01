# Quantum simulator in pure x86-64 assembly: stage 1

## Goal

Build `threegate`, a state-vector quantum simulator written entirely in NASM for Linux x86-64. It uses no libc and no libraries, only raw syscalls. Stage 1 is done when its output matches Qiskit on every test below.

Correct first. Speed is stage 3.

## Scope

In stage 1:
- Gates: H, T and CNOT
- 1 to 28 qubits
- Reads a circuit from a text file
- Single thread, scalar or SSE2 instructions

Not in stage 1: AVX, threads, extra gates, measurement, noise, Grover's search, a user interface, or any benchmark against Qiskit. Don't add these, even if they look easy.

## Usage

    ./threegate circuit.txt            # prints the non-zero amplitudes
    ./threegate circuit.txt out.bin    # writes the full state to a file

Circuit format, one instruction per line. Blank lines and lines starting with `#` are ignored.

    qubits 2
    h 0
    cx 0 1
    t 1

`cx a b` means control `a`, target `b`.

## Fixed decisions

1. **State:** an array of 2^n complex numbers. Each is two float32 values, real then imaginary, so 8 bytes. 28 qubits is 2 GiB. Allocate it with the `mmap` syscall.
2. **Qubit order:** qubit 0 is the least significant bit of the index. This matches Qiskit.
3. **Start state:** index 0 is 1 + 0i and everything else is 0.
4. **Output file:** the raw array, little-endian, with no header.
5. **Gates:**
   - H on q: for each pair (i, j) where bit q of i is 0 and j = i + 2^q, set a_i' = (a_i + a_j)/√2 and a_j' = (a_i − a_j)/√2.
   - T on q: multiply every amplitude whose bit q is 1 by (1 + i)/√2.
   - CNOT(c, t): for each i with bit c = 1 and bit t = 0, swap a_i and a_(i + 2^t).
6. **Errors:** a bad file, an unknown gate, a qubit out of range, `cx` with control equal to target, or a qubit count outside 1 to 28 prints one clear line to stderr and exits with code 1. It must never crash.

## Files

    threegate.asm         the simulator
    Makefile              build, test, clean
    tests/reference.py    small NumPy simulator, written from the maths above
    tests/test_threegate.py   all the tests
    circuits/             a few example circuits
    README.md             short: what it is, how to build it, how to run it
    NOTES.md              progress log, for picking up in a new session

Comment the assembly so a student who knows basic programming can follow it. Say what each block does and which register holds what.

## Tests

Run everything with `make test`. Use a fixed random seed. Compare amplitudes directly, including global phase, with a maximum absolute difference of 1e-5.

1. **Single gates:** H, T and CNOT on every qubit, and every ordered control and target pair, for 1 to 5 qubits. Put a layer of H and T gates first so the state isn't trivial.
2. **Known answers:** a Bell state, a 5-qubit GHZ state, H twice gives back the start state, and T eight times does nothing.
3. **Random circuits:** 200 circuits, 1 to 12 qubits, up to 100 gates each. Compare with both `reference.py` and `qiskit.quantum_info.Statevector`.
4. **Total probability:** the sum of |a|² is within 1e-4 of 1 after every random circuit. Add it up in float64.
5. **Bad input:** each error case above exits with code 1 and prints a message.
6. **Test the tests:** build a temporary copy of the simulator with a wrong sign in the H gate, and confirm the suite fails on it. Then do the same with control and target swapped in CNOT. Never leave a broken copy behind.
7. **Big run:** 28 qubits, H on every qubit. Every amplitude should be about 2^-14. Run this as `make test-big`, separately from `make test`, and check free memory first. Read the output file in chunks, and delete it afterwards.

## How to work

1. This runs unattended. Nobody will answer questions. Read this file, write a short plan at the top of `NOTES.md`, then start. If something is unclear, pick the simplest option that fits this brief and record it in `NOTES.md`.
2. Build in this order: read the file, allocate the state, write the output, then H, T and CNOT. Test each piece before starting the next.
3. When something fails, find the smallest circuit that shows the problem, then use `gdb`. Don't rewrite whole sections by guesswork.
4. If the same bug survives three attempts, write what you know in `NOTES.md` and try one different approach. If that fails too, follow the stop rule.
5. Never loosen a tolerance, skip a test or change expected values to make a test pass. If you think a test is wrong, explain why in `NOTES.md`, leave it failing and follow the stop rule.
6. Don't use subagents.
7. Commit locally after each working piece, and update `NOTES.md` each time. Don't push anywhere.
8. Stay inside this folder. Everything you need is already installed. Don't install anything or use sudo. If a tool is missing, follow the stop rule.

## Done when

- `make test` passes in full
- `make test-big` passes
- `file threegate` shows a statically linked binary, and the stripped size is reported (aim for under 8 KB)
- The real output of both test commands is printed in the session and saved in `RESULTS.md`
- Everything is committed

Then stop. Don't start stage 2.

## Stop rule

Stop early if a bug survives the different approach in step 4, a tool is missing, or a test looks wrong. Write `STOPPED.md` with the smallest failing circuit, what you tried and your best guess at the cause. Commit it and finish. An honest stop is a fine result. A faked pass is not.
