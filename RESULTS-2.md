# Results of stage 2

Real output from a clean build on 2027-01-01, Linux x86_64, NASM version 3.01.

## make test (exit code 0)

```
nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/qsim.o qsim.asm
ld -static -z noseparate-code -o qsim build/qsim.o
qsim: ELF 64-bit LSB executable, x86-64, version 1 (SYSV), statically linked, with debug_info, not stripped
stripped size: 6272 bytes
.venv/bin/python tests/test_qsim.py
test_cx (__main__.SingleGates.test_cx) ... [40 circuits, largest difference 1.6e-07] ok
test_h (__main__.SingleGates.test_h) ... [15 circuits, largest difference 2.2e-07] ok
test_t (__main__.SingleGates.test_t) ... [15 circuits, largest difference 1.6e-07] ok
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
Ran 17 tests in 2.904s

OK
.venv/bin/python tests/test_grover.py
test_mcz (__main__.BuildingBlocks.test_mcz) ... ok
test_one_round (__main__.BuildingBlocks.test_one_round)
Marking is I - 2|t><t| and amplifying is I - 2|s><s|. ... ok
test_toffoli (__main__.BuildingBlocks.test_toffoli) ... ok
test_x (__main__.BuildingBlocks.test_x) ... ok
test_chance_after_every_round (__main__.RightCurve.test_chance_after_every_round) ... [44 searches, largest difference 2.1e-05] ok
test_final_state (__main__.AgainstQiskit.test_final_state) ... [largest difference 4e-06, in the printed chance 7.7e-06] ok
test_helpers_are_clean (__main__.SavedCircuit.test_helpers_are_clean) ... [probability of a helper being 1: at most 1.4e-16] ok
test_only_three_gates (__main__.SavedCircuit.test_only_three_gates) ... ok
test_piped (__main__.Terminal.test_piped) ... ok
test_redraws_in_place (__main__.Terminal.test_redraws_in_place) ... ok
test_small_window (__main__.Terminal.test_small_window)
A frame that does not fit is printed below the last one instead. ... ok
test_300_runs (__main__.Randomness.test_300_runs)
The chance is 0.9453, so about 284 hits. 300 would be suspicious. ... [{0: 1, 1: 1, 3: 4, 4: 5, 5: 286, 6: 1, 7: 2}] ok
test_bad_arguments (__main__.BadInput.test_bad_arguments) ... ok
test_bad_files (__main__.BadInput.test_bad_files) ... ok
test_missing_x_gates_are_caught (__main__.BrokenCopies.test_missing_x_gates_are_caught)
Without the X gates in the marking step, it marks 2^n - 1. ... [caught by test_300_runs, test_chance_after_every_round] ok
test_unchanged_copy_passes (__main__.BrokenCopies.test_unchanged_copy_passes) ... ok

----------------------------------------------------------------------
Ran 16 tests in 33.655s

OK
```

## make test-big (exit code 0)

```
.venv/bin/python tests/test_qsim.py --big
test_28_qubits (__main__.BigRun.test_28_qubits) ... 
  free memory 6.7 GiB, free disk 953.1 GiB, state 2.0 GiB
  qsim took 7.8 s
  268435456 amplitudes, expected 0.0000610352, largest difference 7.3e-12
  total probability 0.999999762
  ok

----------------------------------------------------------------------
Ran 1 test in 12.214s

OK
```

## make test-grover-big (exit code 0)

```
.venv/bin/python tests/test_grover.py --big
test_10_qubits (__main__.BigGrover.test_10_qubits) ... 
  target 0: 31360 gates on 17 qubits, 10.3 s
    chance 0.999413, printed 0.999413, formula 0.999461
    probability of a helper being 1: 1e-17

  target 777: 30160 gates on 17 qubits, 13.6 s
    chance 0.999408, printed 0.999408, formula 0.999461
    probability of a helper being 1: 6.8e-18

  target 1023: 28360 gates on 17 qubits, 12.4 s
    chance 0.999408, printed 0.999408, formula 0.999461
    probability of a helper being 1: 1.1e-17
ok

----------------------------------------------------------------------
Ran 1 test in 71.839s

OK
```

The times for n = 10 include writing the saved circuit. The chance ends about 5e-5 below the formula
because of float32 rounding; the limit is 1e-3.

## ./qsim --grover 5 19 (exit code 0)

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
Final chance of 19: 99.9177%
Rounds: 4
Tries an ordinary search needs on average: 16.5
Gates: 1717 (only H, T and CNOT)
Qubits: 7 (search: 5, helpers: 2)
Rounds are not time: simulating them takes more work than an ordinary search.
```

## Binary

```
$ stat -c %s build/qsim.stripped
6272
```

The stripped size is under the 8 KB target. Stage 1 was 3048 bytes.

## Stage 1 is unchanged

A throwaway script ran the stage 1 binary (built from commit 646f041) and this one on 608 commands:
random circuits, broken circuits and bad arguments. Exit code, stdout, stderr and output file were
identical every time.
