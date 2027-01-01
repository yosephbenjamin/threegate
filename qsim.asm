; ============================================================================
; qsim - a state-vector quantum simulator for Linux x86-64, in NASM.
; No libc and no libraries: the program talks to the kernel with `syscall`.
;
;   ./qsim circuit.txt            print the non-zero amplitudes
;   ./qsim circuit.txt out.bin    write the full state to a file
;   ./qsim --grover 5 19          search for 19 among 2^5 numbers, on screen
;   ./qsim --grover 5 19 --save out.txt    also save the circuit it runs
;
; THE STATE
;   n qubits need N = 2^n complex numbers ("amplitudes"). Each one is two
;   float32 values, real then imaginary, so 8 bytes. Amplitude i is at
;   address  state + i*8.  Qubit q is bit q of the index i.
;
; SYSCALLS
;   rax = syscall number; arguments in rdi, rsi, rdx, r10, r8, r9.
;   The result comes back in rax; a negative value is an error code.
;   The kernel overwrites rcx and r11, and keeps every other register.
;
; REGISTERS THAT KEEP ONE MEANING THROUGH THE WHOLE PROGRAM
;   r12 = address of the state
;   r13 = N, the number of amplitudes
;   r14 = 0 while checking the circuit, 1 while running it
;   r15 = current line number in the circuit file (for error messages)
;   rbx = reading position in the circuit text
;   rbp = end of the circuit text
; After the circuit has run, rbx, rbp and r15 are reused for printing.
; With --grover there is no circuit text, and the meanings are:
;   r14 = 0 while saving the circuit, 1 while running it
;   r15 = number of gates so far
;   rbx, rbp = loop counters; every function there gives them back unchanged
; All other registers are scratch: any `call` may change them.
; ============================================================================

default rel
global _start

SYS_READ    equ 0
SYS_WRITE   equ 1
SYS_OPEN    equ 2
SYS_CLOSE   equ 3
SYS_MMAP    equ 9
SYS_EXIT    equ 60

EINTR       equ 4                   ; "interrupted, please try again"
MAX_QUBITS  equ 28
MAX_TEXT    equ 16*1024*1024        ; largest circuit file, in bytes
OUTBUF_SIZE equ 65536
NEWLINE     equ 10

; ---------------------------------------------------------------------------
; Error macros. Each makes a label to jump to, which prints a message and
; exits with code 1. The text goes in .rodata, then we return to .text.
;   FILE_ERROR label, "text"   ->  qsim: text
;   LINE_ERROR label, "text"   ->  qsim: line 12: text
; ---------------------------------------------------------------------------
%macro FILE_ERROR 2
%1:
    lea rsi, [%%text]
    jmp die
section .rodata
%%text: db %2, 0
section .text
%endmacro

%macro LINE_ERROR 2
%1:
    lea rsi, [%%text]
    jmp die_line
section .rodata
%%text: db %2, 0
section .text
%endmacro

; ---------------------------------------------------------------------------
section .bss                        ; memory that starts as zero
in_path:    resq 1                  ; address of the circuit file name
out_path:   resq 1                  ; address of the output name, 0 if none
num_qubits: resq 1                  ; 0 until a `qubits` line has been read
qubit_a:    resq 1                  ; first qubit of the current gate
qubit_b:    resq 1                  ; second qubit (the target of cx)
text_len:   resq 1                  ; bytes in the circuit file
out_fd:     resq 1                  ; file that flush writes to
out_len:    resq 1                  ; bytes waiting in outbuf
search_n:   resq 1                  ; --grover: number of search qubits, n
target:     resq 1                  ; --grover: the number to look for
rounds:     resq 1                  ; --grover: how many rounds, K
round:      resq 1                  ; --grover: rounds finished so far
tof_a:      resq 1                  ; the three qubits of the current Toffoli
tof_b:      resq 1
tof_c:      resq 1
numbuf:     resb 32                 ; space to build one number as text
outbuf:     resb OUTBUF_SIZE        ; text waiting to be written
text:       resb MAX_TEXT + 1       ; the circuit file, plus one newline

