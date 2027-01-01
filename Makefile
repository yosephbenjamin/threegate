# Build and test threegate. Python comes from the local virtual environment.
PYTHON ?= .venv/bin/python

threegate: threegate.asm
	@mkdir -p build
	nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/threegate.o threegate.asm
	ld -static -z noseparate-code -o threegate build/threegate.o

# Show the file type and the size without debug symbols.
size: threegate
	@file threegate
	@strip -o build/threegate.stripped threegate
	@echo "stripped size: $$(stat -c %s build/threegate.stripped) bytes"

test: threegate size
	$(PYTHON) tests/test_threegate.py
	$(PYTHON) tests/test_grover.py
	$(PYTHON) tests/test_speed.py

# 28 qubits: needs about 2.5 GiB of free memory and 2 GiB of disk.
test-big: threegate
	$(PYTHON) tests/test_threegate.py --big

# Grover's search with n = 10: about 31,000 gates on 17 qubits.
test-grover-big: threegate
	$(PYTHON) tests/test_grover.py --big

# threegate against Qiskit Aer: 10 to 20 minutes. Keep the laptop plugged in and idle.
bench: threegate bench/old/qsim
	$(PYTHON) bench/bench.py

# The stage 2 version, for comparison.
bench/old/qsim: bench/old/qsim.asm
	@mkdir -p build
	nasm -f elf64 -o build/old.o bench/old/qsim.asm
	ld -static -z noseparate-code -o bench/old/qsim build/old.o

clean:
	rm -rf build threegate bench/old/qsim tests/__pycache__

.PHONY: size test test-big test-grover-big bench clean
