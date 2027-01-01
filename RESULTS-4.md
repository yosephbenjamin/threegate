# Results of the final polish

Real output from 2027-01-01, Linux x86_64 (WSL2), on one laptop, on mains power. The tests ran from a clean build. The
benchmark ran just before, with the same source. Aer is a general-purpose simulator, and threegate knows only
three gates. Google's qsim wasn't tested.

Stripped size: 9184 bytes.

## The benchmark

The tables first said "fastest to slowest". Those words were changed to "shortest to longest" afterwards, here and
in `bench/crossover.txt` and `bench/aer_denormals.txt`. No number was touched.

```
2027-01-01, Intel(R) Core(TM) Ultra 5 125H, 18 logical cores, Qiskit 2.6.3, Aer 0.18.4
Power: on mains, Charging 41% at the start; on mains, Charging 53% at the end
Median of 5 runs after one warm-up (shortest to longest).

Grover's search: 17 qubits, 29,560 gates
  threegate stage 2             9,848 ms  (9,768 to 9,977)
  threegate now, 1 thread         168 ms  (160 to 237)
  threegate now, all cores        168 ms  (163 to 231)
  Aer, 1 thread                10,551 ms  (10,477 to 12,213)
  Aer, all cores               10,583 ms  (10,259 to 11,164)

Random circuit: 24 qubits, 200 gates
  threegate stage 2             2,140 ms  (2,109 to 2,873)
  threegate now, 1 thread       1,406 ms  (1,402 to 1,435)
  threegate now, all cores        583 ms  (572 to 676)
  Aer, 1 thread                 7,528 ms  (7,272 to 8,122)
  Aer, all cores                2,794 ms  (2,204 to 3,393)

Random circuit: 26 qubits, 200 gates
  threegate stage 2             7,555 ms  (7,266 to 8,550)
  threegate now, 1 thread       5,691 ms  (5,458 to 5,829)
  threegate now, all cores      2,320 ms  (2,316 to 2,655)
  Aer, 1 thread                31,669 ms  (30,713 to 32,911)
  Aer, all cores               10,986 ms  (10,383 to 11,311)
```

![chart](bench/chart.png)

## Denormals in Aer

They slow Aer down about 12 times on one thread and 2.3 times on all cores. So most of the gap in the search comes
from this one setting. The final state of "all cores, normal" has none, but they are there for most of the run: see
`NOTES.md`.

```
The search of the benchmark in Aer. Power: Charging 33% at the start, Charging 36% at the end.
Median of 5 runs after one warm-up (shortest to longest).
  Aer, 1 thread, normal                10,710 ms  (10,609 to 12,435)
      setting 0x1F80 before, 0x1F80 after the runs; multiplying denormals took 88 ms
      final state: 1,870 of 262,144 floats are denormals (complex128)
  Aer, 1 thread, denormals as zero        889 ms  (807 to 1,080)
      setting 0x1F80 before, 0x9FC0 after the runs; multiplying denormals took 3 ms
      final state: 0 of 262,144 floats are denormals (complex128)
  Aer, all cores, normal               11,042 ms  (10,634 to 22,128)
      setting 0x1F80 before, 0x1F80 after the runs; multiplying denormals took 117 ms
      final state: 0 of 262,144 floats are denormals (complex128)
  Aer, all cores, denormals as zero     4,856 ms  (4,428 to 8,137)
      setting 0x1F80 before, 0x9FC0 after the runs; multiplying denormals took 9 ms
      final state: 0 of 262,144 floats are denormals (complex128)
```

## Against Aer at its best

Added later the same day, with the same program. The benchmark above has Aer in single precision only. This run has the
settings that could be its best, taking turns with threegate. No other program that could be seen used more than 10
seconds of processor time during its 193 seconds.

