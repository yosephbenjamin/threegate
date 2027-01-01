# Quantum simulator in pure x86-64 assembly: stage 2

Stage 1 is finished: `threegate` runs H, T and CNOT and matches Qiskit. Read `NOTES.md` first, then this file.

## Goal

Run Grover's search inside `threegate` and show it happening in the terminal. Someone with no physics should see one bar grow until it towers over the rest.

The point of the project is that the whole search uses only the three gates we have. Don't add any gate to the simulator.

## Scope

In stage 2:
- A `--grover` mode, written in assembly, which builds its own gates
- A terminal picture of each step
- One random measurement at the end
- An option to save the generated circuit, so Qiskit can check it

Not in stage 2: AVX, threads, other algorithms, other oracles, or a graphical interface.

## Usage

    ./threegate --grover 5 19                  # 5 search qubits, looking for 19
    ./threegate --grover 5 19 --save out.txt   # also write the circuit in the stage 1 format

- The first number, n, is 2 to 10. The second, the target, is 0 to 2^n − 1.
- Anything else prints one clear line to stderr and exits with code 1.
- The stage 1 commands must behave exactly as before.

## Building blocks

Everything comes from H, T and CNOT:

- **T†** = T seven times
- **Z** = T four times
- **X** = H, Z, H
- **Toffoli(a, b, c)**, where `c` is the target, in this order:
  H c, CX b c, T† c, CX a c, T c, CX b c, T† c, CX a c, T b, T c, H c, CX a b, T a, T† b, CX a b
- **MCZ** on all n search qubits: H on qubit n−1, a multi-controlled X onto it, then H on it again
  - n = 2: the middle step is one CNOT
  - n = 3: the middle step is one Toffoli
  - n ≥ 4: a ladder of Toffolis with n−3 helper qubits, numbered from n upwards. The helpers start at 0, and running the ladder backwards returns them to 0

So n = 10 uses 17 qubits in total.

## The algorithm

1. H on every search qubit.
2. Repeat K times:
   - **Mark the target:** X on each search qubit where the target's bit is 0, then MCZ, then the same X gates again.
   - **Amplify it:** H then X on every search qubit, then MCZ, then X then H on every search qubit.
3. Measure.

Use this table for K. Don't compute it at run time.

| n | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|
| K | 1 | 2 | 3 | 4 | 6 | 8 | 12 | 17 | 25 |
| Chance of success | 1.0000 | 0.9453 | 0.9613 | 0.9992 | 0.9966 | 0.9956 | 0.9999 | 0.9994 | 0.9995 |

The exact chance after k rounds is sin²((2k+1)θ), where θ = arcsin(2^(−n/2)).

Overall signs may differ from a textbook. Only probabilities matter here.

## What it shows

One frame before the first round, and one after each round:

    Looking for 19 among 32 numbers, using only H, T and CNOT

    Round 2 of 4

      16 |#                                         |   1.3%
      17 |#                                         |   1.3%
      18 |#                                         |   1.3%
    > 19 |#########################                 |  60.2%
      20 |#                                         |   1.3%

(The layout matters here, not the exact digits.)

- For n ≤ 5, show every number. For n > 5, show the target with seven neighbours, then one line with the total for all the others.
- In a terminal, redraw in place with a pause of about half a second per round. When the output is piped, print the frames one after another with no pause and no escape codes.
- Finish with the measured number, the gate count, the total qubits and the number of tries an ordinary search needs on average, (2^n + 1)/2. Call the quantum figure "rounds". Don't claim that it ran faster, because a simulator doesn't.
- The measurement must be a real random draw from the final probabilities, using the `getrandom` syscall. Never just print the target.

## Tests

Add these to `make test`. All stage 1 tests must still pass, unchanged.

1. **Right curve:** for every n from 2 to 8, and for targets 0, 2^n − 1 and two others (every target when n ≤ 4), the chance of the target after each round is within 5e-4 of the formula.
2. **Qiskit agrees:** for n from 2 to 6, save the circuit, run it through Qiskit's `Statevector`, and compare the full final state with `./threegate` running the same saved file. Allow 2e-4 per amplitude. Also check that Qiskit's chance for the target matches the one `--grover` prints.
3. **Only three gates:** the saved file contains nothing but `qubits`, `h`, `t` and `cx` lines.
4. **Helpers are clean:** at the end, the total probability of any helper qubit being 1 is below 1e-6.
5. **Real randomness:** 300 runs with n = 3. The target should come up between 260 and 299 times. If it comes up 300 times, treat that as a failure and investigate.
6. **Bad input:** n of 1 and 11, a target that is too big, a negative target, missing numbers and words instead of numbers.
7. **Test the tests:** in a temporary copy, skip the X gates in the marking step, and confirm the suite fails.

Add `make test-grover-big` for n = 10. The final chance must be within 1e-3 of the formula. It runs about 31,000 gates on 17 qubits, so a few seconds is normal.

## How to work

1. This runs unattended. Write a short plan in `NOTES.md`, then start. If something is unclear, pick the simplest option that fits and record it.
2. Build in this order: X and Toffoli, then MCZ, then one round, then the full search, then the display. Test each before moving on.
3. When something fails, find the smallest n that shows it, then use `gdb`.
4. If the same bug survives three attempts, try one different approach. If that fails too, follow the stop rule.
5. Never loosen a tolerance, skip a test or change expected values to get a pass. If a test looks wrong, explain why in `NOTES.md` and follow the stop rule.
6. No subagents. No installs, no sudo, no pushing. Stay in this folder.
7. Commit after each working piece.

## Done when

- `make test`, `make test-big` and `make test-grover-big` all pass
- The stripped size is reported (aim for under 8 KB)
- The real test output and the full text of one `./threegate --grover 5 19` run are printed in the session and saved in `RESULTS-2.md`
- `README.md` shows the Grover command near the top
- Everything is committed

Then stop. Don't start stage 3.

## Stop rule

Write `STOPPED.md` with the smallest failing case, what you tried and your best guess at the cause. Commit it and finish. An honest stop is a fine result. A faked pass is not.