; ---------------------------------------------------------------------------
section .rodata                     ; constants
align 16
inv_sqrt2:  dd 0.70710678118654752, 0.70710678118654752, 0.0, 0.0
flip_first: dd 0x80000000, 0, 0, 0  ; only the sign bit of the first float
ten_to_10:  dq 1.0e10
str_name:   db "qsim: ", 0
str_line:   db "line ", 0
str_colon:  db ": ", 0
str_qubits: db "qubits ", 0
str_grover: db "--grover", 0
str_save:   db "--save", 0
; The best number of rounds for n = 0 to 10 (0 and 1 are not used).
round_table: db 0, 0, 1, 2, 3, 4, 6, 8, 12, 17, 25

; ============================================================================
section .text

; The kernel starts us with the command line on the stack:
;   [rsp] = argument count (the program name counts as one)
;   [rsp+8] = program name, [rsp+16] = first argument, [rsp+24] = second
; The list ends with a 0, so [rsp+24] is 0 when there is no second argument.
_start:
    mov rax, [rsp]
    cmp rax, 2
    jb err_usage
    mov rdi, [rsp+16]
    lea rsi, [str_grover]
    call same_text
    je grover                       ; the first argument is --grover
    mov rax, [rsp]
    cmp rax, 3
    ja err_usage
    mov rax, [rsp+16]
    mov [in_path], rax
    mov rax, [rsp+24]
    mov [out_path], rax

    call read_circuit
    xor r14d, r14d                  ; pass 1: only check the circuit
    call process_circuit
    call open_output                ; find a bad output path before the work
    call alloc_state
    mov r14d, 1                     ; pass 2: apply the gates
    call process_circuit
    call write_output

    mov eax, SYS_EXIT
    xor edi, edi                    ; exit code 0
    syscall

; ============================================================================
; READING THE FILE
; ============================================================================

; read_circuit: load the whole file into `text` and add a final newline, so
; that every line, even the last, is sure to end with one.
;   r8 = file descriptor, r9 = bytes read so far
read_circuit:
    mov eax, SYS_OPEN
    mov rdi, [in_path]
    xor esi, esi                    ; O_RDONLY
    xor edx, edx
    syscall
    test rax, rax
    js err_open
    mov r8, rax
    xor r9d, r9d
.more:
    xor eax, eax                    ; SYS_READ
    mov rdi, r8
    lea rsi, [text]
    add rsi, r9                     ; continue after what we already have
    mov edx, MAX_TEXT + 1
    sub rdx, r9                     ; space left
    syscall
    cmp rax, -EINTR
    je .more
    test rax, rax
    js err_read
    jz .done                        ; 0 bytes means end of file
    add r9, rax
    cmp r9, MAX_TEXT
    ja err_too_large
    jmp .more
.done:
    mov [text_len], r9
    lea rsi, [text]
    mov byte [rsi+r9], NEWLINE
    mov eax, SYS_CLOSE
    mov rdi, r8
    syscall
    ret

; process_circuit: go through the text line by line. It always checks every
; line; it applies the gates only when r14 = 1.
process_circuit:
    lea rbx, [text]
    mov rbp, rbx
    add rbp, [text_len]
    xor r15d, r15d                  ; line number
    mov qword [num_qubits], 0
.next_line:
    cmp rbx, rbp
    jae .end_of_text
    inc r15
    call skip_blanks
    mov al, [rbx]
    cmp al, NEWLINE
    je .empty_line
    cmp al, '#'
    je .comment

    ; Read one word: rsi = where it starts, rcx = its length.
    mov rsi, rbx
.word:
    inc rbx
    cmp byte [rbx], ' '             ; space, tab, CR and newline are all <= ' '
    ja .word
    mov rcx, rbx
    sub rcx, rsi

    ; Which instruction is it? Compare the length first, then the letters.
    cmp rcx, 1
    je .one_letter
    cmp rcx, 2
    je .two_letters
    cmp rcx, 6
    jne err_gate
    cmp dword [rsi], 'qubi'
    jne err_gate
    cmp word [rsi+4], 'ts'
    jne err_gate

    ; qubits n
    cmp qword [num_qubits], 0
    jne err_twice
    call read_number
    cmp rax, 1
    jb err_count
    cmp rax, MAX_QUBITS
    ja err_count
    mov [num_qubits], rax
    call end_line
    jmp .next_line

