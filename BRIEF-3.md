# Quantum simulator in pure x86-64 assembly: stage 3, the last one

Stages 1 and 2 are finished. Read `NOTES.md` first, then this file.

## Goal

Make `threegate` fast, and measure it honestly against Qiskit Aer. Then finish the project so a stranger can build it and run it.

The number to beat: on my laptop, `./threegate --grover 10 700 | tail -8` took 9.8 seconds.

There is no speed target. The stage is done when the steps below are done, whatever the numbers turn out to be.

## Scope

In stage 3:
- AVX2 versions of H, T and CNOT
- Doing a run of T gates on one qubit in a single pass
- Threads
- A benchmark, a chart and a finished README

Not in stage 3: new gates, new algorithms, general gate fusion, cache blocking, GPU code, or anything else you think of along the way. List further ideas in `NOTES.md` and leave them there.

Still pure NASM: no libc, no libraries, raw syscalls only.

## Before changing any code

1. Tag the current commit `stage-2`, and build a copy of that version in `bench/old/` for comparison. Don't commit the binary.
2. Add `--bench`: `./threegate circuit.txt --bench` runs the circuit and prints only the time spent on gates, in milliseconds. Use `clock_gettime` with the monotonic clock. Leave out file reading, memory allocation and printing. Apply the same small change to the old copy so both are timed the same way.
3. Record the starting times.
4. Find out where the time goes. Each amplitude update in the n = 10 search looks about three times slower than in the 28-qubit run from stage 1. Write the reason in `NOTES.md` if you can show it with a measurement. If you can't, say that.

## The steps, in this order

Commit after each. Run the full tests and record the times every time.

**1. Merge runs of T.** When the same qubit gets several T gates in a row with nothing between them, apply them in one pass, as a single rotation by k × 45°. About three quarters of the gates in the n = 10 search are T, mostly in runs of 7 or 4, so this should help a lot. The circuit doesn't change, and the gate count that's printed must still count every T.

**2. AVX2.** Process four complex numbers at a time. Qubits 0 and 1 need their own versions, because the pairs sit inside one register. Handle states too small to fill a register. Check for AVX2 with `cpuid`, including that the operating system supports it, and fall back to the scalar code if it's missing. Use `vzeroupper` where it's needed.

**3. Threads.** Start the workers once and reuse them for every gate. Don't start new ones per gate.
- The laptop has a mix of fast and slow cores, so hand out work in small pieces from a shared counter. Equal shares would leave everyone waiting for the slowest core.
- Small states run faster on one thread. Measure where the crossover is and use that.
- Default to the number of cores available to the process (`sched_getaffinity`).
- No worker may be left running after `threegate` exits, including after an error or Ctrl+C.

If a step makes things less than 10% faster on every benchmark, take it out and say so. Give each step two serious attempts at most.

Add two options, for testing and for the chart:

    --threads N    use N threads (1 to 64)
    --scalar       use the old code path: no AVX2, no merging

## Tests

Every stage 1 and stage 2 test must still pass, unchanged. Add these to `make test`:

1. **Every path agrees with Qiskit:** 200 random circuits, 1 to 12 qubits, for each of: scalar, AVX2 with 1 thread, AVX2 with 2 threads, AVX2 with all cores. Force threads on even for small states here, with a test-only build flag if needed. Same 1e-5 limit.
2. **Every qubit position:** H, every T run from 1 to 8, and CNOT with every control and target pair, on 1 to 8 qubits, for every path.
3. **Bigger states:** 10 random circuits at 20 qubits, with fast and scalar output within 1e-5 of each other.
4. **No race conditions:** one 20-qubit circuit run 100 times with all cores. Every output must be identical, byte for byte.
5. **No leftovers:** after a normal run, a bad-input run and an interrupted run, no `threegate` process is still alive.
6. **Bad options:** `--threads 0`, `--threads 65`, `--threads x`, and a missing number.
7. **Test the tests:** in a temporary copy, break the AVX2 version of H for qubit 1 only, and confirm the suite fails.

## Benchmark

`make bench` runs `bench/bench.py`. Three workloads:

- **Grover:** the saved circuit from `--grover 10 700`, 17 qubits
- **Random:** 200 random H, T and CNOT gates on 24 qubits, fixed seed
- **Large:** the same kind of circuit on 26 qubits

Five contenders:

- `threegate` stage 2
- `threegate` now, 1 thread
- `threegate` now, all cores
- Aer, 1 thread
- Aer, all cores

Keep it fair:

- Aer uses the `statevector` method, single precision, its normal default settings, and exactly the same gates. Don't let Qiskit's transpiler optimise the circuit first.
- Time only the simulation for both. For Aer, use its own reported simulation time. Say in the README exactly what was timed.
- Save the final state from Aer once per workload, outside the timed runs, and check that it matches ours.
- Run one warm-up, then five timed runs, and report the median. Alternate the contenders so heat affects them all equally. Cap any single run at two minutes, and report it as over the limit if it hits that.
- Check free memory first. Skip a workload rather than let the machine swap.

If Aer wins, show that plainly. Don't drop a workload or change a setting because we lost.

Make one chart, `bench/chart.png`, with matplotlib: grouped horizontal bars, cream background, serif font, time labelled on each bar. If the times differ by more than about 20 times, use a log scale and say so on the axis.

## Finish the project

Rewrite `README.md` for someone who has never seen it. Keep it under one page, in plain sentences, with no hype:

1. What it is, in two sentences
2. The `--grover 5 19` command and its final frame
3. How to build it
4. The chart, with one honest sentence about who wins and where
5. How it works, in a short paragraph
6. What it doesn't do. Include that simulating a quantum computer isn't a speed-up
7. That the assembly was written by Claude Code, directed by Yoseph

Every number in the README must come from a saved test or benchmark result.

## How to work

1. This runs unattended. Write a short plan in `NOTES.md`, then start. If something is unclear, pick the simplest option that fits and record it.
2. When something fails, find the smallest case that shows it, then use `gdb`.
3. If the same bug survives three attempts, try one different approach. If that fails in step 3 (threads), remove threads, keep the rest, finish everything else and explain it in `NOTES.md`. If it fails anywhere else, follow the stop rule.
4. Never loosen a tolerance, skip a test or change expected values to get a pass.
5. No subagents. No installs, no sudo, no pushing. Stay in this folder.

## Done when

- `make test`, `make test-big` and `make test-grover-big` all pass
- `make bench` has run in full, and the chart and raw numbers are saved
- The stripped size is reported (aim for under 12 KB)
- The test output, the benchmark table and the before and after time for `--grover 10 700` are printed in the session and saved in `RESULTS-3.md`
- `README.md` is rewritten
- Everything is committed

Then stop. The project is finished.

## Stop rule

Write `STOPPED.md` with the smallest failing case, what you tried and your best guess at the cause. Commit it and finish. An honest stop is a fine result. A faked pass is not.
