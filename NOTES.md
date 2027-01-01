# Notes: progress log

## Plan

1. Read and check the circuit file, allocate the state, write the output. Test, commit.
2. Add H. Test, commit.
3. Add T. Test, commit.
4. Add CNOT. Test, commit.
5. Full test suite (single gates, known answers, random circuits, bad input, broken copies). Commit.
6. 28-qubit run, README, RESULTS.md. Commit, then stop. Stage 2 is not started.

## Decisions where the brief left room

- **Tests use `unittest`**, because pytest is not installed and nothing may be installed.
- **The file is processed twice**: once to check it, once to run it. An error on the last line is
  reported at once, before any memory is allocated or any output file is created.
- **The circuit file is limited to 16 MiB** (over a million gates). A larger file is a clear error.
- **Strict format**: lower-case names, `qubits` exactly once and before any gate, no text after an
  instruction. Spaces, tabs and Windows line endings (CR) count as blanks.
- **Printed format**: `|10> +0.7071067691 +0.0000000000i`, with the highest qubit on the left, like Qiskit.
  "Non-zero" means exactly non-zero, so tiny rounding leftovers are printed too. Ten decimals are shown,
  so a leftover below 5e-11 prints as zeros.
- **Temporary test files live in `build/`** (ignored by git), to stay inside this folder.
- **`make test` also compares with Qiskit in the single-gate and known-answer tests**, not only in the
  random ones, because stage 1 is done when every test matches Qiskit.

## Log

- **Piece 1 done**: reading and checking the file, allocating the state, file and screen output.
  Checked by hand with good and bad files. Gates print "not built yet".
- **Piece 2 done**: H. Passes H-twice and 60 random H-only circuits against the reference and Qiskit.
- **Piece 3 done**: T. Passes the single-gate tests for H and T, T eight times, and the qubit order test.
- **Piece 4 done**: CNOT. All correctness and bad-input tests pass.
- **Test bug fixed**: the broken-copy tests could not make their copies, because the text they replace
  (`gate_cx:`) also appears in a comment. They now look for the label on a line of its own.
- **Piece 5 done**: the printed-output test now also covers a state larger than the 64 KiB output buffer.
- **Piece 6 done**: the 28-qubit run passes. Its tolerance is 1e-9, stricter than the brief's 1e-5,
  because 1e-5 is large next to an amplitude of 6.1e-5.
- **Stage 1 is complete.** Real output is in `RESULTS.md`. Stage 2 is not started.
