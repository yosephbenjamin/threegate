; ============================================================================
; threegate - a state-vector quantum simulator for Linux x86-64, in NASM.
; No libc and no libraries: the program talks to the kernel with `syscall`.
;
;   ./threegate circuit.txt            print the non-zero amplitudes
;   ./threegate circuit.txt out.bin    write the full state to a file
;   ./threegate circuit.txt --bench    print only the time the gates took, in ms
;   ./threegate --grover 5 19          search for 19 among 2^5 numbers, on screen
;   ./threegate --grover 5 19 --save out.txt    also save the circuit it runs
; Two options work with each of these:
;   --threads N    use N threads, 1 to 64 (normally one for each core from
;                  18 qubits up, and one thread below that)
;   --scalar       use the simple code: no AVX2, no merging, one thread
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
SYS_IOCTL   equ 16
SYS_SLEEP   equ 35                  ; nanosleep
SYS_YIELD   equ 24                  ; sched_yield
SYS_CLONE   equ 56
SYS_FUTEX   equ 202
SYS_AFFINITY equ 204                ; sched_getaffinity
SYS_CLOCK   equ 228                 ; clock_gettime
SYS_EXIT_GROUP equ 231              ; end every thread of this program
SYS_RANDOM  equ 318                 ; getrandom

EINTR       equ 4                   ; "interrupted, please try again"
MAX_QUBITS  equ 28
MAX_TEXT    equ 16*1024*1024        ; largest circuit file, in bytes
MAX_THREADS equ 64
CORE_BYTES  equ 1024                ; room for 8192 cores
SPINS       equ 2000                ; how often to look before going to sleep
; A new thread that shares everything with us: VM, FS, FILES, SIGHAND, THREAD
; and SYSVSEM.
CLONE_FLAGS equ 0x100 | 0x200 | 0x400 | 0x800 | 0x10000 | 0x40000
; Without --threads, a smaller state than this (in amplitudes) uses one thread.
; Measured with bench/crossover.py.
THREADED_FROM equ 1 << 18
; Steps in the smallest piece of a job; a step handles 32 or 64 bytes. The
; tests set it to 1 with a build flag, so that tiny states are shared too.
%ifndef MIN_PIECE
%define MIN_PIECE 256
%endif
OUTBUF_SIZE equ 65536
NEWLINE     equ 10
ESCAPE      equ 27                  ; starts a command to the terminal
BAR_WIDTH   equ 42                  ; characters in a full bar
ROW_WIDTH   equ 2 + 6 + 2 + BAR_WIDTH + 1 + 7   ; the widest line of a frame

; ---------------------------------------------------------------------------
; Error macros. Each makes a label to jump to, which prints a message and
; exits with code 1. The text goes in .rodata, then we return to .text.
;   FILE_ERROR label, "text"   ->  threegate: text
;   LINE_ERROR label, "text"   ->  threegate: line 12: text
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

; SAY "text": add the text to the output. Changes what put_str changes.
%macro SAY 1+
section .rodata
%%text: db %1, 0
section .text
    lea rsi, [%%text]
    call put_str
%endmacro

; SAY_NUMBER [variable]: add a whole number.
%macro SAY_NUMBER 1
    mov rax, %1
    call put_uint
%endmacro

; ---------------------------------------------------------------------------
section .bss align=64               ; memory that starts as zero
; These come first because they must be aligned.
mask_a:     resb 32                 ; masks for the AVX2 code, one register each
mask_b:     resb 32
mask_c:     resb 64
; What the threads write to. Each has 64 bytes to itself, because cores pass
; memory to each other in lines of 64 bytes.
ticket:     resb 64                 ; see THREADS
pieces_open: resb 64
sleepers:   resb 64                 ; workers that have gone to sleep
in_path:    resq 1                  ; address of the circuit file name
out_path:   resq 1                  ; address of the output name, 0 if none
num_qubits: resq 1                  ; 0 until a `qubits` line has been read
qubit_a:    resq 1                  ; first qubit of the current gate
qubit_b:    resq 1                  ; second qubit (the target of cx)
text_len:   resq 1                  ; bytes in the circuit file
out_fd:     resq 1                  ; file that flush writes to
out_len:    resq 1                  ; bytes waiting in outbuf
is_bench:   resq 1                  ; 1 = --bench was given
is_scalar:  resq 1                  ; 1 = --scalar was given: the old code path
run_qubit:  resq 1                  ; the qubit of the T gates that are waiting
run_length: resq 1                  ; how many T gates are waiting
is_fast:    resq 1                  ; 1 = use AVX2
; The current job of the AVX2 code; see run_job.
job_kernel: resq 1
job_low:    resq 1
job_high:   resq 1
job_ones:   resq 1
job_distance: resq 1
job_steps:  resq 1
job_piece:  resq 1                  ; steps in one piece
num_threads: resq 1                 ; from --threads; 0 = one for each core
has_workers: resq 1                 ; 1 = there are more threads than one
started:    resq 1                  ; --bench: the clock before the first gate
clock:      resq 2                  ; the kernel's answer: seconds, nanoseconds
search_n:   resq 1                  ; --grover: number of search qubits, n
target:     resq 1                  ; --grover: the number to look for
rounds:     resq 1                  ; --grover: how many rounds, K
round:      resq 1                  ; --grover: rounds finished so far
measured:   resq 1                  ; --grover: the number we measured
first_row:  resq 1                  ; --grover: first number in the picture
row_count:  resq 1                  ; --grover: how many numbers it shows
label_size: resq 1                  ; --grover: characters for a number
frame_size: resq 1                  ; --grover: lines in one frame
is_screen:  resq 1                  ; --grover: 1 = a terminal, so pause
redraw:     resq 1                  ; --grover: 1 = draw over the last frame
window:     resw 4                  ; terminal size: rows, columns, 2 unused
random:     resq 1                  ; 8 random bytes from the kernel
total:      resq 1                  ; float64: sum of all the chances
chance:     resq 1024               ; float64: the chance of each number
tof_a:      resq 1                  ; the three qubits of the current Toffoli
tof_b:      resq 1
tof_c:      resq 1
numbuf:     resb 32                 ; space to build one number as text
outbuf:     resb OUTBUF_SIZE        ; text waiting to be written
cores:      resb CORE_BYTES         ; one bit for each core we may use
stacks:     resb MAX_THREADS * 4096 ; for the workers; the first is not used
text:       resb MAX_TEXT + 1       ; the circuit file, plus one newline