```
threegate against Aer in the settings that could be its best. Power: on mains, Charging 98% at the start.
Median of 5 runs after one warm-up (shortest to longest).

Grover's search: 17 qubits, 29,560 gates
  threegate                                     170 ms  (169 to 175)
  Aer, single, denormals as zero, 1 thread      797 ms  (784 to 809)  4.7 times threegate
  Aer, double, 1 thread                         827 ms  (803 to 850)  4.9 times threegate
  Aer, double, all cores                      4,430 ms  (4,215 to 5,015)  26.1 times threegate

Random circuit: 24 qubits, 200 gates
  threegate                                     691 ms  (668 to 846)
  Aer, single, denormals as zero, all cores   2,277 ms  (2,201 to 2,648)  3.3 times threegate
  Aer, double, all cores                      2,122 ms  (1,926 to 2,567)  3.1 times threegate

Random circuit: 26 qubits, 200 gates
  threegate                                   2,614 ms  (2,528 to 2,818)
  Aer, single, denormals as zero, all cores   9,039 ms  (7,647 to 10,202)  3.5 times threegate
  Aer, double, all cores                      8,065 ms  (7,655 to 8,372)  3.1 times threegate

Power at the end: on battery, Discharging 98%
```

## The thread crossover

It stays at 18 qubits, so the default did not change.

```
Power: Charging 32%. Median of 9 runs in ms (shortest to longest).
circuit               qubits                    1 thread                all 18 cores   faster
random, 200 gates         12            0.1 (0.0 to 0.1)           0.9 (0.7 to 13.3)   1 thread, 17.10 x
random, 200 gates         13            0.1 (0.1 to 0.2)            0.9 (0.8 to 1.1)   1 thread, 7.20 x
random, 200 gates         14            0.3 (0.3 to 0.3)            1.0 (0.9 to 1.3)   1 thread, 3.67 x
random, 200 gates         15            0.6 (0.5 to 0.6)            1.6 (1.2 to 2.4)   1 thread, 2.85 x
random, 200 gates         16            1.2 (1.1 to 1.3)            2.5 (1.8 to 3.5)   1 thread, 2.13 x
random, 200 gates         17            2.1 (1.9 to 2.2)            3.3 (2.8 to 3.7)   1 thread, 1.58 x
random, 200 gates         18            5.9 (5.1 to 7.4)            6.1 (5.6 to 6.6)   1 thread, 1.04 x
random, 200 gates         19         11.9 (11.2 to 15.0)          11.8 (9.8 to 18.7)   all cores, 1.01 x
random, 200 gates         20         25.2 (23.9 to 32.3)         24.4 (17.7 to 27.3)   all cores, 1.03 x
random, 200 gates         21         87.2 (82.9 to 92.3)         42.3 (41.0 to 57.4)   all cores, 2.06 x
random, 200 gates         22      213.8 (208.4 to 218.4)       104.3 (97.4 to 105.4)   all cores, 2.05 x
random, 2000 gates        12            0.4 (0.4 to 0.4)            3.4 (3.0 to 4.5)   1 thread, 9.46 x
random, 2000 gates        13            0.9 (0.8 to 1.0)            3.5 (3.3 to 5.0)   1 thread, 3.88 x
random, 2000 gates        14            1.8 (1.8 to 1.9)            5.7 (4.6 to 7.6)   1 thread, 3.15 x
random, 2000 gates        15            3.6 (3.5 to 3.8)           7.3 (6.5 to 11.1)   1 thread, 2.04 x
random, 2000 gates        16            7.9 (7.8 to 8.1)         12.6 (10.2 to 16.9)   1 thread, 1.60 x
random, 2000 gates        17         14.5 (14.2 to 17.5)         19.4 (16.9 to 21.2)   1 thread, 1.33 x
random, 2000 gates        18         44.8 (39.5 to 54.1)         32.2 (28.8 to 42.0)   all cores, 1.39 x
random, 2000 gates        19        97.4 (90.1 to 104.8)         59.9 (55.0 to 66.5)   all cores, 1.63 x
random, 2000 gates        20      217.2 (195.0 to 241.7)       102.6 (99.4 to 109.2)   all cores, 2.12 x
random, 2000 gates        21      693.7 (672.6 to 881.8)      185.1 (174.9 to 264.4)   all cores, 3.75 x
random, 2000 gates        221,931.8 (1,792.6 to 2,021.1)      602.8 (592.5 to 739.2)   all cores, 3.20 x
search, n = 8             13            4.4 (4.0 to 5.0)         16.7 (14.5 to 18.6)   1 thread, 3.82 x
search, n = 9             15         35.6 (32.0 to 38.4)         64.6 (52.7 to 77.7)   1 thread, 1.81 x
search, n = 10            17      258.9 (233.8 to 273.4)      280.9 (242.2 to 330.8)   1 thread, 1.09 x
```

