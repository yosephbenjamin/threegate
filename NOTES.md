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

# Stage 2: Grover's search

## Plan

1. Arguments, `--save`, X and Toffoli. Test, commit.
2. MCZ with its ladder of helpers. Test, commit.
3. One round, then the full search. Test, commit.
4. The display and the measurement. Test, commit.
5. The full test suite and `make test-grover-big`. Commit.
6. README, RESULTS-2.md, final runs. Commit, then stop. Stage 3 is not started.

## Checks before starting

- A throwaway NumPy script confirmed the K table and every chance in the brief, and that the gate
  recipe gives the right answer when run through the stage 1 `threegate`.
- Float32 drift was measured, not guessed: at n = 10 (28,360 to 31,360 gates) the chance ends about
  5e-5 below the formula. The limit is 1e-3, so the stage 1 gates stay as they are.

## Decisions where the brief left room

- **Two passes, like stage 1.** With `--save`, pass 1 writes the gates and pass 2 runs them. Both use
  the same code, so the saved circuit is the one that runs.
- **New tests are in `tests/test_grover.py`**, so the stage 1 test file stays unchanged.
- **The building blocks are tested alone**: a temporary copy of the simulator gets one block as its whole
  circuit, and the saved gates are compared with Qiskit's X, CCX and multi-controlled Z as full matrices.
- **Numbers must be plain digits**: `+5`, `5.0` and ` 5` are errors.
- **The stage 1 usage message is unchanged.** `--grover` has its own.

## Log

- **Piece 1 done**: arguments, `--save`, X and Toffoli. X and Toffoli match Qiskit as matrices.
- **Piece 2 done**: MCZ. Matches Qiskit as a matrix for n = 2 to 7, with the helpers back at 0.
- **Piece 3 done**: one round matches `(I - 2|s><s|)(I - 2|t><t|)` as a matrix, and the full search follows
  the formula after every round for n = 2 to 8. The chances are measured by running the first part of
  the saved circuit through the stage 1 mode, because the picture shows only one decimal.
- **Piece 4 done**: the picture, the measurement with `getrandom`, and the summary.
- **Piece 5 done**: the full test suite and `make test-grover-big`. All tests passed the first time they
  were run, so there was no bug to chase with `gdb`.

## Decisions made while building the picture

- **"Seven neighbours"** means the 3 numbers before the target and the 4 after it, moved inwards at the ends.
- **In-place drawing needs room.** The cursor cannot return to lines that have scrolled away, so if the
  window is too small for a frame (35 rows by 60 columns for n = 5), the frames are printed one below
  the other, still with the pauses.
- **The final chance is also printed with four decimals**, so that it can be compared with Qiskit.
- **The draw uses the sum of the chances**, which is about 5e-5 below 1 at n = 10 because of float32
  rounding. The picture shows the chances as they are, without correcting them.
- **Test 7 runs the other Grover tests on the broken copy**, and also on an unchanged copy, to show that
  the failure comes from the change. The building-block tests are left out there, because they make
  their own copies from the real source.
- **Piece 6 done**: README and `RESULTS-2.md`. The stage 1 commands gave identical results to the old
  binary on 608 circuits and bad inputs.
- **Stage 2 is complete.** Stage 3 is not started.

# Stage 3: speed, and an honest comparison with Aer

## Plan

1. Tag `stage-2`, add `--bench`, keep a copy of the old version, record the times, find the slow part. Commit.
2. Merge runs of T. Test, time, commit.
3. AVX2. Test, time, commit.
4. Threads. Test, time, commit.
5. `make bench` and the chart. Commit.
6. README, RESULTS-3.md, final runs. Commit, then stop. The project is finished.

## Starting times

Stage 2 code with `--bench`, in ms. The circuits are the three benchmark workloads.

| | Grover, 17 qubits | random, 24 qubits | large, 26 qubits |
|---|---|---|---|
| stage 2 | 9870 | 1905 | 7080 |

## Where the time goes: denormal numbers

One amplitude update takes 2.55 ns in the n = 10 search (9870 ms, 29,560 gates, 2^17 amplitudes) and
0.74 ns in the 28-qubit run (H on every qubit, 5566 ms). So it is 3.4 times slower. The reason is shown
by three measurements:

- **The gates themselves are fast at 17 qubits.** With only normal numbers in the state, H costs 0.26 to
  0.40 ns per amplitude, T 0.34 to 0.65 and CNOT 0.26 to 0.62, whichever qubit they act on. So short
  inner loops on low qubits are not the reason.
