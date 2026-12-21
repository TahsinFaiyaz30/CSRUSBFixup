// User-space fixture only. The C++ harness checks the emitted bytes,
// relocated targets and every transition. No live daemon code runs here.
.text
.globl _scanIdleFixture
_scanIdleFixture:
    pushq %rbp
    movq %rsp, %rbp
    pushq %r12
    pushq %rbx
    movq %rdi, %r12
Lscan:
    movl 0x7b0(%r12), %ebx
    leal -2(%rbx), %eax
    andl $-3, %eax
    jne Lreturn
    movq %r12, %rdi
    leal 1(%rax), %esi
    callq LsetIdle
    cmpl $2, %ebx
    je Lreturn
    movq %r12, %rdi
    cmpl $1, 0x7b4(%rdi)
    jne Lactive
    leal -2(%rbx), %esi
    callq LsetObserver
Lreturn:
    popq %rbx
    popq %r12
    popq %rbp
    retq

LsetIdle:
    movl %esi, 0x7b0(%rdi)
    incl 0x7b8(%rdi)
    // Model caller-saved register clobbering.
    xorl %esi, %esi
    xorl %edi, %edi
    movl $-1, %eax
    retq
    .space 128, 0x90  // match the original near branch encoding
Lactive:
    movq %r12, %rdi
    xorl %esi, %esi
    callq LsetObserver
    jmp Lreturn
LsetObserver:
    movl %esi, 0x7b4(%rdi)
    incl 0x7bc(%rdi)
    retq

.globl _scanIdleGuardStart
_scanIdleGuardStart:
    leaq Lscan(%rip), %rax
    retq