; ---------------------------------------------------------------------------
section .rodata                     ; constants
align 16
inv_sqrt2:  dd 0.70710678118654752, 0.70710678118654752, 0.0, 0.0
flip_first: dd 0x80000000, 0, 0, 0  ; only the sign bit of the first float
ten_to_10:  dq 1.0e10
bar_scale:  dq 42.0                 ; BAR_WIDTH
per_mille:  dq 1000.0               ; 12.3% is 123 thousandths
millionth:  dq 1.0e6
two_to_m53: dq 0x3CA0000000000000   ; 2^-53 as a float64
; How to apply k T gates at once to an amplitude (x, y); see scalar_turn.
; Each row holds masks that flip a sign, or keep a number or drop it.
FLIP        equ 0x80000000          ; flips a sign
KEEP        equ 0xFFFFFFFF          ; keeps a number; 0 drops it
align 16
turns:                              ; for (x, y), for (y, x), signs for even k
    dd    0,    0,    0,    0,    0,    0, 0, 0   ; k = 0: not used
    dd    0,    0, FLIP,    0,    0,    0, 0, 0   ; 1: ( x - y,  y + x) / sqrt(2)
    dd    0,    0, KEEP, KEEP, FLIP,    0, 0, 0   ; 2: (-y, x)
    dd FLIP, FLIP, FLIP,    0,    0,    0, 0, 0   ; 3: (-x - y, -y + x) / sqrt(2)
    dd KEEP, KEEP,    0,    0, FLIP, FLIP, 0, 0   ; 4: (-x, -y)
    dd FLIP, FLIP,    0, FLIP,    0,    0, 0, 0   ; 5: (-x + y, -y - x) / sqrt(2)
    dd    0,    0, KEEP, KEEP,    0, FLIP, 0, 0   ; 6: (y, -x)
    dd    0,    0,    0, FLIP,    0,    0, 0, 0   ; 7: ( x + y,  y - x) / sqrt(2)
; For qubit 0, 1, and 2 or higher: which of the four amplitudes in a register
; have a 1 for that qubit.
align 32
inside:     dq 0, -1, 0, -1
            dq 0, 0, -1, -1
            dq -1, -1, -1, -1
sign_bits:  times 8 dd FLIP
half_second: dq 0, 500000000        ; seconds, nanoseconds
; The setting for float calculations (MXCSR). 0x1F80 is the normal one. The two
; extra bits are about denormals: numbers below 1.2e-38, too small for the
; normal format, which the processor handles very slowly. Bit 15, flush to zero:
; a result that small becomes 0. Bit 6, denormals are zero: so does an input.
; A search leaves many of them behind in places that should be exactly 0.
no_denormals: dd 0x1F80 | (1 << 15) | (1 << 6)
str_name:   db "threegate: ", 0
str_line:   db "line ", 0
str_colon:  db ": ", 0
str_qubits: db "qubits ", 0
str_grover: db "--grover", 0
str_save:   db "--save", 0
str_bench:  db "--bench", 0
str_scalar: db "--scalar", 0
str_threads: db "--threads", 0
; The best number of rounds for n = 0 to 10 (0 and 1 are not used).
round_table: db 0, 0, 1, 2, 3, 4, 6, 8, 12, 17, 25

; ============================================================================
section .text

; The kernel starts us with the command line on the stack:
;   [rsp] = argument count (the program name counts as one)
;   [rsp+8] = program name, [rsp+16] = first argument, [rsp+24] = second
; The list ends with a 0, so [rsp+24] is 0 when there is no second argument.
_start:
    ldmxcsr [no_denormals]          ; each thread has its own: see worker too
    cmp qword [rsp], 2
    jb err_usage
    mov rdi, rsp
    call take_options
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
    test rax, rax
    jz .paths_ok
    cmp qword [is_bench], 0
    jne err_usage                   ; --bench writes no output file
.paths_ok:
    call read_circuit
    xor r14d, r14d                  ; pass 1: only check the circuit
    call process_circuit
    call open_output                ; find a bad output path before the work
    call alloc_state
    mov r14d, 1                     ; pass 2: apply the gates
    call read_clock
    mov [started], rax
    call start_workers
    call process_circuit
    cmp qword [is_bench], 0
    jne .bench
    call write_output
    jmp .exit
.bench:
    call read_clock
    sub rax, [started]
    add rax, 500                    ; to the nearest microsecond
    xor edx, edx
    mov ecx, 1000
    div rcx
    mov r9d, 3                      ; microseconds with three decimals: ms
    xor r10d, r10d
    call put_number
    mov al, NEWLINE
    call put_char
    call flush
.exit:
    mov eax, SYS_EXIT_GROUP
    xor edi, edi                    ; exit code 0
    syscall

; take_options: take the options that may stand anywhere out of the command
; line, so that the code after it sees only the other arguments.
;   rdi = address of the argument count, with the arguments after it
;   r8 = next argument to look at,  r9 = where the next one we keep goes
take_options:
    mov r10, rdi
    lea r8, [rdi+16]                ; step over the count and the program name
    mov r9, r8
.next:
    mov rdi, [r8]
    add r8, 8
    test rdi, rdi
    jz .done
    lea rsi, [str_bench]
    call same_text
    je .bench
    mov rdi, [r8-8]
    lea rsi, [str_scalar]
    call same_text
    je .scalar
    mov rdi, [r8-8]
    lea rsi, [str_threads]
    call same_text
    je .threads
    mov rdi, [r8-8]                 ; not an option: keep it
    mov [r9], rdi
    add r9, 8
    jmp .next
.bench:
    mov qword [is_bench], 1
    jmp .next