- **The search slows down as it runs.** The first 2,000 gates take 58 ms and the last 9,560 take 4,170.
  Over the same time the state fills up with denormals, which are floats too small for the normal format
  (below 1.2e-38). After 2,000 gates there are none, after 5,000 they are 1.4% of all floats, and at the
  end 16%. They are rounding leftovers in states where a helper is 1, which should be exactly 0.
  The processor handles each calculation with a denormal in slow microcode.
- **Without denormals the slowness is gone.** In `gdb`, with the two bits in MXCSR set that make the
  processor treat denormals as 0 (FTZ and DAZ), the same old binary takes 874 ms instead of 9870.

So about nine tenths of the time goes to numbers that should be zero.

## Ideas that are not in stage 3

- **Set FTZ and DAZ at the start.** Two instructions, and by the measurement above the largest single gain
  for the search. It is not one of the steps in the brief, so it is left out.
- **Choose the number of threads by the size of the state**, not only one or all. On this laptop four threads
  run the n = 10 search in about 1000 ms (`--threads 4`), against 1850 for one and 2560 for 18.

## Decisions where the brief left room

- **What `--bench` times**: the second pass over the circuit. That is the gates, plus reading the gate
  names from the text already in memory (under 1 ms for 29,560 gates). The kernel hands out memory when it is
  first touched, so that cost falls inside the time too. Aer's own time also includes setting up its state.
- **`bench/old/qsim.asm`** is the stage 2 source plus `--bench`, and is committed so that `make bench` works
  from a fresh clone. The binary is not.
- `--bench` cannot be combined with an output file or with `--grover`.

## Log

Times are medians in ms. The laptop warms up and slows by about 10% during long sessions, so each row was
timed next to the stage 2 version in the same minute.

- **Preparation done**: the tag, `--bench`, the old copy, the starting times and the reason for the slowness.
- **Step 1, merging, took two attempts.** The first multiplied every amplitude by the cosine and sine of
  k × 45°. It halved the number of passes and still made the search slower (11050 against 9900), because
  every multiplication that meets a denormal is slow. The second uses T·T = i: an even run only swaps
  and flips signs, and an odd run needs one multiplication by 1/sqrt(2). That is also more exact.

| after step 1 | Grover | random | large |
|---|---|---|---|
| stage 2 | 9872 | 2104 | 7361 |
| now | 4316 | 2076 | 7355 |

  The random circuits have almost no runs of T, so they gain nothing. The search is 2.3 times faster.

- **Step 2, AVX2, worked at the first attempt.** All gates share one loop shape: a step handles one register
  or one pair, and a carry jumps over the fixed index bits. There are twelve small loop bodies.

| after step 2 | Grover | random | large |
|---|---|---|---|
| stage 2 | 9867 | 2096 | 7366 |
| now | 1849 | 1536 | 5607 |

  The random circuits gain less, because at 24 qubits the state is 128 MiB and the memory is the limit.
- **States of 1 to 3 qubits keep the scalar code.** One qubit does not fill a register. For two and three
  AVX2 would work, but it gains nothing there, and the stage 1 test that breaks the scalar H checks that a
  3-qubit circuit then fails. That test has to stay as it is, so those sizes stay scalar.
- The CPU check covers `cpuid` (AVX2, AVX, OSXSAVE) and `xgetbv`. The build flag `NO_AVX2` is only for the
  tests: it makes the check say no, so that the fallback is tested too.

- **Step 3, threads.** The workers start once, before the first gate. A 64-bit `ticket` holds the job number and
  the pieces left, and a thread takes a piece with `cmpxchg`. Idle workers look for work about 2000 times,
  then sleep on a futex. Every exit is `exit_group`, which ends all threads.
- **The first version was slower than one thread in the search**: 4200 ms with 18 threads, 1850 with one and
  590 to 1000 with four. It was not the handing out of work, because with normal numbers 18 threads kept up. It is
  the laptop. With 8 copies of the one-thread program running side by side, each takes 3.3 times longer
  on normal numbers and 3.7 times longer on the search. So beyond about four busy cores they all slow down,
  and every gate has to wait for the slowest piece.
- **The second version** makes the pieces fit the job (1/512 of it, at least 256 steps) and has the crossover.
- **The crossover is 18 qubits**, measured with runs taking turns, normal numbers, median of 9, in ms:

| qubits | 16 | 17 | 18 | 19 | 20 | 21 | 22 |
|---|---|---|---|---|---|---|---|
| 1 thread | 19.4 | 39.1 | 67.9 | 111.9 | 131.8 | 189.4 | 247.9 |
| all 18 | 27.8 | 47.7 | 47.3 | 65.5 | 64.7 | 77.3 | 115.6 |

  So without `--threads`, a state below 18 qubits uses one thread. That includes the n = 10 search, which has
  17 qubits. An explicit `--threads N` is always obeyed.
