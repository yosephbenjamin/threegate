# threegate

threegate simulates a small quantum computer, of up to 28 qubits, on an ordinary Linux computer. It is written
entirely in x86-64 assembly, with no libraries, and knows three gates: H, T and CNOT.

## Watch it search

    ./threegate --grover 5 19

This runs Grover's search for the number 19 among 0 to 31, and draws how likely each number is after every
round. All start equal. This is the last frame, without the rows that look the same:

    Round 4 of 4

       0 |                                          |   0.0%
      ...
      18 |                                          |   0.0%
    > 19 |##########################################|  99.9%
      20 |                                          |   0.0%
      ...
      31 |                                          |   0.0%

## Build it

You need 64-bit Linux, `make`, `nasm` and `ld`.

    make
    ./threegate circuits/bell.txt             # run a circuit file and print the result
    ./threegate circuits/bell.txt out.bin     # or save it, as pairs of 32-bit floats
    ./threegate --grover 10 700 --threads 4   # choose the number of threads

The files in `circuits/` show the format. `make test` checks threegate against Qiskit, and needs Python with
NumPy and Qiskit in `.venv`.

## How long it takes

![Time for three circuits in threegate and in Qiskit Aer](bench/chart.png)

This is one laptop, three circuits and only three gates. The chart shows Aer in single precision, like threegate, and
that isn't Aer at its best. Against its shortest time in any setting measured here, the gap is about 3 to 5 times:

| Circuit | threegate | Aer at its best | Aer's setting | Gap |
|---|---|---|---|---|
| Search, 17 qubits | 168 ms | 769 ms | single precision, tiny numbers as zero, 1 thread | 4.6 times |
| Random, 24 qubits | 670 ms | 2,218 ms | single precision, tiny numbers as zero, all cores | 3.3 times |
| Random, 26 qubits | 2,596 ms | 7,584 ms | double precision, all cores | 2.9 times |

So most of the gap the chart shows for the search is one processor setting, not better code. The search leaves many
numbers too small for the normal single-precision format, which the processor handles very slowly. threegate treats
them as zero, and Aer doesn't. In double precision, which is Aer's default, Aer doesn't have this problem: it does the
search in 808 ms without any special setting, while threegate has only single precision.

Aer is a general-purpose simulator: it runs any gate and much more, while threegate is built for only these three.
Google's qsim, a well-known simulator for the same job, wasn't tested.

Both ran the same gates, and in single precision their final states agree. Only the simulation is timed: for
threegate the pass over the gates, for Aer the time it reports itself. In the chart, Aer had its default settings
apart from the precision. Its transpiler was not used, and the laptop was on mains power. `make bench` repeats the
chart and `bench/aer_denormals.py` the other settings. Both also need Qiskit Aer, and the chart needs matplotlib. The
two random circuits were timed again for the table, in turns with Aer, so they differ a little from the chart.

## How it works

The state of n qubits is a list of 2^n complex numbers, and every gate is a pass over that list. H mixes pairs of
numbers, T turns half of them by 45 degrees, and CNOT swaps some. threegate handles four numbers at a time with
AVX2, does a run of T gates on one qubit in one pass, and from 18 qubits up shares each pass between all cores.

## What it doesn't do

It has no other gates, no noise and no GPU support, and it runs only on x86-64 Linux. It also doesn't make anything
faster than an ordinary program would: simulating a quantum computer isn't a speed-up. Every extra qubit doubles
the memory and the work, and looking through 32 numbers directly is far quicker than simulating a search through them.

## Who made it

The assembly was written by Claude Code, directed by Yoseph. The plans are in the `BRIEF` files, the decisions in
`NOTES.md`, and the test and benchmark output in `RESULTS-4.md` and `bench/`.