.scalar:
    mov qword [is_scalar], 1
    jmp .next
.threads:
    mov rdi, [r8]                   ; the number is the next argument
    test rdi, rdi
    jz err_threads                  ; there is none
    add r8, 8
    call read_arg
    dec rax                         ; now 0 to 63 is right, so one check will do
    cmp rax, MAX_THREADS - 1
    ja err_threads
    inc rax
    mov [num_threads], rax
    jmp .next
.done:
    mov qword [r9], 0               ; the list still ends with a 0
    sub r9, r10
    shr r9, 3
    dec r9
    mov [r10], r9                   ; how many are left
    ret

; read_clock: nanoseconds on the monotonic clock, in rax.
read_clock:
    mov eax, SYS_CLOCK
    mov edi, 1                      ; CLOCK_MONOTONIC
    lea rsi, [clock]
    syscall
    imul rax, [clock], 1000000000
    add rax, [clock+8]
    ret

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
    jmp finish_run                  ; T gates may still be waiting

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
    ; fall through

; choose_path: use AVX2 if we may, if we can and if the state is big enough.
; A state of fewer than 16 amplitudes (1 to 3 qubits) uses the scalar code:
; 2 amplitudes do not fill a register, and with 4 or 8 nothing is gained.
choose_path:
    cmp qword [is_scalar], 0
    jne .done
    cmp r13, 16
    jb .done
    call has_avx2
    mov [is_fast], rax
.done:
    ret

; has_avx2: rax = 1 if both the processor and the kernel support AVX2. The
; kernel has to save the ymm registers when it switches between programs.
; cpuid changes rax, rbx, rcx and rdx.
has_avx2:
%ifndef NO_AVX2                     ; a build flag for the tests: pretend not
    push rbx
    xor eax, eax
    cpuid
    cmp eax, 7                      ; the highest question cpuid can answer
    jb .no
    mov eax, 1
    cpuid
    not ecx
    test ecx, (1 << 27) | (1 << 28) ; xgetbv may be used, and AVX exists
    jnz .no
    xor ecx, ecx
    xgetbv                          ; which registers the kernel saves
    not eax
    test eax, 110b                  ; xmm and the upper halves of ymm
    jnz .no
    mov eax, 7
    xor ecx, ecx
    cpuid
    bt ebx, 5                       ; AVX2 exists
    jnc .no
    mov eax, 1
    pop rbx
    ret
.no:
    pop rbx
%endif
    xor eax, eax
    ret

; ============================================================================
; GATES
; ============================================================================

; The program calls gate_h, gate_t and gate_cx. T gates are not applied at
; once: as long as the next gate is a T on the same qubit, gate_t only counts.
; Anything else first calls finish_run, which applies the whole run in one pass.
; With --scalar nothing waits, and every T is a pass of its own.

; gate_t: T on qubit q (rdi).
gate_t:
    cmp qword [is_scalar], 0
    jne scalar_t
    cmp qword [run_length], 0
    je .new
    cmp rdi, [run_qubit]
    je .count
    push rdi                        ; a run on another qubit ends here
    call finish_run
    pop rdi
.new:
    mov [run_qubit], rdi
.count:
    inc qword [run_length]
    ret

; finish_run: apply the T gates that are waiting, if there are any.
finish_run:
    mov rcx, [run_length]
    mov qword [run_length], 0
    and ecx, 7                      ; eight T gates do nothing
    jz .done
    mov rdi, [run_qubit]
    cmp qword [is_fast], 0
    jne fast_turn
    cmp ecx, 1
    je scalar_t
    jmp scalar_turn
.done:
    ret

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
    push rdi
    call finish_run
    pop rdi
    cmp qword [is_fast], 0
    jne fast_h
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

; scalar_t: T on qubit q (rdi).
; Every amplitude whose bit q is 1 is multiplied by (1 + i)/sqrt(2):
;   (x + iy)(1 + i)/sqrt(2) = ((x - y) + i(x + y)) / sqrt(2)
; The blocks are the same as in gate_h; here only the second half changes.
;   r8  = 2^q
;   r10 = index of the amplitude,  r11 = end of the block
;   xmm0 = (x, y),  xmm1 = (-y, x)
;   xmm3 = 1/sqrt(2),  xmm4 = mask that flips the sign of the first float
scalar_t:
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

; scalar_turn: a run of k T gates on qubit q (rdi), in one pass. k is in rcx,
; from 1 to 7. T twice is a multiplication by i, which turns (x, y) into
; (-y, x). So an even run only swaps and flips signs, without any arithmetic:
;   the result is (x, y) or (y, x), with some signs flipped
; and an odd run needs one multiplication, not k:
;   the result is ((x, y) + (y, x), with some signs flipped first) / sqrt(2)
; The table `turns` says what to flip or keep for each k. The loops are the
; same as in scalar_t.
;   xmm0 = (x, y),  xmm1 = (y, x),  xmm3 = 1/sqrt(2)
;   xmm4, xmm5 = the masks for xmm0 and xmm1,  xmm6 = the signs for even k
scalar_turn:
    mov eax, ecx
    shl eax, 5                      ; 32 bytes for each k
    lea rsi, [turns]
    movsd xmm4, [rsi+rax]
    movsd xmm5, [rsi+rax+8]
    movsd xmm6, [rsi+rax+16]
    movaps xmm3, [inv_sqrt2]
    mov eax, ecx                    ; k, to test for odd or even below
    mov ecx, edi
    mov r8d, 1
    shl r8, cl
    mov r10, r8
.block:
    lea r11, [r10+r8]
.next:
    movsd xmm0, [r12+r10*8]
    movaps xmm1, xmm0
    shufps xmm1, xmm1, 0xE1
    test al, 1
    jz .even
    xorps xmm0, xmm4
    xorps xmm1, xmm5
    addps xmm0, xmm1
    mulps xmm0, xmm3
    jmp .store
.even:
    andps xmm0, xmm4                ; one of the two becomes 0
    andps xmm1, xmm5
    orps xmm0, xmm1
    xorps xmm0, xmm6