- `--scalar` always uses one thread, and so does a processor without AVX2.
- The time to start the workers is inside what `--bench` measures.
- **A test was wrong, not threegate**: overwriting the program file right after a run failed with "text file busy".
  A plain Python program with 17 threads does the same for up to 90 ms, and no thread of threegate exists at that
  moment. The test now makes a fresh file, and looks for threads by name, which is stricter.

| after step 3 | Grover | random | large |
|---|---|---|---|
| stage 2 | 9968 | 2118 | 8064 |
| now | 1852 | 581 | 2357 |
- **Step 4, the benchmark**, ran in full. Raw times are in `bench/results.json`, the table in
  `bench/results.txt`, and both are in `RESULTS-3.md`. All final states match Aer's.

## Decisions about the benchmark

- **Aer would have run nothing.** It drops gates that cannot change a result, so a circuit without any result
  "took" 0.04 ms. The timed circuits therefore end with `save_amplitudes([0])`, the smallest result there is.
  At 22 qubits that took as long as saving the whole state, so it adds nothing that shows.
- **Aer's time** is `time_taken` of the experiment. Aer runs in a process that stays alive, so its warm-up
  counts. The circuit goes straight to `run()`, without the transpiler.
- **Aer's default gate fusion stays on.** Checked outside the benchmark, with one thread: without fusion the
  search takes 56,700 ms instead of 10,800. For the 24-qubit circuit it hardly matters (6,900 against
  7,070; all cores 2,800 against 3,300). So the default is not what makes Aer slower here.
- **"All cores" means the default of each program.** For threegate that is one thread in the search, because of the
  crossover. Forcing 18 threads there gives about 2,560 ms.
- **The limit for the state check** is 1e-5, as in the tests, and 2e-4 for the search, which stage 2 already
  used for whole searches. It was chosen before the first run. The largest difference was 2.3e-5.
- **The order is shuffled in every round**, so no contender always follows the hottest one.
- **The laptop was on battery** (43% at the start, 35% at the end), which may lower its speed, for both programs.
- **The final frame in the README leaves out rows that are all alike**, because the full 34 lines and "under one
  page" do not go together. The full frame is in `RESULTS-3.md`.
- **Step 5 done**: the README, and `RESULTS-3.md` from a clean build. All tests pass.
- **Stage 3 is complete, and the project is finished.**

# Final polish

## Plan

1. Rename qsim to threegate. Test, commit.
2. Flush to zero and denormals are zero, on every thread and in every current code path. Test, commit.
3. Measure the thread crossover again, and change the default if it has moved. Commit.
4. Check whether denormals slow Aer down in the search. Commit.
5. `make bench` in full, the chart, the README, RESULTS-4.md and the final runs. Commit, then stop.

## The new name

- The program, its source, the tests, the docs and the three briefs now say threegate. Commands in the briefs work
  as written again.
- **Left alone**: the folder name, `RESULTS.md`, `RESULTS-2.md` and `RESULTS-3.md`, and the stage 2 copy
  `bench/old/qsim.asm`, which was to stay unchanged. So the comparison binary is still `bench/old/qsim`, and in
  the benchmark it is called "threegate stage 2": the same program, under its old name.
- The environment variables of the tests changed with it: `THREEGATE` and `THREEGATE_SOURCE`.

## Log of the final polish

- **The rename is done.** Apart from the name, the source was identical, and all tests passed.
- **Denormals are now zero on every thread.** `ldmxcsr` runs at the start of the program and at the start of every
  worker. That covers the scalar code, the code without AVX2, and AVX2 with any number of threads. The search
  takes about 170 ms on one thread instead of about 1850, and about 850 with `--scalar`. The stage 2 copy does not have it.
- **New tests, `NoDenormals`**: a search with n = 9 leaves no denormals in any path. Without the setting every
  path leaves thousands, and with the normal setting in the workers only, exactly the paths with workers fail.
- **A side effect**: a leftover that used to be a denormal is now exactly 0, so the program does not print it.
- **Not checked**: whether the processor knows "denormals are zero". Every processor with AVX2 does. Some very early
  SSE2 processors do not, and there the program would crash at the start.
- **The crossover was measured again and stays at 18 qubits.** The table is in `bench/crossover.txt`, made by
  `bench/crossover.py`. At 17 qubits one thread wins in all three kinds of circuit (by 1.58, 1.33 and 1.09
  times). At 18 all cores win the circuit of 2,000 gates by 1.39 times, and the one of 200 gates is a tie
  (5.9 against 6.1 ms). Short circuits stay close to a tie up to 20 qubits. So the default did not need to change.
