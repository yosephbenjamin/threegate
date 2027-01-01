# qsim

A state-vector quantum simulator written entirely in x86-64 assembly (NASM) for Linux. It uses no libc
and no libraries, only system calls. It supports the gates H, T and CNOT on 1 to 28 qubits.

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

The tests use the Python in `.venv`, with NumPy and Qiskit. For another one: `make test PYTHON=python3`.