.store:
    movsd [r12+r10*8], xmm0
    inc r10
    cmp r10, r11
    jb .next
    add r10, r8
    cmp r10, r13
    jb .block
    ret

; gate_cx: CNOT with control qubit c (rdi) and target qubit t (rsi).
; For each index i with bit c = 1 and bit t = 0, swap a_i and a_(i + 2^t).
;   r8  = 2^c,  r9 = 2^t,  r10 = 2^c + 2^t (both bits)
;   r11 = i,  rax and rdx = the two amplitudes, moved as plain 8-byte values
gate_cx:
    push rdi
    push rsi
    call finish_run
    pop rsi
    pop rdi
    cmp qword [is_fast], 0
    jne fast_cx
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
; GATES, FOUR AMPLITUDES AT A TIME (AVX2)
; ============================================================================
; A ymm register holds 8 floats: four amplitudes whose indexes differ only in
; bits 0 and 1. So a gate on qubit 2 or higher works on whole registers, and a
; gate on qubit 0 or 1 has to move amplitudes around inside one register.
;
; Every gate is a "job": a small loop (its kernel) that runs over registers.
; One step of the loop handles one register, or one pair of registers that are
; `distance` apart. Some index bits stay fixed during a job. H on qubit 5, for
; example, visits the indexes where bit 5 is 0, and reaches the others as the
; second register of the pair.
;
; The steps of a job are numbered 0, 1, 2, ... and no two of them touch the same
; amplitude. So a job can be cut into parts anywhere.
;
; fast_h, fast_turn and fast_cx describe the job in these registers, and then
; jump to run_job:
;   rdx = kernel
;   r8, r9 = the fixed bits, as 2^q, the lower one first; 0 if not used
;   r10 = the fixed bits that are 1, added to every index
;   r11 = distance to the second register of the pair, in amplitudes

; fast_h: H on qubit q (rdi).
fast_h:
    mov ecx, edi
    mov r8d, 1
    shl r8, cl                      ; 2^q
    xor r9d, r9d
    xor r10d, r10d
    mov r11, r8
    lea rdx, [kernel_h]
    cmp edi, 2
    jae run_job
    ; Inside one register: every register is visited, and no bit is fixed.
    xor r8d, r8d
    xor r11d, r11d
    mov eax, edi
    shl eax, 5                      ; 32 bytes for each row of masks
    lea rcx, [inside]
    vmovaps ymm0, [rcx+rax]         ; the amplitudes where bit q is 1
    vandps ymm0, ymm0, [sign_bits]
    vmovaps [mask_a], ymm0          ; they change sign
    lea rdx, [kernel_h0]
    lea rcx, [kernel_h1]
    test edi, edi
    cmovnz rdx, rcx
    jmp run_job

; fast_turn: k T gates (rcx) on qubit q (rdi); see scalar_turn.
;   rsi = the row of `turns` for k
;   ymm3 = ones for the amplitudes that change, zeros for the others
fast_turn:
    mov eax, ecx
    shl eax, 5
    lea rsi, [turns]
    add rsi, rax
    vbroadcastsd ymm0, [rsi]        ; the masks for (x, y), four times
    vbroadcastsd ymm1, [rsi+8]      ; the masks for (y, x)
    vbroadcastsd ymm2, [rsi+16]     ; the signs for even k
    lea rdx, [kernel_even]
    test ecx, 1
    lea rax, [kernel_odd]
    cmovnz rdx, rax

    mov eax, edi
    mov r9d, 2
    cmp eax, r9d
    cmova eax, r9d                  ; row 2 is for every qubit from 2 up
    shl eax, 5
    lea r9, [inside]
    vmovaps ymm3, [r9+rax]
    test ecx, 1
    jnz .odd
    vpcmpeqd ymm4, ymm4, ymm4       ; all ones: amplitudes that do not change
    vblendvps ymm0, ymm4, ymm0, ymm3        ; keep their (x, y)
    vandps ymm1, ymm1, ymm3                 ; and drop their (y, x)
    vandps ymm3, ymm2, ymm3
.odd:
    vmovaps [mask_a], ymm0
    vmovaps [mask_b], ymm1
    vmovaps [mask_c], ymm3          ; odd: who changes; even: the signs

    xor r9d, r9d
    xor r11d, r11d
    xor r8d, r8d
    xor r10d, r10d
    cmp edi, 2
    jb run_job                      ; qubit 0 or 1: visit every register
    mov ecx, edi
    mov r8d, 1
    shl r8, cl
    mov r10, r8                     ; only the indexes where bit q is 1
    jmp run_job

; fast_cx: CNOT with control qubit c (rdi) and target qubit t (rsi).
fast_cx:
    mov ecx, edi
    mov r8d, 1
    shl r8, cl                      ; 2^c
    mov ecx, esi
    mov eax, 1
    shl rax, cl                     ; 2^t
    xor r9d, r9d
    mov r10, r8
    xor r11d, r11d
    cmp esi, 2
    jb .target_inside
    mov r11, rax
    cmp edi, 2
    jb .control_inside
    ; Both outside: swap whole registers where c = 1.
    lea rdx, [kernel_swap]
    mov r9, rax
    cmp r8, r9
    jb run_job
    xchg r8, r9                     ; the lower bit goes first
    jmp run_job
.control_inside:                    ; swap half of each register in the pair
    mov r8, rax
    xor r10d, r10d
    lea rdx, [kernel_cx_0t]
    lea rcx, [kernel_cx_1t]
    test edi, edi
    cmovnz rdx, rcx
    jmp run_job
.target_inside:
    cmp edi, 2
    jb .both_inside
    lea rdx, [kernel_cx_c0]         ; rearrange the registers where c = 1
    lea rcx, [kernel_cx_c1]
    test esi, esi
    cmovnz rdx, rcx
    jmp run_job
.both_inside:                       ; rearrange every register
    xor r8d, r8d
    xor r10d, r10d
    lea rdx, [kernel_cx_10]
    lea rcx, [kernel_cx_01]
    test esi, esi
    cmovnz rdx, rcx
    ; fall through

