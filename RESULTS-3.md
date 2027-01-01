# Results of stage 3

Real output from a clean build on 2027-01-01, Linux x86_64 (WSL2), NASM version 3.01. The laptop was on battery.

## Before and after

`./qsim --grover 10 700 | tail -8` took 10.06 s in stage 2 and takes 1.88 s now: 5.4 times faster. With
`--threads 4` it takes 0.62 s.

The time for the gates alone after each step, in ms, each next to the stage 2 version in the same minute:

| | Grover, 17 qubits | random, 24 qubits | large, 26 qubits |
|---|---|---|---|
| stage 2 | 9870 | 1905 | 7080 |
| 1. merged runs of T | 4316 | 2076 | 7355 |
| 2. AVX2 | 1849 | 1536 | 5607 |
| 3. threads | 1852 | 581 | 2357 |

The stage 2 version itself took 2081 to 2154 and 7349 to 8099 on the last two during the later steps, because
the laptop was warm. So step 1 changed nothing for them.

Stripped size: 9136 bytes, under the 12 KB target.

## The benchmark

```
2027-01-01, Intel(R) Core(TM) Ultra 5 125H, 18 logical cores, Qiskit 2.6.3, Aer 0.18.4
Battery: Discharging 43% at the start, Discharging 35% at the end
Median of 5 runs after one warm-up (fastest to slowest).

Grover's search: 17 qubits, 29,560 gates
  qsim stage 2             10,362 ms  (10,198 to 10,701)
  qsim now, 1 thread        1,936 ms  (1,916 to 2,129)
  qsim now, all cores       1,946 ms  (1,927 to 2,119)
  Aer, 1 thread            11,132 ms  (11,087 to 11,316)
  Aer, all cores           11,309 ms  (10,993 to 11,829)

Random circuit: 24 qubits, 200 gates
  qsim stage 2              2,332 ms  (2,033 to 2,406)
  qsim now, 1 thread        1,511 ms  (1,479 to 1,577)
  qsim now, all cores         592 ms  (582 to 783)
  Aer, 1 thread             7,564 ms  (7,115 to 8,518)
  Aer, all cores            2,890 ms  (2,199 to 3,339)

Random circuit: 26 qubits, 200 gates
  qsim stage 2              8,025 ms  (7,579 to 8,562)
  qsim now, 1 thread        5,908 ms  (5,701 to 6,182)
  qsim now, all cores       2,340 ms  (2,319 to 2,447)
  Aer, 1 thread            33,352 ms  (32,127 to 35,296)
  Aer, all cores           11,755 ms  (10,946 to 12,008)
```

![chart](bench/chart.png)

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

real	0m10.060s
user	0m10.048s
sys	0m0.009s

$ time ./qsim --grover 10 700 | tail -8                (now)

Measured: 700 (the number we were looking for)
Final chance of 700: 99.9421%
Rounds: 25
Tries an ordinary search needs on average: 512.5
Gates: 29560 (only H, T and CNOT)
Qubits: 17 (search: 10, helpers: 7)
Rounds are not time: simulating them takes more work than an ordinary search.

real	0m1.877s
user	0m1.874s
sys	0m0.005s

$ time ./qsim --grover 10 700 --threads 4 | tail -8    (now, with 4 threads)

Measured: 700 (the number we were looking for)
Final chance of 700: 99.9421%
Rounds: 25
Tries an ordinary search needs on average: 512.5
Gates: 29560 (only H, T and CNOT)
Qubits: 17 (search: 10, helpers: 7)
Rounds are not time: simulating them takes more work than an ordinary search.

real	0m0.616s
user	0m2.424s
sys	0m0.016s
```

## make test (exit code 0)

```
nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/qsim.o qsim.asm
ld -static -z noseparate-code -o qsim build/qsim.o
qsim: ELF 64-bit LSB executable, x86-64, version 1 (SYSV), statically linked, with debug_info, not stripped
stripped size: 9136 bytes
.venv/bin/python tests/test_qsim.py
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
Ran 17 tests in 3.053s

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
The chance is 0.9453, so about 284 hits. 300 would be suspicious. ... [{0: 6, 1: 5, 2: 3, 3: 1, 4: 4, 5: 278, 6: 2, 7: 1}] ok
test_bad_arguments (__main__.BadInput.test_bad_arguments) ... ok
test_bad_files (__main__.BadInput.test_bad_files) ... ok
test_missing_x_gates_are_caught (__main__.BrokenCopies.test_missing_x_gates_are_caught)
Without the X gates in the marking step, it marks 2^n - 1. ... [caught by test_300_runs, test_chance_after_every_round] ok
test_unchanged_copy_passes (__main__.BrokenCopies.test_unchanged_copy_passes) ... ok

----------------------------------------------------------------------
Ran 16 tests in 28.625s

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
test_broken_h_on_qubit_1_is_caught (__main__.BrokenCopies.test_broken_h_on_qubit_1_is_caught) ... [caught by test_200_random_circuits, test_cx, test_h, test_t_runs] ok
test_unchanged_copy_passes (__main__.BrokenCopies.test_unchanged_copy_passes) ... ok

