# qsim

A state-vector quantum simulator written entirely in x86-64 assembly (NASM) for Linux. It uses no libc
and no libraries, only system calls. It supports the gates H, T and CNOT on 1 to 28 qubits.

## Watch it search

    make
    ./qsim --grover 5 19

This runs Grover's search: it looks for 19 among the numbers 0 to 31, and draws one bar per number after
every round. All bars start equal, and the bar of 19 grows until it towers over the rest:

    Round 2 of 4

      18 |#                                         |   1.3%
    > 19 |#########################                 |  60.2%
      20 |#                                         |   1.3%

At the end it measures once, at random, as a real quantum computer would. That nearly always gives 19.
The whole search is built from the three gates above.

    ./qsim --grover 5 19 --save out.txt   # also writes the circuit, which qsim and Qiskit can run

The first number, n, is 2 to 10, and the search is among 2^n numbers. Above n = 5 the picture shows the
target, seven neighbours and one line for all the others. To redraw in place, n = 5 needs a window of at
least 35 rows; in a smaller one the frames are printed one below the other. n = 10 takes 10 to 15 seconds.

Fewer rounds than an ordinary search needs tries does not mean less time: simulating a round is a lot of work.

## Build

    make          # needs nasm and ld
    make size     # shows the file type and the stripped size

## Run

    ./qsim circuits/bell.txt            # prints the non-zero amplitudes
    ./qsim circuits/bell.txt out.bin    # writes the full state to a file

The first command prints:

    |00> +0.7071067691 +0.0000000000i
    |11> +0.7071067691 +0.0000000000i

Each line is a basis state, then the real and imaginary parts. Qubit 0 is the rightmost digit, as in Qiskit.

The output file holds 2^n complex numbers with no header. Each is two little-endian float32 values,
real then imaginary. In NumPy: `np.fromfile("out.bin", dtype="<c8")`.

n qubits need 2^n * 8 bytes of memory, which is 2 GiB for 28 qubits.

## Circuit files

    # a comment
    qubits 2
    h 0
    cx 0 1
    t 1

One instruction per line, with `qubits` first. `cx a b` has control `a` and target `b`. Any mistake
prints one line to stderr, and qsim exits with code 1.

## Test

    make test        # compares with a NumPy reference and with Qiskit
    make test-big    # 28 qubits; needs 2.5 GiB of free memory and of disk space
    make test-grover-big    # the search with n = 10: 17 qubits, about 31,000 gates

The tests use the Python in `.venv`, with NumPy and Qiskit. For another one: `make test PYTHON=python3`.