; run_job: run every step of the job.
;   rcx = number of steps: N/4 registers, halved for every fixed bit
run_job:
    mov [job_kernel], rdx
    mov [job_low], r8
    mov [job_high], r9
    mov [job_ones], r10
    mov [job_distance], r11
    mov rcx, r13
    shr rcx, 2
    test r8, r8
    jz .counted                     ; then r9 is 0 too
    shr rcx, 1
    test r9, r9
    jz .counted
    shr rcx, 1
.counted:
    cmp qword [has_workers], 0
    je .alone
    cmp rcx, MIN_PIECE
    ja share_job
.alone:
    xor eax, eax
    ; fall through

; run_steps: run part of the job.
;   rax = number of the first step,  rcx = how many steps (at least 1)
; The step number has no place for the fixed bits, so push zeros in there:
; everything from bit b up moves one place to the left, which is the same as
; adding it once more. Then the kernel gets:
;   rax = position in the state, in bytes, with all fixed bits 0
;   rsi, rdi = what to add to it for the first and second register of the pair
;   r8, r9 = used to step to the next position: see NEXT_STEP
;   ymm4, ymm5, ymm6 = mask_a, mask_b, mask_c,  ymm7 = 1/sqrt(2) eight times
run_steps:
    mov r8, [job_low]
    mov r9, [job_high]
    shl rax, 2                      ; four amplitudes in a register
    mov rdx, r8
    neg rdx                         ; ones from bit b up (0 if not used)
    and rdx, rax
    add rax, rdx
    mov rdx, r9
    neg rdx
    and rdx, rax
    add rax, rdx
    shl rax, 3                      ; 8 bytes in an amplitude
    or r9, r8
    shl r9, 3
    lea r8, [r9+32]
    not r9
    mov rsi, [job_ones]
    lea rsi, [r12+rsi*8]
    mov rdi, [job_distance]
    lea rdi, [rsi+rdi*8]
    vmovaps ymm4, [mask_a]
    vmovaps ymm5, [mask_b]
    vmovaps ymm6, [mask_c]
    vbroadcastss ymm7, [inv_sqrt2]
    jmp [job_kernel]

; KERNEL name, body: the loop around the body of a kernel.
; To step to the next position, add 32 bytes, but jump over the fixed bits. If
; those bits are filled with ones first, the carry of the addition runs right
; through them. Then clear them again. r8 does the fill and the 32 at once.
; vzeroupper at the end: without it, later SSE code would be slow.
%macro KERNEL 2
align 16
%1:
.next:
    %2
    add rax, r8
    and rax, r9
    dec rcx
    jnz .next
    vzeroupper
    ret
%endmacro

; H on a pair of registers; the same calculation as in gate_h.
%macro H_PAIR 0
    vmovups ymm0, [rsi+rax]         ; a_i
    vmovups ymm1, [rdi+rax]         ; a_j
    vaddps ymm2, ymm0, ymm1
    vsubps ymm3, ymm0, ymm1
    vmulps ymm2, ymm2, ymm7
    vmulps ymm3, ymm3, ymm7
    vmovups [rsi+rax], ymm2
    vmovups [rdi+rax], ymm3
%endmacro

; H inside one register. %1 is the order that puts every amplitude in the place
; of its partner: 0xB1 = (1, 0, 3, 2) and 0x4E = (2, 3, 0, 1).
; For qubit 0:  (a1, a0, a3, a2) + (a0, -a1, a2, -a3).
%macro H_INSIDE 1
    vmovups ymm0, [rsi+rax]
    vpermpd ymm1, ymm0, %1
    vxorps ymm0, ymm0, ymm4
    vaddps ymm0, ymm0, ymm1
    vmulps ymm0, ymm0, ymm7
    vmovups [rsi+rax], ymm0
%endmacro

; A run of T, for an odd and for an even number; see scalar_turn.
%macro TURN_ODD 0
    vmovups ymm0, [rsi+rax]         ; (x, y)
    vpermilps ymm1, ymm0, 0xB1      ; (y, x)
    vxorps ymm2, ymm0, ymm4
    vxorps ymm1, ymm1, ymm5
    vaddps ymm2, ymm2, ymm1
    vmulps ymm2, ymm2, ymm7
    vblendvps ymm0, ymm0, ymm2, ymm6        ; only where the qubit is 1
    vmovups [rsi+rax], ymm0
%endmacro
%macro TURN_EVEN 0
    vmovups ymm0, [rsi+rax]
    vpermilps ymm1, ymm0, 0xB1
    vandps ymm0, ymm0, ymm4
    vandps ymm1, ymm1, ymm5
    vorps ymm0, ymm0, ymm1
    vxorps ymm0, ymm0, ymm6
    vmovups [rsi+rax], ymm0
%endmacro

; CNOT: swap two registers, swap the amplitudes of a pair of registers that
; are marked in %1, or put the amplitudes of one register in the order %1.
%macro SWAP 0
    vmovups ymm0, [rsi+rax]
    vmovups ymm1, [rdi+rax]
    vmovups [rsi+rax], ymm1
    vmovups [rdi+rax], ymm0
%endmacro
%macro SWAP_SOME 1
    vmovups ymm0, [rsi+rax]
    vmovups ymm1, [rdi+rax]
    vblendpd ymm2, ymm0, ymm1, %1
    vblendpd ymm3, ymm1, ymm0, %1
    vmovups [rsi+rax], ymm2
    vmovups [rdi+rax], ymm3
%endmacro
%macro REORDER 1
    vpermpd ymm0, [rsi+rax], %1
    vmovups [rsi+rax], ymm0
%endmacro