----------------------------------------------------------------------
Ran 15 tests in 12.813s

OK
```

## make test-big (exit code 0)

```
.venv/bin/python tests/test_qsim.py --big
test_28_qubits (__main__.BigRun.test_28_qubits) ... 
  free memory 6.6 GiB, free disk 952.9 GiB, state 2.0 GiB
  qsim took 5.1 s
  268435456 amplitudes, expected 0.0000610352, largest difference 7.3e-12
  total probability 0.999999762
  ok

----------------------------------------------------------------------
Ran 1 test in 10.902s

OK
```

## make test-grover-big (exit code 0)

```
.venv/bin/python tests/test_grover.py --big
test_10_qubits (__main__.BigGrover.test_10_qubits) ... 
  target 0: 31360 gates on 17 qubits, 2.6 s
    chance 0.999417, printed 0.999417, formula 0.999461
    probability of a helper being 1: 1.2e-17

  target 777: 30160 gates on 17 qubits, 2.1 s
    chance 0.999421, printed 0.999421, formula 0.999461
    probability of a helper being 1: 9.9e-18

  target 1023: 28360 gates on 17 qubits, 2.0 s
    chance 0.999430, printed 0.999430, formula 0.999461
    probability of a helper being 1: 1.1e-17
ok

----------------------------------------------------------------------
Ran 1 test in 13.032s

OK
```

## make bench (exit code 0)

```
.venv/bin/python bench/bench.py
Intel(R) Core(TM) Ultra 5 125H, 18 logical cores, Qiskit 2.6.3, Aer 0.18.4

Grover's search: 17 qubits, 29,560 gates
  free memory 6.7 GiB, needed 0.0 GiB
  state of qsim stage 2 against Aer: largest difference 2.3e-05 (limit 0.0002, largest amplitude 1) ok
  state of qsim now, 1 thread against Aer: largest difference 1.6e-05 (limit 0.0002, largest amplitude 1) ok
  state of qsim now, all cores against Aer: largest difference 1.6e-05 (limit 0.0002, largest amplitude 1) ok
  warm-up: qsim stage 2: 9933.4 ms
  warm-up: Aer, 1 thread: 10895.2 ms
  warm-up: qsim now, all cores: 1863.3 ms
  warm-up: qsim now, 1 thread: 1851.1 ms
  warm-up: Aer, all cores: 10735.5 ms
  round 1: qsim now, all cores: 2118.7 ms
  round 1: Aer, all cores: 11654.4 ms
  round 1: Aer, 1 thread: 11132.5 ms
  round 1: qsim now, 1 thread: 1915.7 ms
  round 1: qsim stage 2: 10197.9 ms
  round 2: Aer, all cores: 11828.9 ms
  round 2: qsim stage 2: 10701.3 ms
  round 2: qsim now, 1 thread: 1935.9 ms
  round 2: Aer, 1 thread: 11086.8 ms
  round 2: qsim now, all cores: 1927.1 ms
  round 3: qsim now, 1 thread: 1938.3 ms
  round 3: qsim now, all cores: 1946.1 ms
  round 3: qsim stage 2: 10328.4 ms
  round 3: Aer, all cores: 11090.2 ms
  round 3: Aer, 1 thread: 11315.8 ms
  round 4: qsim now, all cores: 1951.6 ms
  round 4: Aer, 1 thread: 11103.8 ms
  round 4: Aer, all cores: 10993.0 ms
  round 4: qsim stage 2: 10639.4 ms
  round 4: qsim now, 1 thread: 1933.9 ms
  round 5: qsim now, all cores: 1929.9 ms
  round 5: qsim stage 2: 10362.4 ms
  round 5: Aer, all cores: 11309.1 ms
  round 5: qsim now, 1 thread: 2128.9 ms
  round 5: Aer, 1 thread: 11184.0 ms
  swap used during this workload: 0 MiB