.one_letter:
    cmp byte [rsi], 'h'
    je .h
    cmp byte [rsi], 't'
    je .t
    jmp err_gate
.two_letters:
    cmp word [rsi], 'cx'
    je .cx
    jmp err_gate

.h: call read_qubit
    mov [qubit_a], rax
    call end_line
    test r14, r14
    jz .next_line                   ; only checking
    mov rdi, [qubit_a]
    call gate_h
    jmp .next_line

.t: call read_qubit
    mov [qubit_a], rax
    call end_line
    test r14, r14
    jz .next_line
    mov rdi, [qubit_a]
    call gate_t
    jmp .next_line

.cx:
    call read_qubit
    mov [qubit_a], rax
    call read_qubit
    mov [qubit_b], rax
    cmp rax, [qubit_a]
    je err_same
    call end_line
    test r14, r14
    jz .next_line
    mov rdi, [qubit_a]              ; control
    mov rsi, [qubit_b]              ; target
    call gate_cx
    jmp .next_line

.comment:                           ; skip everything up to the newline
    inc rbx
    cmp byte [rbx], NEWLINE
    jne .comment
.empty_line:
    inc rbx                         ; step over the newline
    jmp .next_line

.end_of_text:
    cmp qword [num_qubits], 0
    je err_no_qubits
    ret

; skip_blanks: move rbx past spaces, tabs and carriage returns.
skip_blanks:
    mov al, [rbx]
    cmp al, ' '
    je .skip
    cmp al, 9                       ; tab
    je .skip
    cmp al, 13                      ; carriage return
    je .skip
    ret
.skip:
    inc rbx
    jmp skip_blanks

; end_line: nothing but blanks may be left on this line. Steps to the next.
end_line:
    call skip_blanks
    cmp byte [rbx], NEWLINE
    jne err_extra
    inc rbx
    ret

; read_number: read a decimal number into rax.
;   rdx = value of the current digit
; Huge numbers are held at 1000000: still out of range, but no overflow.
read_number:
    call skip_blanks
    xor eax, eax
    movzx edx, byte [rbx]
    sub edx, '0'
    cmp edx, 9                      ; unsigned, so characters below '0' fail too
    ja err_number
.digit:
    imul rax, rax, 10
    add rax, rdx
    cmp rax, 1000000
    jbe .small
    mov eax, 1000000
.small:
    inc rbx
    movzx edx, byte [rbx]
    sub edx, '0'
    cmp edx, 9
    jbe .digit
    cmp byte [rbx], ' '             ; "3x" is not a number
    ja err_number
    ret

; read_qubit: read a qubit number into rax and check its range.
read_qubit:
    cmp qword [num_qubits], 0
    je err_order
    call read_number
    cmp rax, [num_qubits]
    jae err_range
    ret

; ============================================================================
; THE STATE
; ============================================================================

; alloc_state: ask the kernel for N*8 bytes. Fresh memory is all zero, so
; only amplitude 0 has to be set, to 1 + 0i.
alloc_state:
    mov rcx, [num_qubits]
    mov r13d, 1
    shl r13, cl                     ; N = 2^n
    mov eax, SYS_MMAP
    xor edi, edi                    ; any address
    lea rsi, [r13*8]                ; size in bytes
    mov edx, 3                      ; PROT_READ | PROT_WRITE
    mov r10d, 0x22                  ; MAP_PRIVATE | MAP_ANONYMOUS
    mov r8, -1                      ; no file behind it
    xor r9d, r9d
    syscall
    cmp rax, -4095                  ; -4095 to -1 are error codes
    jae err_memory
    mov r12, rax
    mov dword [r12], __?float32?__(1.0)
    ret

; ============================================================================
; GATES
; ============================================================================