KERNEL kernel_h,     H_PAIR
KERNEL kernel_h0,    H_INSIDE 0xB1
KERNEL kernel_h1,    H_INSIDE 0x4E
KERNEL kernel_odd,   TURN_ODD
KERNEL kernel_even,  TURN_EVEN
KERNEL kernel_swap,  SWAP
KERNEL kernel_cx_0t, SWAP_SOME 1010b    ; control 0: amplitudes 1 and 3
KERNEL kernel_cx_1t, SWAP_SOME 1100b    ; control 1: amplitudes 2 and 3
KERNEL kernel_cx_c0, REORDER 0xB1       ; target 0: (1, 0, 3, 2)
KERNEL kernel_cx_c1, REORDER 0x4E       ; target 1: (2, 3, 0, 1)
KERNEL kernel_cx_10, REORDER 0xB4       ; control 1, target 0: (0, 1, 3, 2)
KERNEL kernel_cx_01, REORDER 0x6C       ; control 0, target 1: (0, 3, 2, 1)

; ============================================================================
; THREADS
; ============================================================================
; The main thread describes a job and cuts it into pieces. Then all threads,
; the main one too, take pieces until there are none left. A fast core simply
; comes back for the next piece sooner, so it never waits for a slow one.
;
; `ticket` holds two 32-bit numbers, which always change together:
;   low half  = pieces that nobody has taken yet
;   high half = number of the job, so that a sleeping worker sees a new one
; `pieces_open` counts the pieces that are not finished. The main thread goes on
; only when it is 0. So while a thread holds a piece, the job cannot change.

; start_workers: start the extra threads, once. They run until the program
; ends. SYS_EXIT_GROUP ends all threads at once, and so does a signal.
;   rbx = how many are still to start
start_workers:
    cmp qword [is_fast], 0
    je .none                        ; the scalar code uses one thread
    mov rax, [num_threads]
    test rax, rax
    jnz .known                      ; --threads is always obeyed
    cmp r13, THREADED_FROM
    jb .none
    ; No --threads: one for every core this process may use. The kernel fills
    ; in one bit for each, and returns how many bytes it wrote.
    mov eax, SYS_AFFINITY
    xor edi, edi                    ; this process
    mov esi, CORE_BYTES
    lea rdx, [cores]
    syscall
    xor eax, eax
    mov ecx, CORE_BYTES / 8
.count:
    popcnt rsi, [rdx+rcx*8-8]       ; how many bits are 1
    add rax, rsi
    dec ecx
    jnz .count
    mov ecx, MAX_THREADS
    cmp rax, rcx
    cmova rax, rcx
.known:
    cmp rax, 1
    jbe .none                       ; 0 would mean that the question failed
    push rbx
    lea rbx, [rax-1]
.start:
    mov eax, SYS_CLONE
    mov edi, CLONE_FLAGS
    mov rsi, rbx
    shl rsi, 12                     ; 4096 bytes of stack for each worker
    lea rdx, [stacks]
    add rsi, rdx                    ; a stack grows down, so this is its end
    xor edx, edx
    xor r10d, r10d
    xor r8d, r8d
    syscall
    test rax, rax
    jz worker                       ; 0: we are the new thread
    js .enough                      ; the kernel refused: go on with fewer
    mov qword [has_workers], 1
    dec rbx
    jnz .start
.enough:
    pop rbx
.none:
    ret

; worker: what every extra thread does. It starts with a copy of the main
; thread's registers, so r12 and r13 already hold the state and N.
;   rbx = number of the last job we saw
worker:
    ldmxcsr [no_denormals]          ; the setting belongs to one thread
.work:
    call take_pieces
    mov ecx, SPINS
.wait:                              ; the next job usually comes very soon
    cmp dword [ticket], 0
    jne .work
    pause
    dec ecx
    jnz .wait
    ; Nothing for a while: sleep until the job number changes. If it changes
    ; between these lines, the kernel sees that and returns at once.
    mov ebx, [ticket+4]
    lock inc qword [sleepers]
    cmp dword [ticket], 0
    jne .awake
    mov eax, SYS_FUTEX
    lea rdi, [ticket+4]
    mov esi, 128                    ; FUTEX_WAIT, only for this process
    mov edx, ebx                    ; sleep only if it is still this number
    xor r10d, r10d                  ; no time limit
    syscall
.awake:
    lock dec qword [sleepers]
    jmp .work

; take_pieces: take pieces of the job and run them, until none are left.
; cmpxchg writes the new ticket only if the ticket is still what we read, so two
; threads can never take the same piece.
take_pieces:
    mov rax, [ticket]
.try:
    test eax, eax
    jz .done
    lea rdx, [rax-1]
    lock cmpxchg [ticket], rdx      ; if it fails, rax = the ticket now
    jne .try
    dec eax                         ; the number of our piece
    mov rdx, [job_piece]
    imul rax, rdx                   ; its first step
    mov rcx, [job_steps]
    sub rcx, rax                    ; the last piece may be shorter
    cmp rcx, rdx
    cmova rcx, rdx
    call run_steps
    lock dec qword [pieces_open]
    jmp take_pieces
.done:
    ret

; share_job: run a job of rcx steps with all threads. A piece is 1/512 of the
; job, but not less than MIN_PIECE steps: then taking it would cost too much.
share_job:
    mov [job_steps], rcx
    mov rax, rcx
    shr rcx, 9
    mov edx, MIN_PIECE
    cmp rcx, rdx
    cmovb rcx, rdx
    mov [job_piece], rcx
    lea rax, [rax+rcx-1]
    xor edx, edx
    div rcx                         ; rax = number of pieces, rounded up
    mov [pieces_open], rax
    mov edx, [ticket+4]
    inc edx
    shl rdx, 32
    or rax, rdx
    xchg [ticket], rax              ; now the workers can see the job
    cmp qword [sleepers], 0
    je .work
    mov eax, SYS_FUTEX
    lea rdi, [ticket+4]
    mov esi, 129                    ; FUTEX_WAKE, only for this process
    mov edx, MAX_THREADS
    syscall
.work:
    call take_pieces
.again:
    mov ecx, SPINS
.wait:                              ; for the pieces that others still have
    cmp qword [pieces_open], 0
    je .done
    pause
    dec ecx
    jnz .wait
    mov eax, SYS_YIELD              ; perhaps a worker needs this core
    syscall
    jmp .again
.done:
    vzeroupper                      ; the masks were prepared in ymm registers
    ret

; ============================================================================
; GROVER'S SEARCH: THE COMMAND
; ============================================================================