## The search, before and after

```
$ time ./bench/old/qsim --grover 10 700 | tail -8      (stage 2)

Measured: 700 (the number we were looking for)
Final chance of 700: 99.9408%
Rounds: 25
Tries an ordinary search needs on average: 512.5
Gates: 29560 (only H, T and CNOT)
Qubits: 17 (search: 10, helpers: 7)
Rounds are not time: simulating them takes more work than an ordinary search.

real	0m10.529s
user	0m10.481s
sys	0m0.005s

$ time ./threegate --grover 10 700 | tail -8           (now)

Measured: 700 (the number we were looking for)
Final chance of 700: 99.9421%
Rounds: 25
Tries an ordinary search needs on average: 512.5
Gates: 29560 (only H, T and CNOT)
Qubits: 17 (search: 10, helpers: 7)
Rounds are not time: simulating them takes more work than an ordinary search.

real	0m0.175s
user	0m0.175s
sys	0m0.000s
```

## make test (exit code 0)

```
nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/threegate.o threegate.asm
ld -static -z noseparate-code -o threegate build/threegate.o
threegate: ELF 64-bit LSB executable, x86-64, version 1 (SYSV), statically linked, with debug_info, not stripped
stripped size: 9184 bytes
.venv/bin/python tests/test_threegate.py
test_cx (__main__.SingleGates.test_cx) ... [40 circuits, largest difference 2.3e-07] ok
test_h (__main__.SingleGates.test_h) ... [15 circuits, largest difference 2.5e-07] ok
test_t (__main__.SingleGates.test_t) ... [15 circuits, largest difference 2.6e-07] ok
test_bell (__main__.KnownAnswers.test_bell) ... ok
test_ghz_5 (__main__.KnownAnswers.test_ghz_5) ... ok
test_h_twice (__main__.KnownAnswers.test_h_twice) ... ok
test_printed_output (__main__.KnownAnswers.test_printed_output)
The printed amplitudes are exactly the non-zero ones in the file. ... ok
test_qubit_order (__main__.KnownAnswers.test_qubit_order) ... ok
test_start_state (__main__.KnownAnswers.test_start_state) ... ok
test_t_eight_times (__main__.KnownAnswers.test_t_eight_times) ... ok
test_200_random_circuits (__main__.RandomCircuits.test_200_random_circuits) ... [10617 gates, largest difference 7e-07, probability off by at most 1.5e-06] ok
test_accepted_formats (__main__.BadInput.test_accepted_formats)
Comments, blank lines, tabs, CR and a missing last newline are fine. ... ok
test_bad_circuits (__main__.BadInput.test_bad_circuits) ... ok
test_bad_files (__main__.BadInput.test_bad_files) ... ok
test_swapped_cx_is_caught (__main__.BrokenCopies.test_swapped_cx_is_caught) ... [caught by 5 tests] ok
test_unchanged_copy_passes (__main__.BrokenCopies.test_unchanged_copy_passes)
Without a change the copy passes, so a failure is due to the change. ... ok
test_wrong_sign_in_h_is_caught (__main__.BrokenCopies.test_wrong_sign_in_h_is_caught) ... [caught by 7 tests] ok

----------------------------------------------------------------------
Ran 17 tests in 2.680s

OK
.venv/bin/python tests/test_grover.py
test_mcz (__main__.BuildingBlocks.test_mcz) ... ok
test_one_round (__main__.BuildingBlocks.test_one_round)
Marking is I - 2|t><t| and amplifying is I - 2|s><s|. ... ok
test_toffoli (__main__.BuildingBlocks.test_toffoli) ... ok
test_x (__main__.BuildingBlocks.test_x) ... ok
test_chance_after_every_round (__main__.RightCurve.test_chance_after_every_round) ... [44 searches, largest difference 1.5e-05] ok
test_final_state (__main__.AgainstQiskit.test_final_state) ... [largest difference 3.4e-06, in the printed chance 6.7e-06] ok
test_helpers_are_clean (__main__.SavedCircuit.test_helpers_are_clean) ... [probability of a helper being 1: at most 1.1e-16] ok
test_only_three_gates (__main__.SavedCircuit.test_only_three_gates) ... ok
test_piped (__main__.Terminal.test_piped) ... ok
test_redraws_in_place (__main__.Terminal.test_redraws_in_place) ... ok
test_small_window (__main__.Terminal.test_small_window)
A frame that does not fit is printed below the last one instead. ... ok
test_300_runs (__main__.Randomness.test_300_runs)
The chance is 0.9453, so about 284 hits. 300 would be suspicious. ... [{0: 5, 1: 2, 2: 3, 3: 4, 4: 4, 5: 273, 6: 4, 7: 5}] ok
test_bad_arguments (__main__.BadInput.test_bad_arguments) ... ok
test_bad_files (__main__.BadInput.test_bad_files) ... ok
test_missing_x_gates_are_caught (__main__.BrokenCopies.test_missing_x_gates_are_caught)
Without the X gates in the marking step, it marks 2^n - 1. ... [caught by test_300_runs, test_chance_after_every_round] ok
test_unchanged_copy_passes (__main__.BrokenCopies.test_unchanged_copy_passes) ... ok

----------------------------------------------------------------------
Ran 16 tests in 27.668s

OK
.venv/bin/python tests/test_speed.py
test_200_random_circuits (__main__.EveryPath.test_200_random_circuits) ... 
  200 circuits for each path, largest difference:
    scalar: 3.6e-07
    AVX2, 1 thread: 4e-07
    AVX2, 2 threads: 4e-07
    AVX2, all 18 cores: 4e-07
    no AVX2 in the processor: 4e-07
  ok
test_cx (__main__.EveryPosition.test_cx) ... 
  168 circuits for each path, largest difference:
    scalar: 1.7e-07
    AVX2, 1 thread: 1.7e-07
    AVX2, 2 threads: 1.7e-07
    AVX2, all 18 cores: 1.7e-07
    no AVX2 in the processor: 1.7e-07
  ok
test_h (__main__.EveryPosition.test_h) ... 
  36 circuits for each path, largest difference:
    scalar: 2.3e-07
    AVX2, 1 thread: 1.4e-07
    AVX2, 2 threads: 1.4e-07
    AVX2, all 18 cores: 1.4e-07
    no AVX2 in the processor: 1.4e-07
  ok
test_t_runs (__main__.EveryPosition.test_t_runs) ... 
  288 circuits for each path, largest difference:
    scalar: 2.1e-07
    AVX2, 1 thread: 2.2e-07
    AVX2, 2 threads: 2.2e-07
    AVX2, all 18 cores: 2.2e-07
    no AVX2 in the processor: 2.2e-07
  ok
test_20_qubits (__main__.BiggerStates.test_20_qubits)
Ten random circuits: the fast and the scalar output agree. ... [largest difference 2.1e-09] ok
test_100_runs_are_identical (__main__.NoRaces.test_100_runs_are_identical)
One 20-qubit circuit, 100 times with all cores, byte for byte. ... [18 threads] ok
test_bad_input (__main__.NoLeftovers.test_bad_input) ... ok
test_error_while_workers_exist (__main__.NoLeftovers.test_error_while_workers_exist)
The output fails after the gates, when the workers are waiting. ... ok
test_interrupted (__main__.NoLeftovers.test_interrupted)
Ctrl+C sends SIGINT; also try SIGTERM and SIGKILL. ... ok
test_normal_run (__main__.NoLeftovers.test_normal_run) ... ok
test_bench (__main__.BadOptions.test_bench)
--bench prints one number, and takes no output file or search. ... ok
test_good_options (__main__.BadOptions.test_good_options)
Options may stand anywhere, and the limits themselves are fine. ... ok
test_threads (__main__.BadOptions.test_threads) ... ok
test_a_worker_without_it_is_caught (__main__.NoDenormals.test_a_worker_without_it_is_caught)
A new thread inherits the setting, so put the normal one back. ... ok
test_every_path_has_none (__main__.NoDenormals.test_every_path_has_none) ... ok
test_without_the_setting_there_are_many (__main__.NoDenormals.test_without_the_setting_there_are_many)
Otherwise the test above would prove nothing. ... [6355 to 7925] ok
test_broken_h_on_qubit_1_is_caught (__main__.BrokenCopies.test_broken_h_on_qubit_1_is_caught) ... [caught by test_200_random_circuits, test_cx, test_h, test_t_runs] ok
test_unchanged_copy_passes (__main__.BrokenCopies.test_unchanged_copy_passes) ... ok

----------------------------------------------------------------------
Ran 18 tests in 19.647s

OK
```