; gate_h: H on qubit q (rdi).
; Indexes that differ only in bit q form a pair (i, j), with j = i + 2^q:
;   a_i' = (a_i + a_j) / sqrt(2)        a_j' = (a_i - a_j) / sqrt(2)
; The array splits into blocks of 2 * 2^q amplitudes. In each block, the
; first half has bit q = 0 (all the i) and the second half has it = 1 (all
; the j).
;   r8  = 2^q, the distance from i to j
;   r9  = start of the current block
;   r10 = i,  rdx = j,  r11 = end of the first half
;   xmm0 = a_i and later a_i',  xmm1 = a_j,  xmm2 = a_j',  xmm3 = 1/sqrt(2)
; An xmm register holds four floats; we use the low two, as (real, imaginary).
gate_h:
    mov ecx, edi
    mov r8d, 1
    shl r8, cl
    movaps xmm3, [inv_sqrt2]
    xor r9d, r9d
.block:
    mov r10, r9
    lea r11, [r9+r8]
.pair:
    lea rdx, [r10+r8]
    movsd xmm0, [r12+r10*8]         ; movsd copies 8 bytes: one amplitude
    movsd xmm1, [r12+rdx*8]
    movaps xmm2, xmm0
    addps xmm0, xmm1                ; a_i + a_j
    subps xmm2, xmm1                ; a_i - a_j
    mulps xmm0, xmm3
    mulps xmm2, xmm3
    movsd [r12+r10*8], xmm0
    movsd [r12+rdx*8], xmm2
    inc r10
    cmp r10, r11
    jb .pair
    lea r9, [r11+r8]                ; next block: skip the second half
    cmp r9, r13
    jb .block
    ret

; gate_t: T on qubit q (rdi).
; Every amplitude whose bit q is 1 is multiplied by (1 + i)/sqrt(2):
;   (x + iy)(1 + i)/sqrt(2) = ((x - y) + i(x + y)) / sqrt(2)
; The blocks are the same as in gate_h; here only the second half changes.
;   r8  = 2^q
;   r10 = index of the amplitude,  r11 = end of the block
;   xmm0 = (x, y),  xmm1 = (-y, x)
;   xmm3 = 1/sqrt(2),  xmm4 = mask that flips the sign of the first float
gate_t:
    mov ecx, edi
    mov r8d, 1
    shl r8, cl
    movaps xmm3, [inv_sqrt2]
    movaps xmm4, [flip_first]
    mov r10, r8                     ; second half of the first block
.block:
    lea r11, [r10+r8]
.next:
    movsd xmm0, [r12+r10*8]         ; (x, y)
    movaps xmm1, xmm0
    shufps xmm1, xmm1, 0xE1         ; swap the low two floats: (y, x)
    xorps xmm1, xmm4                ; (-y, x)
    addps xmm0, xmm1                ; (x - y, y + x)
    mulps xmm0, xmm3
    movsd [r12+r10*8], xmm0
    inc r10
    cmp r10, r11
    jb .next
    add r10, r8                     ; skip the first half of the next block
    cmp r10, r13
    jb .block
    ret

; gate_cx: CNOT with control qubit c (rdi) and target qubit t (rsi).
; For each index i with bit c = 1 and bit t = 0, swap a_i and a_(i + 2^t).
;   r8  = 2^c,  r9 = 2^t,  r10 = 2^c + 2^t (both bits)
;   r11 = i,  rax and rdx = the two amplitudes, moved as plain 8-byte values
gate_cx:
    mov ecx, edi
    mov r8d, 1
    shl r8, cl
    mov ecx, esi
    mov r9d, 1
    shl r9, cl
    lea r10, [r8+r9]
    xor r11d, r11d
.next:
    mov rax, r11
    and rax, r10                    ; keep only bits c and t of i
    cmp rax, r8                     ; is c = 1 and t = 0?
    jne .skip
    lea rcx, [r11+r9]               ; the partner, i + 2^t
    mov rax, [r12+r11*8]
    mov rdx, [r12+rcx*8]
    mov [r12+r11*8], rdx
    mov [r12+rcx*8], rax
.skip:
    inc r11
    cmp r11, r13
    jb .next
    ret

; ============================================================================
; GROVER'S SEARCH: THE COMMAND
; ============================================================================

; grover: run `qsim --grover n target [--save file]`. We arrive by a jump from
; _start, so the command line is still on the stack:
;   [rsp+24] = n, [rsp+32] = target, [rsp+40] = --save, [rsp+48] = file name
grover:
    mov rax, [rsp]
    cmp rax, 4
    je .numbers
    cmp rax, 6
    jne err_grover
    mov rdi, [rsp+40]
    lea rsi, [str_save]
    call same_text
    jne err_grover
    mov rax, [rsp+48]
    mov [out_path], rax