; grover: run `threegate --grover n target [--save file]`. We arrive by a jump from
; _start, so the command line is still on the stack:
;   [rsp+24] = n, [rsp+32] = target, [rsp+40] = --save, [rsp+48] = file name
grover:
    cmp qword [is_bench], 0
    jne err_grover                  ; --bench is for circuit files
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
    call start_workers
    mov r14d, 1
    xor r15d, r15d
    call plan_picture
    SAY "Looking for "
    SAY_NUMBER [target]
    SAY " among "
    mov ecx, [search_n]
    mov eax, 1
    shl eax, cl
    call put_uint
    SAY " numbers, using only H, T and CNOT", NEWLINE, NEWLINE
    call grover_circuit             ; draws a frame after every round
    call measure
    call put_summary
    call flush

    mov eax, SYS_EXIT_GROUP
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
    call show_round
.next:
    call do_round
    inc qword [round]
    call show_round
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
; GROVER'S SEARCH: THE PICTURE AND THE MEASUREMENT
; ============================================================================

; plan_picture: choose the rows to show, and look at where the output goes.
plan_picture:
    mov rcx, [search_n]
    mov r8d, 1
    shl r8, cl                      ; r8 = 2^n
    cmp rcx, 5
    ja .part
    mov qword [first_row], 0        ; n <= 5: every number
    mov [row_count], r8
    mov qword [label_size], 2
    lea rax, [r8+2]                 ; "Round" line, empty line, rows
    jmp .screen
.part:
    ; The target and seven neighbours: start 3 before the target, but not
    ; before 0 and not after 2^n - 8.
    mov rax, [target]
    sub rax, 3
    xor edx, edx
    test rax, rax
    cmovs rax, rdx
    sub r8, 8
    cmp rax, r8
    cmova rax, r8
    mov [first_row], rax
    mov qword [row_count], 8
    mov qword [label_size], 6       ; as wide as the word "others"
    mov eax, 8 + 3                  ; the line for the others is one more
.screen:
    mov [frame_size], rax

    ; Asking for the window size fails when the output is not a terminal.
    mov eax, SYS_IOCTL
    mov edi, 1
    mov esi, 0x5413                 ; TIOCGWINSZ
    lea rdx, [window]
    syscall
    test rax, rax
    js .done
    mov qword [is_screen], 1
    ; Draw in place only if a frame fits, because the cursor cannot go back
    ; to lines that have scrolled away. Size 0 means "unknown": assume it fits.
    movzx eax, word [window]
    test eax, eax
    jz .fits
    cmp rax, [frame_size]
    jbe .done
    movzx eax, word [window+2]
    cmp eax, ROW_WIDTH
    jb .done
.fits:
    mov qword [redraw], 1
.done:
    ret

; show_round: draw the picture for the current state. Does nothing while the
; circuit is being saved (r14 = 0).
;   rbx = the number in this row,  rbp = end of the rows
show_round:
    test r14, r14
    jnz .show
    ret