## make test-big (exit code 0)

```
.venv/bin/python tests/test_threegate.py --big
test_28_qubits (__main__.BigRun.test_28_qubits) ... 
  free memory 6.6 GiB, free disk 952.9 GiB, state 2.0 GiB
  threegate took 5.7 s
  268435456 amplitudes, expected 0.0000610352, largest difference 7.3e-12
  total probability 0.999999762
  ok

----------------------------------------------------------------------
Ran 1 test in 11.484s

OK
```

## make test-grover-big (exit code 0)

```
.venv/bin/python tests/test_grover.py --big
test_10_qubits (__main__.BigGrover.test_10_qubits) ... 
  target 0: 31360 gates on 17 qubits, 0.2 s
    chance 0.999417, printed 0.999417, formula 0.999461
    probability of a helper being 1: 1.2e-17

  target 777: 30160 gates on 17 qubits, 0.2 s
    chance 0.999421, printed 0.999421, formula 0.999461
    probability of a helper being 1: 9.9e-18

  target 1023: 28360 gates on 17 qubits, 0.2 s
    chance 0.999430, printed 0.999430, formula 0.999461
    probability of a helper being 1: 1.1e-17
ok

----------------------------------------------------------------------
Ran 1 test in 1.353s

OK
```

## make bench (exit code 0), every run