.numbers:
    mov rdi, [rsp+24]
    call read_arg
    cmp rax, 2
    jb err_search
    cmp rax, 10
    ja err_search
    mov [search_n], rax
    lea rsi, [round_table]
    movzx ecx, byte [rsi+rax]
    mov [rounds], rcx
    ; Total qubits: n, plus n-3 helpers when n is more than 3.
    lea rcx, [rax+rax-3]
    cmp rcx, rax
    cmovb rcx, rax                  ; the larger of n and 2n-3
    mov [num_qubits], rcx

    mov rdi, [rsp+32]
    call read_arg
    mov rdx, rax
    mov rcx, [search_n]
    shr rdx, cl                     ; anything left means target >= 2^n
    jnz err_target
    mov [target], rax

    ; Pass 1, only with --save: write the gates to the file.
    cmp qword [out_path], 0
    je .run
    call open_output
    xor r14d, r14d
    call save_header
    call grover_circuit
    call flush
    call close_output
    mov qword [out_path], 0
.run:
    ; Pass 2: the same gates again, now applied to the state.
    call open_output                ; no path: the screen
    call alloc_state
    mov r14d, 1
    xor r15d, r15d
    call grover_circuit

    mov eax, SYS_EXIT
    xor edi, edi
    syscall

; same_text: compare the texts at rdi and rsi. `je` jumps if they are equal.
same_text:
    mov al, [rdi]
    cmp al, [rsi]
    jne .done
    inc rdi
    inc rsi
    test al, al                     ; both ended: this also sets "equal"
    jnz same_text
.done:
    ret

; read_arg: turn the argument at rdi into a number in rax.
; Anything but plain digits gives 2^64 - 1, which every range check rejects.
; Huge numbers are held at 1000000, as in read_number.
read_arg:
    xor eax, eax
.digit:
    movzx edx, byte [rdi]
    sub edx, '0'
    cmp edx, 9                      ; also fails on the end of an empty text
    ja .bad
    imul rax, rax, 10
    add rax, rdx
    cmp rax, 1000000
    jbe .small
    mov eax, 1000000
.small:
    inc rdi
    cmp byte [rdi], 0
    jne .digit
    ret
.bad:
    mov rax, -1
    ret

; ============================================================================
; GROVER'S SEARCH: THE BUILDING BLOCKS
; ============================================================================
; Everything below ends in do_h, do_t or do_cx. While r14 = 1 they apply the
; gate, while r14 = 0 they write it to the saved file as a line of text. The
; same code makes both, so the saved circuit is the one that runs.

; do_h, do_t: one gate on qubit rdi.   do_cx: control rdi, target rsi.
do_h:
    inc r15
    test r14, r14
    jnz gate_h
    mov al, 'h'
    jmp save_gate
do_t:
    inc r15
    test r14, r14
    jnz gate_t
    mov al, 't'
save_gate:                          ; "h 3": letter in al, qubit in rdi
    push rdi
    call put_char
    pop rdi
    call save_qubit
    mov al, NEWLINE
    jmp put_char
do_cx:
    inc r15
    test r14, r14
    jnz gate_cx
    push rsi
    push rdi
    mov al, 'c'
    call put_char
    mov al, 'x'
    call put_char
    pop rdi
    call save_qubit
    pop rdi
    call save_qubit
    mov al, NEWLINE
    jmp put_char
save_qubit:                         ; " 3": a space and the number in rdi
    push rdi
    mov al, ' '
    call put_char
    pop rax
    jmp put_uint

; save_header: the first line of the saved file, such as "qubits 7".
save_header:
    lea rsi, [str_qubits]
    call put_str
    mov rax, [num_qubits]
    call put_uint
    mov al, NEWLINE
    jmp put_char

; T eight times does nothing, so T seven times undoes one T.
do_tdg:                             ; T-dagger on qubit rdi
    mov ecx, 7
    jmp do_t_times
do_z:                               ; Z on qubit rdi
    mov ecx, 4
do_t_times:                         ; T on qubit rdi, ecx times
    push rbx
    push rbp
    mov rbx, rdi
    mov ebp, ecx