.show:
    push rbx
    push rbp
    call finish_run                 ; the state must be up to date
    call find_chances

    cmp qword [round], 0
    je .draw                        ; nothing on the screen yet
    cmp qword [is_screen], 0
    je .below
    mov eax, SYS_SLEEP              ; leave the last frame up for a moment
    lea rdi, [half_second]
    xor esi, esi
    syscall
    cmp qword [redraw], 0
    je .below
    SAY ESCAPE, "["                 ; ESC [ 34 A moves the cursor up 34 lines
    SAY_NUMBER [frame_size]
    mov al, 'A'
    call put_char
    jmp .draw
.below:
    mov al, NEWLINE
    call put_char

.draw:
    SAY "Round "
    SAY_NUMBER [round]
    SAY " of "
    SAY_NUMBER [rounds]
    SAY NEWLINE, NEWLINE

    mov rbx, [first_row]
    mov rbp, rbx
    add rbp, [row_count]
.row:
    mov eax, ' '
    mov ecx, '>'
    cmp rbx, [target]
    cmove eax, ecx                  ; the target's row starts with >
    call put_char
    mov al, ' '
    call put_char
    mov rax, rbx
    xor r9d, r9d
    mov r10, [label_size]
    call put_number
    lea rcx, [chance]
    movsd xmm0, [rcx+rbx*8]
    call put_bar
    inc rbx
    cmp rbx, rbp
    jb .row

    cmp qword [search_n], 5
    jbe .done
    ; One line for all the others: the total minus the rows above.
    SAY "  others"
    movsd xmm0, [total]
    lea rcx, [chance]
    mov rbx, [first_row]
.subtract:
    subsd xmm0, [rcx+rbx*8]
    inc rbx
    cmp rbx, rbp
    jb .subtract
    call put_bar
.done:
    call flush                      ; make this frame visible now
    pop rbp
    pop rbx
    ret

; find_chances: the chance of a state is |a|^2 = x^2 + y^2. The helpers are
; the bits above bit n-1, so index AND (2^n - 1) is the search number; the
; chances of states with the same number are added up. All in float64.
;   r8 = 2^n - 1,  r9 = chance,  r10 = index,  r11 = search number
;   xmm2 = total
find_chances:
    mov ecx, [search_n]
    mov r8d, 1
    shl r8, cl
    dec r8
    lea r9, [chance]
    mov r10, r8
.clear:
    mov qword [r9+r10*8], 0
    dec r10
    jns .clear
    xorpd xmm2, xmm2
    xor r10d, r10d
.next:
    cvtps2pd xmm0, [r12+r10*8]      ; (x, y) as two float64
    mulpd xmm0, xmm0
    movapd xmm1, xmm0
    unpckhpd xmm1, xmm1
    addsd xmm0, xmm1                ; x^2 + y^2
    addsd xmm2, xmm0
    mov r11, r10
    and r11, r8
    addsd xmm0, [r9+r11*8]
    movsd [r9+r11*8], xmm0
    inc r10
    cmp r10, r13
    jb .next
    movsd [total], xmm2
    ret

; put_bar: finish a row: " |#####     |  60.2%". The chance is in xmm0.
;   rbx = characters left in the bar,  rbp = how many of them are still #
put_bar:
    push rbx
    push rbp
    movsd xmm1, xmm0
    mulsd xmm1, [bar_scale]
    cvtsd2si rbp, xmm1              ; rounds to the nearest whole number
    mulsd xmm0, [per_mille]
    cvtsd2si rax, xmm0
    push rax
    SAY " |"
    mov ebx, BAR_WIDTH
.next:
    mov eax, ' '
    mov ecx, '#'
    dec rbp
    cmovns eax, ecx                 ; # while the count is not used up
    call put_char
    dec ebx
    jnz .next
    mov al, '|'
    call put_char
    pop rax
    mov r9d, 1                      ; one decimal
    mov r10d, 6
    call put_number
    SAY "%", NEWLINE
    pop rbp
    pop rbx
    ret

; measure: draw one number at random, each with its own chance.
; Pick a random point on a line as long as all the chances laid end to end,
; then walk along them until the point is passed.
;   xmm0 = distance still to walk,  xmm1 = this chance,  xmm2 = 0
;   rcx = number,  rdx = the last number with a chance above 0,  r8 = 2^n
measure:
    mov eax, SYS_RANDOM
    lea rdi, [random]
    mov esi, 8
    xor edx, edx
    syscall
    cmp rax, -EINTR
    je measure
    cmp rax, 8
    jne err_random
    mov rax, [random]
    shr rax, 11                     ; 53 random bits, all a float64 can hold
    cvtsi2sd xmm0, rax
    mulsd xmm0, [two_to_m53]        ; now evenly spread from 0 up to 1
    mulsd xmm0, [total]             ; the total is 1 but for rounding errors
    mov ecx, [search_n]
    mov r8d, 1
    shl r8, cl
    lea r9, [chance]
    xorpd xmm2, xmm2
    xor ecx, ecx
    xor edx, edx
.next:
    movsd xmm1, [r9+rcx*8]
    comisd xmm1, xmm2
    jbe .skip                       ; a chance of 0 can never be drawn
    mov rdx, rcx
    subsd xmm0, xmm1
    comisd xmm0, xmm2
    jb .found
.skip:
    inc rcx
    cmp rcx, r8
    jb .next
.found:
    mov [measured], rdx
    ret

; put_summary: what came out, and what it took.
put_summary:
    SAY NEWLINE, "Measured: "
    SAY_NUMBER [measured]
    mov rax, [measured]
    cmp rax, [target]
    jne .missed
    SAY " (the number we were looking for)"
    jmp .numbers
.missed:
    SAY " (not the number we were looking for: bad luck, so run it again)"
.numbers:
    SAY NEWLINE, "Final chance of "
    SAY_NUMBER [target]
    SAY ": "
    mov rcx, [target]
    lea rdx, [chance]
    movsd xmm0, [rdx+rcx*8]
    mulsd xmm0, [millionth]
    cvtsd2si rax, xmm0
    mov r9d, 4                      ; millionths with four decimals: percent
    xor r10d, r10d
    call put_number
    SAY "%", NEWLINE, "Rounds: "
    SAY_NUMBER [rounds]
    SAY NEWLINE, "Tries an ordinary search needs on average: "
    mov ecx, [search_n]
    dec ecx
    mov eax, 1
    shl eax, cl                     ; (2^n + 1) / 2 is 2^(n-1) and a half
    call put_uint
    SAY ".5", NEWLINE, "Gates: "
    SAY_NUMBER r15
    SAY " (only H, T and CNOT)", NEWLINE, "Qubits: "
    SAY_NUMBER [num_qubits]
    SAY " (search: "
    SAY_NUMBER [search_n]
    SAY ", helpers: "
    mov rax, [num_qubits]
    sub rax, [search_n]
    call put_uint
    SAY ")", NEWLINE, "Rounds are not time: simulating them takes more work than an ordinary search.", NEWLINE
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

; put_uint:   add the whole number in rax.
; put_number: the same, with the last r9 digits after a decimal point, and
;             spaces in front until it is at least r10 characters wide.
;   rsi = position in the text, moving left; r8 = 10
put_uint:
    xor r9d, r9d
    xor r10d, r10d
put_number:
    lea rsi, [numbuf+31]
    mov byte [rsi], 0
    mov r8d, 10
.digit:
    xor edx, edx
    div r8
    add dl, '0'
    dec rsi
    mov [rsi], dl
    dec r10
    dec r9
    jg .digit                       ; decimals are written even when 0
    jl .whole
    dec rsi                         ; that was the last decimal
    mov byte [rsi], '.'
    dec r10
    jmp .digit                      ; at least one digit before the point
.whole:
    test rax, rax
    jnz .digit
.pad:
    test r10, r10
    jle put_str
    dec rsi
    mov byte [rsi], ' '
    dec r10
    jmp .pad

; ============================================================================
; ERRORS
; ============================================================================

; die:      print "threegate: <message>" to stderr and exit with code 1.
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
    mov eax, SYS_EXIT_GROUP
    mov edi, 1
    syscall

FILE_ERROR err_usage,     "usage: threegate circuit.txt [out.bin]"
FILE_ERROR err_open,      "cannot open the circuit file"
FILE_ERROR err_read,      "cannot read the circuit file"
FILE_ERROR err_too_large, "the circuit file is larger than 16 MiB"
FILE_ERROR err_no_qubits, "the circuit file has no 'qubits' line"
FILE_ERROR err_memory,    "not enough memory for the state"
FILE_ERROR err_create,    "cannot create the output file"
FILE_ERROR err_write,     "cannot write the output"
FILE_ERROR err_grover,    "usage: threegate --grover n target [--save file]"
FILE_ERROR err_search,    "the number of search qubits must be a whole number from 2 to 10"
FILE_ERROR err_target,    "the target must be a whole number from 0 to 2^n - 1"
FILE_ERROR err_random,    "cannot get random bytes from the kernel"
FILE_ERROR err_threads,   "--threads needs a whole number from 1 to 64"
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