The table it ends with is at the top.

```
nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/threegate.o threegate.asm
ld -static -z noseparate-code -o threegate build/threegate.o
.venv/bin/python bench/bench.py
Intel(R) Core(TM) Ultra 5 125H, 18 logical cores, Qiskit 2.6.3, Aer 0.18.4

Grover's search: 17 qubits, 29,560 gates
  free memory 6.7 GiB, needed 0.0 GiB
  state of threegate stage 2 against Aer: largest difference 2.3e-05 (limit 0.0002, largest amplitude 1) ok
  state of threegate now, 1 thread against Aer: largest difference 1.6e-05 (limit 0.0002, largest amplitude 1) ok
  state of threegate now, all cores against Aer: largest difference 1.6e-05 (limit 0.0002, largest amplitude 1) ok
  warm-up: threegate stage 2: 9695.4 ms
  warm-up: Aer, 1 thread: 10527.3 ms
  warm-up: threegate now, all cores: 161.8 ms
  warm-up: threegate now, 1 thread: 168.0 ms
  warm-up: Aer, all cores: 10038.9 ms
  round 1: threegate now, all cores: 231.1 ms
  round 1: Aer, all cores: 11164.1 ms
  round 1: Aer, 1 thread: 12212.9 ms
  round 1: threegate now, 1 thread: 202.1 ms
  round 1: threegate stage 2: 9783.7 ms
  round 2: Aer, all cores: 10842.4 ms
  round 2: threegate stage 2: 9977.0 ms
  round 2: threegate now, 1 thread: 159.6 ms
  round 2: Aer, 1 thread: 10476.9 ms
  round 2: threegate now, all cores: 167.9 ms
  round 3: threegate now, 1 thread: 165.6 ms
  round 3: threegate now, all cores: 163.3 ms
  round 3: threegate stage 2: 9768.1 ms
  round 3: Aer, all cores: 10583.1 ms
  round 3: Aer, 1 thread: 10641.4 ms
  round 4: threegate now, all cores: 169.5 ms
  round 4: Aer, 1 thread: 10492.2 ms
  round 4: Aer, all cores: 10259.3 ms
  round 4: threegate stage 2: 9908.7 ms
  round 4: threegate now, 1 thread: 167.7 ms
  round 5: threegate now, all cores: 163.5 ms
  round 5: threegate stage 2: 9848.4 ms
  round 5: Aer, all cores: 10520.2 ms
  round 5: threegate now, 1 thread: 237.0 ms
  round 5: Aer, 1 thread: 10550.6 ms
  swap used during this workload: 0 MiB

Random circuit: 24 qubits, 200 gates
  free memory 6.7 GiB, needed 0.8 GiB
  state of threegate stage 2 against Aer: largest difference 1.1e-09 (limit 1e-05, largest amplitude 0.0015) ok
  state of threegate now, 1 thread against Aer: largest difference 8.5e-10 (limit 1e-05, largest amplitude 0.0015) ok
  state of threegate now, all cores against Aer: largest difference 8.5e-10 (limit 1e-05, largest amplitude 0.0015) ok
  warm-up: Aer, 1 thread: 8166.9 ms
  warm-up: threegate now, 1 thread: 1424.5 ms
  warm-up: threegate now, all cores: 583.2 ms
  warm-up: Aer, all cores: 2705.6 ms
  warm-up: threegate stage 2: 2098.1 ms
  round 1: Aer, 1 thread: 8121.8 ms
  round 1: Aer, all cores: 2204.1 ms
  round 1: threegate now, all cores: 643.3 ms
  round 1: threegate stage 2: 2185.1 ms
  round 1: threegate now, 1 thread: 1434.9 ms
  round 2: threegate now, all cores: 583.4 ms
  round 2: Aer, all cores: 2802.9 ms
  round 2: threegate stage 2: 2140.1 ms
  round 2: threegate now, 1 thread: 1418.3 ms
  round 2: Aer, 1 thread: 7963.2 ms
  round 3: Aer, 1 thread: 7272.1 ms
  round 3: threegate now, 1 thread: 1404.4 ms
  round 3: Aer, all cores: 2248.7 ms
  round 3: threegate now, all cores: 675.6 ms
  round 3: threegate stage 2: 2873.0 ms
  round 4: threegate stage 2: 2130.5 ms
  round 4: Aer, 1 thread: 7294.5 ms
  round 4: threegate now, all cores: 572.1 ms
  round 4: threegate now, 1 thread: 1405.6 ms
  round 4: Aer, all cores: 2794.3 ms
  round 5: Aer, all cores: 3392.5 ms
  round 5: Aer, 1 thread: 7528.0 ms
  round 5: threegate now, 1 thread: 1402.3 ms
  round 5: threegate now, all cores: 579.4 ms
  round 5: threegate stage 2: 2108.9 ms
  swap used during this workload: 0 MiB

Random circuit: 26 qubits, 200 gates
  free memory 6.6 GiB, needed 3.0 GiB
  state of threegate stage 2 against Aer: largest difference 7.6e-10 (limit 1e-05, largest amplitude 0.00092) ok
  state of threegate now, 1 thread against Aer: largest difference 7.9e-10 (limit 1e-05, largest amplitude 0.00092) ok
  state of threegate now, all cores against Aer: largest difference 7.9e-10 (limit 1e-05, largest amplitude 0.00092) ok
  warm-up: Aer, 1 thread: 34427.9 ms
  warm-up: threegate stage 2: 7402.9 ms
  warm-up: threegate now, all cores: 2324.0 ms
  warm-up: threegate now, 1 thread: 5791.9 ms
  warm-up: Aer, all cores: 10887.9 ms
  round 1: Aer, all cores: 11162.8 ms
  round 1: Aer, 1 thread: 31953.9 ms
  round 1: threegate stage 2: 7265.6 ms
  round 1: threegate now, 1 thread: 5458.0 ms
  round 1: threegate now, all cores: 2315.9 ms
  round 2: Aer, 1 thread: 32910.6 ms
  round 2: Aer, all cores: 10383.5 ms
  round 2: threegate stage 2: 7567.9 ms
  round 2: threegate now, all cores: 2318.3 ms
  round 2: threegate now, 1 thread: 5828.6 ms
  round 3: threegate now, 1 thread: 5523.9 ms
  round 3: Aer, 1 thread: 31668.8 ms
  round 3: threegate now, all cores: 2320.5 ms
  round 3: threegate stage 2: 8549.6 ms
  round 3: Aer, all cores: 10905.9 ms
  round 4: threegate now, 1 thread: 5691.5 ms
  round 4: threegate now, all cores: 2323.1 ms
  round 4: Aer, all cores: 11311.4 ms
  round 4: threegate stage 2: 7555.0 ms
  round 4: Aer, 1 thread: 30712.8 ms
  round 5: Aer, 1 thread: 31032.1 ms
  round 5: threegate stage 2: 7477.3 ms
  round 5: threegate now, all cores: 2655.0 ms
  round 5: Aer, all cores: 10986.2 ms
  round 5: threegate now, 1 thread: 5778.6 ms
  swap used during this workload: 0 MiB
```