.next:
    mov rdi, rbx
    call do_t
    dec ebp
    jnz .next
    pop rbp
    pop rbx
    ret

; do_x: X = H, Z, H on qubit rdi. It swaps 0 and 1.
do_x:
    push rdi
    call do_h
    mov rdi, [rsp]                  ; the saved qubit, still on the stack
    call do_z
    pop rdi
    jmp do_h

; do_toffoli: flip qubit c (rdx) where qubits a (rdi) and b (rsi) are both 1.
; ON applies a one-qubit block to one of the three; CX_ is a CNOT of two.
%macro ON 2
    mov rdi, [tof_%2]
    call %1
%endmacro
%macro CX_ 2
    mov rdi, [tof_%1]
    mov rsi, [tof_%2]
    call do_cx
%endmacro
do_toffoli:
    mov [tof_a], rdi
    mov [tof_b], rsi
    mov [tof_c], rdx
    ON  do_h, c
    CX_ b, c
    ON  do_tdg, c
    CX_ a, c
    ON  do_t, c
    CX_ b, c
    ON  do_tdg, c
    CX_ a, c
    ON  do_t, b
    ON  do_t, c
    ON  do_h, c
    CX_ a, b
    ON  do_t, a
    ON  do_tdg, b
    CX_ a, b
    ret

; do_mcz: flip the sign of the state where all n search qubits are 1.
; This is H on qubit n-1, a multi-controlled X onto it, then H again.
;
; For n >= 4 the multi-controlled X is a ladder. Rung k puts into helper n+k
; whether qubits 0 to k+1 are all 1. The last rung would be qubit n-1 itself,
; so the ladder has n-3 helpers:
;   rung 0:   Toffoli(0, 1 -> n)
;   rung k:   Toffoli(k+1, n+k-1 -> n+k)
;   top:      Toffoli(n-2, 2n-4 -> n-1)
; Then the rungs again in reverse order, which returns the helpers to 0.
;   rbx = k,  rbp = n
do_mcz:
    push rbx
    push rbp
    mov rbp, [search_n]
    lea rdi, [rbp-1]
    call do_h

    cmp rbp, 3
    ja .ladder
    mov esi, 1                      ; the second control for n = 3,
    je .three
    xor edi, edi                    ; and the target for n = 2
    call do_cx
    jmp .last
.three:
    xor edi, edi
    mov edx, 2
    call do_toffoli
    jmp .last

.ladder:
    xor ebx, ebx
.up:
    call .rung
    inc rbx
    lea rax, [rbp-3]
    cmp rbx, rax
    jb .up
    lea rdi, [rbp-2]
    lea rsi, [rbp+rbp-4]
    lea rdx, [rbp-1]
    call do_toffoli
.down:
    dec rbx
    call .rung
    test rbx, rbx
    jnz .down

.last:
    lea rdi, [rbp-1]
    pop rbp
    pop rbx
    jmp do_h

.rung:                              ; rung number rbx
    lea rdi, [rbx+1]
    lea rsi, [rbp+rbx-1]
    lea rdx, [rbp+rbx]
    test rbx, rbx
    jnz do_toffoli
    xor edi, edi                    ; rung 0 has qubits 0 and 1 as controls
    mov esi, 1
    jmp do_toffoli

; ============================================================================
; GROVER'S SEARCH: THE ALGORITHM
; ============================================================================

; grover_circuit: every gate of the search, in order.
grover_circuit:
    lea rsi, [do_h]
    call on_all                     ; now all 2^n numbers are equally likely
    mov qword [round], 0
.next:
    call do_round
    inc qword [round]
    mov rax, [round]
    cmp rax, [rounds]
    jb .next
    ret

; do_round: one round of the search.
do_round:
    ; Mark the target: only its amplitude changes sign. MCZ marks the state
    ; 11...1, so first turn the target into that state, and afterwards back.
    call flip_zeros
    call do_mcz
    call flip_zeros
    ; Amplify it: this makes the marked amplitude grow and the others shrink.
    lea rsi, [do_h]
    call on_all
    lea rsi, [do_x]
    call on_all
    call do_mcz
    lea rsi, [do_x]
    call on_all
    lea rsi, [do_h]
    jmp on_all