Random circuit: 24 qubits, 200 gates
  free memory 6.7 GiB, needed 0.8 GiB
  state of qsim stage 2 against Aer: largest difference 1.1e-09 (limit 1e-05, largest amplitude 0.0015) ok
  state of qsim now, 1 thread against Aer: largest difference 8.5e-10 (limit 1e-05, largest amplitude 0.0015) ok
  state of qsim now, all cores against Aer: largest difference 8.5e-10 (limit 1e-05, largest amplitude 0.0015) ok
  warm-up: Aer, 1 thread: 8794.8 ms
  warm-up: qsim now, 1 thread: 1519.0 ms
  warm-up: qsim now, all cores: 593.0 ms
  warm-up: Aer, all cores: 2929.5 ms
  warm-up: qsim stage 2: 2263.4 ms
  round 1: Aer, 1 thread: 8517.6 ms
  round 1: Aer, all cores: 2199.2 ms
  round 1: qsim now, all cores: 672.5 ms
  round 1: qsim stage 2: 2390.0 ms
  round 1: qsim now, 1 thread: 1523.0 ms
  round 2: qsim now, all cores: 591.9 ms
  round 2: Aer, all cores: 3088.9 ms
  round 2: qsim stage 2: 2331.7 ms
  round 2: qsim now, 1 thread: 1511.3 ms
  round 2: Aer, 1 thread: 7802.2 ms
  round 3: Aer, 1 thread: 7563.7 ms
  round 3: qsim now, 1 thread: 1497.3 ms
  round 3: Aer, all cores: 2890.1 ms
  round 3: qsim now, all cores: 783.2 ms
  round 3: qsim stage 2: 2405.7 ms
  round 4: qsim stage 2: 2033.4 ms
  round 4: Aer, 1 thread: 7115.1 ms
  round 4: qsim now, all cores: 581.7 ms
  round 4: qsim now, 1 thread: 1576.7 ms
  round 4: Aer, all cores: 2860.5 ms
  round 5: Aer, all cores: 3338.9 ms
  round 5: Aer, 1 thread: 7543.7 ms
  round 5: qsim now, 1 thread: 1478.8 ms
  round 5: qsim now, all cores: 585.5 ms
  round 5: qsim stage 2: 2193.7 ms
  swap used during this workload: 0 MiB

Random circuit: 26 qubits, 200 gates
  free memory 6.6 GiB, needed 3.0 GiB
  state of qsim stage 2 against Aer: largest difference 7.6e-10 (limit 1e-05, largest amplitude 0.00092) ok
  state of qsim now, 1 thread against Aer: largest difference 7.9e-10 (limit 1e-05, largest amplitude 0.00092) ok
  state of qsim now, all cores against Aer: largest difference 7.9e-10 (limit 1e-05, largest amplitude 0.00092) ok
  warm-up: Aer, 1 thread: 37299.8 ms
  warm-up: qsim stage 2: 7536.3 ms
  warm-up: qsim now, all cores: 2376.8 ms
  warm-up: qsim now, 1 thread: 6525.2 ms
  warm-up: Aer, all cores: 11860.6 ms
  round 1: Aer, all cores: 11755.1 ms
  round 1: Aer, 1 thread: 34594.0 ms
  round 1: qsim stage 2: 7579.0 ms
  round 1: qsim now, 1 thread: 5700.8 ms
  round 1: qsim now, all cores: 2446.7 ms
  round 2: Aer, 1 thread: 35295.8 ms
  round 2: Aer, all cores: 10946.4 ms
  round 2: qsim stage 2: 8019.1 ms
  round 2: qsim now, all cores: 2346.6 ms
  round 2: qsim now, 1 thread: 6010.7 ms
  round 3: qsim now, 1 thread: 5728.6 ms
  round 3: Aer, 1 thread: 33351.8 ms
  round 3: qsim now, all cores: 2319.1 ms
  round 3: qsim stage 2: 8562.0 ms
  round 3: Aer, all cores: 11320.7 ms
  round 4: qsim now, 1 thread: 5907.9 ms
  round 4: qsim now, all cores: 2339.7 ms
  round 4: Aer, all cores: 11780.3 ms
  round 4: qsim stage 2: 8046.1 ms
  round 4: Aer, 1 thread: 32785.2 ms
  round 5: Aer, 1 thread: 32126.6 ms
  round 5: qsim stage 2: 8024.8 ms
  round 5: qsim now, all cores: 2330.2 ms
  round 5: Aer, all cores: 12008.5 ms
  round 5: qsim now, 1 thread: 6182.0 ms
  swap used during this workload: 0 MiB

2027-01-01, Intel(R) Core(TM) Ultra 5 125H, 18 logical cores, Qiskit 2.6.3, Aer 0.18.4
Battery: Discharging 43% at the start, Discharging 35% at the end
Median of 5 runs after one warm-up (fastest to slowest).

Grover's search: 17 qubits, 29,560 gates
  qsim stage 2             10,362 ms  (10,198 to 10,701)
  qsim now, 1 thread        1,936 ms  (1,916 to 2,129)
  qsim now, all cores       1,946 ms  (1,927 to 2,119)
  Aer, 1 thread            11,132 ms  (11,087 to 11,316)
  Aer, all cores           11,309 ms  (10,993 to 11,829)

Random circuit: 24 qubits, 200 gates
  qsim stage 2              2,332 ms  (2,033 to 2,406)
  qsim now, 1 thread        1,511 ms  (1,479 to 1,577)
  qsim now, all cores         592 ms  (582 to 783)
  Aer, 1 thread             7,564 ms  (7,115 to 8,518)
  Aer, all cores            2,890 ms  (2,199 to 3,339)

Random circuit: 26 qubits, 200 gates
  qsim stage 2              8,025 ms  (7,579 to 8,562)
  qsim now, 1 thread        5,908 ms  (5,701 to 6,182)
  qsim now, all cores       2,340 ms  (2,319 to 2,447)
  Aer, 1 thread            33,352 ms  (32,127 to 35,296)
  Aer, all cores           11,755 ms  (10,946 to 12,008)
```

## The last frame of ./qsim --grover 5 19

```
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