## ./threegate --grover 5 19

```
Looking for 19 among 32 numbers, using only H, T and CNOT

Round 0 of 4

   0 |#                                         |   3.1%
   1 |#                                         |   3.1%
   2 |#                                         |   3.1%
   3 |#                                         |   3.1%
   4 |#                                         |   3.1%
   5 |#                                         |   3.1%
   6 |#                                         |   3.1%
   7 |#                                         |   3.1%
   8 |#                                         |   3.1%
   9 |#                                         |   3.1%
  10 |#                                         |   3.1%
  11 |#                                         |   3.1%
  12 |#                                         |   3.1%
  13 |#                                         |   3.1%
  14 |#                                         |   3.1%
  15 |#                                         |   3.1%
  16 |#                                         |   3.1%
  17 |#                                         |   3.1%
  18 |#                                         |   3.1%
> 19 |#                                         |   3.1%
  20 |#                                         |   3.1%
  21 |#                                         |   3.1%
  22 |#                                         |   3.1%
  23 |#                                         |   3.1%
  24 |#                                         |   3.1%
  25 |#                                         |   3.1%
  26 |#                                         |   3.1%
  27 |#                                         |   3.1%
  28 |#                                         |   3.1%
  29 |#                                         |   3.1%
  30 |#                                         |   3.1%
  31 |#                                         |   3.1%

Round 1 of 4

   0 |#                                         |   2.4%
   1 |#                                         |   2.4%
   2 |#                                         |   2.4%
   3 |#                                         |   2.4%
   4 |#                                         |   2.4%
   5 |#                                         |   2.4%
   6 |#                                         |   2.4%
   7 |#                                         |   2.4%
   8 |#                                         |   2.4%
   9 |#                                         |   2.4%
  10 |#                                         |   2.4%
  11 |#                                         |   2.4%
  12 |#                                         |   2.4%
  13 |#                                         |   2.4%
  14 |#                                         |   2.4%
  15 |#                                         |   2.4%
  16 |#                                         |   2.4%
  17 |#                                         |   2.4%
  18 |#                                         |   2.4%
> 19 |###########                               |  25.8%
  20 |#                                         |   2.4%
  21 |#                                         |   2.4%
  22 |#                                         |   2.4%
  23 |#                                         |   2.4%
  24 |#                                         |   2.4%
  25 |#                                         |   2.4%
  26 |#                                         |   2.4%
  27 |#                                         |   2.4%
  28 |#                                         |   2.4%
  29 |#                                         |   2.4%
  30 |#                                         |   2.4%
  31 |#                                         |   2.4%

Round 2 of 4

   0 |#                                         |   1.3%
   1 |#                                         |   1.3%
   2 |#                                         |   1.3%
   3 |#                                         |   1.3%
   4 |#                                         |   1.3%
   5 |#                                         |   1.3%
   6 |#                                         |   1.3%
   7 |#                                         |   1.3%
   8 |#                                         |   1.3%
   9 |#                                         |   1.3%
  10 |#                                         |   1.3%
  11 |#                                         |   1.3%
  12 |#                                         |   1.3%
  13 |#                                         |   1.3%
  14 |#                                         |   1.3%
  15 |#                                         |   1.3%
  16 |#                                         |   1.3%
  17 |#                                         |   1.3%
  18 |#                                         |   1.3%
> 19 |#########################                 |  60.2%
  20 |#                                         |   1.3%
  21 |#                                         |   1.3%
  22 |#                                         |   1.3%
  23 |#                                         |   1.3%
  24 |#                                         |   1.3%
  25 |#                                         |   1.3%
  26 |#                                         |   1.3%
  27 |#                                         |   1.3%
  28 |#                                         |   1.3%
  29 |#                                         |   1.3%
  30 |#                                         |   1.3%
  31 |#                                         |   1.3%

Round 3 of 4

   0 |                                          |   0.3%
   1 |                                          |   0.3%
   2 |                                          |   0.3%
   3 |                                          |   0.3%
   4 |                                          |   0.3%
   5 |                                          |   0.3%
   6 |                                          |   0.3%
   7 |                                          |   0.3%
   8 |                                          |   0.3%
   9 |                                          |   0.3%
  10 |                                          |   0.3%
  11 |                                          |   0.3%
  12 |                                          |   0.3%
  13 |                                          |   0.3%
  14 |                                          |   0.3%
  15 |                                          |   0.3%
  16 |                                          |   0.3%
  17 |                                          |   0.3%
  18 |                                          |   0.3%
> 19 |######################################    |  89.7%
  20 |                                          |   0.3%
  21 |                                          |   0.3%
  22 |                                          |   0.3%
  23 |                                          |   0.3%
  24 |                                          |   0.3%
  25 |                                          |   0.3%
  26 |                                          |   0.3%
  27 |                                          |   0.3%
  28 |                                          |   0.3%
  29 |                                          |   0.3%
  30 |                                          |   0.3%
  31 |                                          |   0.3%

Round 4 of 4

   0 |                                          |   0.0%
   1 |                                          |   0.0%
   2 |                                          |   0.0%
   3 |                                          |   0.0%
   4 |                                          |   0.0%
   5 |                                          |   0.0%
   6 |                                          |   0.0%
   7 |                                          |   0.0%
   8 |                                          |   0.0%
   9 |                                          |   0.0%
  10 |                                          |   0.0%
  11 |                                          |   0.0%
  12 |                                          |   0.0%
  13 |                                          |   0.0%
  14 |                                          |   0.0%
  15 |                                          |   0.0%
  16 |                                          |   0.0%
  17 |                                          |   0.0%
  18 |                                          |   0.0%
> 19 |##########################################|  99.9%
  20 |                                          |   0.0%
  21 |                                          |   0.0%
  22 |                                          |   0.0%
  23 |                                          |   0.0%
  24 |                                          |   0.0%
  25 |                                          |   0.0%
  26 |                                          |   0.0%
  27 |                                          |   0.0%
  28 |                                          |   0.0%
  29 |                                          |   0.0%
  30 |                                          |   0.0%
  31 |                                          |   0.0%

Measured: 19 (the number we were looking for)
Final chance of 19: 99.9180%
Rounds: 4
Tries an ordinary search needs on average: 16.5
Gates: 1717 (only H, T and CNOT)
Qubits: 7 (search: 5, helpers: 2)
Rounds are not time: simulating them takes more work than an ordinary search.
```