; flip_zeros: X on each search qubit where the target's bit is 0.
;   rbx = qubit
flip_zeros:
    push rbx
    xor ebx, ebx
.next:
    mov rax, [target]
    bt rax, rbx                     ; carry flag = bit rbx of the target
    jc .skip
    mov rdi, rbx
    call do_x
.skip:
    inc rbx
    cmp rbx, [search_n]
    jb .next
    pop rbx
    ret

; on_all: run the function at rsi on every search qubit.
;   rbx = qubit,  rbp = the function
on_all:
    push rbx
    push rbp
    xor ebx, ebx
    mov rbp, rsi
.next:
    mov rdi, rbx
    call rbp
    inc rbx
    cmp rbx, [search_n]
    jb .next
    pop rbp
    pop rbx
    ret

; ============================================================================
; OUTPUT
; ============================================================================

; open_output: open the output file, or choose the screen if there is none.
open_output:
    mov qword [out_fd], 1           ; standard output
    mov rdi, [out_path]
    test rdi, rdi
    jz .done
    mov eax, SYS_OPEN
    mov esi, 0x241                  ; O_WRONLY | O_CREAT | O_TRUNC
    mov edx, 0o644                  ; owner can write, everyone can read
    syscall
    test rax, rax
    js err_create
    mov [out_fd], rax
.done:
    ret

; write_output: the raw array to a file, or text to the screen.
write_output:
    cmp qword [out_path], 0
    je print_state
    mov rsi, r12
    lea rdx, [r13*8]
    call write_all
    ; fall through: close the file

; close_output: close the output file.
close_output:
    mov eax, SYS_CLOSE              ; some disks report errors only here
    mov rdi, [out_fd]
    syscall
    test rax, rax
    js err_write
    ret

; write_all: write rdx bytes from address rsi to out_fd. One write may accept
; only part of the data (at most about 2 GiB), so repeat until all is gone.
write_all:
    test rdx, rdx
    jz .done
    mov eax, SYS_WRITE
    mov rdi, [out_fd]
    syscall
    cmp rax, -EINTR
    je write_all
    test rax, rax
    jle err_write
    add rsi, rax                    ; step past what was written
    sub rdx, rax
    jmp write_all
.done:
    ret

; print_state: one line per non-zero amplitude, such as
;   |10> +0.7071067691 +0.0000000000i
;   rbx = index i, rbp = bit number while printing the index
print_state:
    xor ebx, ebx
.next:
    mov rax, [r12+rbx*8]            ; both floats at once
    mov rcx, 0x7fffffff7fffffff     ; everything except the two sign bits
    test rax, rcx
    jz .skip                        ; +0 or -0 in both parts

    mov al, '|'
    call put_char
    mov rbp, [num_qubits]           ; highest qubit first
.bit:
    dec rbp
    xor eax, eax
    bt rbx, rbp                     ; carry flag = bit rbp of the index
    adc eax, '0'                    ; '0' + carry
    call put_char
    test rbp, rbp
    jnz .bit
    mov al, '>'
    call put_char

    movss xmm0, [r12+rbx*8]         ; real part
    call put_float
    movss xmm0, [r12+rbx*8+4]       ; imaginary part
    call put_float
    mov al, 'i'
    call put_char
    mov al, NEWLINE
    call put_char
.skip:
    inc rbx
    cmp rbx, r13
    jb .next
    ; fall through: write what is left in the buffer

; flush: write out the waiting text and empty the buffer.
flush:
    lea rsi, [outbuf]
    mov rdx, [out_len]
    mov qword [out_len], 0
    jmp write_all

; put_char: add the character in al to the buffer.
put_char:
    lea rdi, [outbuf]
    mov rcx, [out_len]
    mov [rdi+rcx], al
    inc rcx
    mov [out_len], rcx
    cmp rcx, OUTBUF_SIZE
    je flush
    ret

; put_str: add the text at rsi, which ends with a 0 byte.
;   r8 = reading position
put_str:
    mov r8, rsi
.next:
    mov al, [r8]
    test al, al
    jz .done
    inc r8
    call put_char                   ; put_char and flush never touch r8
    jmp .next
