# Build and test qsim. Python comes from the local virtual environment.
PYTHON ?= .venv/bin/python

qsim: qsim.asm
	@mkdir -p build
	nasm -f elf64 -g -F dwarf -Wall -w-reloc-rel-dword -o build/qsim.o qsim.asm
	ld -static -z noseparate-code -o qsim build/qsim.o

# Show the file type and the size without debug symbols.
size: qsim
	@file qsim
	@strip -o build/qsim.stripped qsim
	@echo "stripped size: $$(stat -c %s build/qsim.stripped) bytes"

test: qsim size
	$(PYTHON) tests/test_qsim.py
	$(PYTHON) tests/test_grover.py
	$(PYTHON) tests/test_speed.py

# 28 qubits: needs about 2.5 GiB of free memory and 2 GiB of disk.
test-big: qsim
	$(PYTHON) tests/test_qsim.py --big

# Grover's search with n = 10: about 31,000 gates on 17 qubits.
test-grover-big: qsim
	$(PYTHON) tests/test_grover.py --big

clean:
	rm -rf build qsim tests/__pycache__

.PHONY: size test test-big test-grover-big clean
