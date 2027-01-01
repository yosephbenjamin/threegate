# Results

Real output from a clean build on 2027-01-01, Linux x86_64, NASM version 3.01.

## make test (exit code 0)

```
nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/qsim.o qsim.asm
ld -static -z noseparate-code -o qsim build/qsim.o
qsim: ELF 64-bit LSB executable, x86-64, version 1 (SYSV), statically linked, with debug_info, not stripped
stripped size: 3048 bytes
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
Ran 17 tests in 3.079s

OK
```

## make test-big (exit code 0)

```
.venv/bin/python tests/test_qsim.py --big
test_28_qubits (__main__.BigRun.test_28_qubits) ... 
  free memory 6.6 GiB, free disk 953.1 GiB, state 2.0 GiB
  qsim took 7.4 s
  268435456 amplitudes, expected 0.0000610352, largest difference 7.3e-12
  total probability 0.999999762
  ok

----------------------------------------------------------------------
Ran 1 test in 11.998s

OK
```

## Binary

```
$ file qsim
qsim: ELF 64-bit LSB executable, x86-64, version 1 (SYSV), statically linked, with debug_info, not stripped
$ file build/qsim.stripped
build/qsim.stripped: ELF 64-bit LSB executable, x86-64, version 1 (SYSV), statically linked, stripped
$ stat -c %s build/qsim.stripped
3048
```

The stripped size is under the 8 KB target.