.done:
    ret

; put_float: add a space and the float in xmm0 with a sign and ten decimals.
; An amplitude is never larger than about 1, so x * 10^10 fits easily in an
; integer, and the digits of that integer are the digits we want.
;   rax = digits still to do, rcx = position in the text, r8 = 10
; Text layout: [0] space, [1] sign, [2] digit, [3] point, [4..13] decimals
put_float:
    cvtss2sd xmm0, xmm0             ; to float64, for an accurate product
    mulsd xmm0, [ten_to_10]
    cvtsd2si rax, xmm0              ; round to the nearest integer
    lea rsi, [numbuf]
    mov word [rsi], ' +'
    test rax, rax
    jns .positive
    mov byte [rsi+1], '-'
    neg rax
.positive:
    mov byte [rsi+3], '.'
    mov byte [rsi+14], 0
    mov r8d, 10
    mov ecx, 13
.decimal:                           ; last digit first
    xor edx, edx
    div r8                          ; rax = rax / 10, rdx = remainder
    add dl, '0'
    mov [rsi+rcx], dl
    dec ecx
    cmp ecx, 3
    ja .decimal
    add al, '0'                     ; what remains is the digit before the point
    mov [rsi+2], al
    jmp put_str

; put_uint: add the whole number in rax.
;   rsi = position in the text, moving left; r8 = 10
put_uint:
    lea rsi, [numbuf+31]
    mov byte [rsi], 0
    mov r8d, 10
.digit:
    xor edx, edx
    div r8
    add dl, '0'
    dec rsi
    mov [rsi], dl
    test rax, rax
    jnz .digit
    jmp put_str

; ============================================================================
; ERRORS
; ============================================================================

; die:      print "qsim: <message>" to stderr and exit with code 1.
; die_line: the same, with the line number in front of the message.
;   rsi = message
die_line:
    mov r14d, 2                     ; r14 is free now: 2 = show the line number
    jmp die.start
die:
    xor r14d, r14d
.start:
    mov rbx, rsi
    mov qword [out_len], 0          ; drop any unfinished output
    lea rsi, [str_name]
    call put_str
    test r14d, r14d
    jz .message
    lea rsi, [str_line]
    call put_str
    mov rax, r15
    call put_uint
    lea rsi, [str_colon]
    call put_str
.message:
    mov rsi, rbx
    call put_str
    mov al, NEWLINE
    call put_char
    ; Write directly, not with write_all: if stderr itself is broken,
    ; write_all would call die again, for ever.
    mov eax, SYS_WRITE
    mov edi, 2
    lea rsi, [outbuf]
    mov rdx, [out_len]
    syscall
    mov eax, SYS_EXIT
    mov edi, 1
    syscall

FILE_ERROR err_usage,     "usage: qsim circuit.txt [out.bin]"
FILE_ERROR err_open,      "cannot open the circuit file"
FILE_ERROR err_read,      "cannot read the circuit file"
FILE_ERROR err_too_large, "the circuit file is larger than 16 MiB"
FILE_ERROR err_no_qubits, "the circuit file has no 'qubits' line"
FILE_ERROR err_memory,    "not enough memory for the state"
FILE_ERROR err_create,    "cannot create the output file"
FILE_ERROR err_write,     "cannot write the output"
FILE_ERROR err_grover,    "usage: qsim --grover n target [--save file]"
FILE_ERROR err_search,    "the number of search qubits must be a whole number from 2 to 10"
FILE_ERROR err_target,    "the target must be a whole number from 0 to 2^n - 1"
LINE_ERROR err_gate,      "unknown gate (expected h, t, cx or qubits)"
LINE_ERROR err_twice,     "'qubits' may appear only once"
LINE_ERROR err_order,     "the 'qubits' line must come before any gate"
LINE_ERROR err_count,     "the qubit count must be from 1 to 28"
LINE_ERROR err_number,    "expected a whole number"
LINE_ERROR err_range,     "qubit out of range"
LINE_ERROR err_same,      "control and target are the same qubit"
LINE_ERROR err_extra,     "unexpected text at the end of the line"

; Tell the linker that the stack does not need to be executable.
section .note.GNU-stack noalloc noexec nowrite progbits