- **Denormals slow Aer down too, and by more than anything else in this comparison.** The result is in
  `bench/aer_denormals.txt`, made by `bench/aer_denormals.py`. The library contains no `ldmxcsr`, so Aer
  leaves the normal setting alone. With denormals as zero, set from outside, the same search takes 889 ms on
  one thread instead of 10,710, and 4,856 on all cores instead of 11,042.
  - Two throwaway checks: with the normal setting, Aer's state holds up to 89,370 denormals (a third of all floats)
    along the way, and with all cores they only disappear in the last 1% of the gates, which is why that final state
    has none. And while it ran on all cores, `gdb` showed the new setting in 18 of the 36 threads of
    the process; the other 18 belong to Python and NumPy.
- **The main benchmark keeps Aer's default settings**, as the brief asks. The README gives both numbers, because
  without the second one the chart would credit threegate's code with something one setting does.
- **The laptop is on mains power**: Linux reports the adapter as online, and the battery went from 27% to 36% during
  the first measurements. `bench.py` now writes down the power source at the start and at the end.
- **`make bench` ran in full** on mains power (41% at the start, 53% at the end), and all final states match Aer's.
  The search takes 168 ms, against 10,551 for Aer on one thread. On the random circuits the times stayed close to
  those of stage 3, which ran on battery.
- **The word for the range in the tables** is now "shortest to longest".
- **The final polish is complete.** Real output is in `RESULTS-4.md`.

# The draft issue for Aer

- **`AER_ISSUE.md` is a draft. It has not been posted.**
- **Double precision isn't affected.** `bench/aer_denormals.py --precision` runs the search on 1 thread and writes
  `bench/aer_precision.txt`: single takes 10,563 ms, or 769 with denormals as zero; double takes 808, or 801. The
  state in double precision had no denormals, neither after a quarter of the gates nor at the end.
- **The precision runs have a file of their own**, so `bench/aer_denormals.txt`, which the README quotes, stays as it was.
  The script now also counts denormals after a quarter of the gates. Its old mode still works (one short run).
- **The small script is `bench/aer_issue.py`**, with its output in `bench/aer_issue.txt`. It is an Ising model with 18
  qubits and 20 time steps. A tiny angle makes the denormals, and the same gates with a large angle are the comparison.
  With the setting forced on, in a throwaway check, its four times were 422, 423, 343 and 346 ms.
- **Aer 0.10.4** removed `-ffast-math` (pull request 1469, for issue 1461), because it switched on flush to zero for the
  whole process. This comes from the pull request and its release note. 0.10.3 was not run here.
- **The C++ class in the draft was not compiled**: there is no C++ compiler on this laptop. The draft says so.

# The README against Aer at its best

- **The README said threegate took "about a fifth" of Aer's time on the random circuits. That did not hold.** It
  compared with Aer in single precision only. `bench/aer_denormals.py --random` tried two more settings on all cores,
  with threegate in the same rounds (`bench/aer_random.txt`). Against the best of them the gap is 3.3 times at 24
  qubits and 2.9 at 26. The README now uses these.
- **The search**: Aer's shortest median is 769 ms (`bench/aer_precision.txt`), so the gap is 4.6 times, not "about 5".
- **"Aer had its default settings" was not right either**: its default is double precision. Corrected.
- **Not measured**: the random circuits on 1 thread in these two settings, and the search in double precision on all
  cores. Nor was it looked into why denormals as zero also helps Aer on the random circuits.
- The tables in `RESULTS-4.md` are real output and stay as they are. The chart has the same bars and a new line of text.

# The comparison again, on a quiet laptop

- **The best-setting comparison was repeated**, because another program may have been running the time before.
  `bench/aer_denormals.py --best` replaces `--random` and covers all three circuits in one run. Its output,
  `bench/aer_best.txt`, replaces `bench/aer_random.txt`. This time the processor time of other programs was compared
  before and after: at most 10 seconds out of 193. Programs that Windows hides from a normal user are not in that.
- **The gaps are now 4.7, 3.1 and 3.1 times** (they were 4.6, 3.3 and 2.9). At 24 qubits Aer's best setting is now double
  precision, but it is close to single with denormals as zero, and their ranges overlap.
- **The search in double precision on all cores** was new: 4,430 ms, so one thread is better there.
- **threegate takes 691 ms at 24 qubits here and 583 in `make bench`.** So that difference did not come from another
  program. The reason was not looked into. The README uses the times from this run on both sides.
- **The chart** calls the stage 2 version "threegate, first version". Its bars still come from `make bench`, which was not
  run again. The tables in the results keep the old label.
- **`AER_ISSUE.md` was replaced** by a version from outside this folder, and `aer_test.py` is the script in it, unchanged.
  It runs without errors. The TODOs in the draft are left open on purpose.
