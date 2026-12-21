// Standalone x86_64 test of the Page 2 decision. No daemon code is executed.
// The linked guard must equal the 25-byte kext edit except for the bitmap
// relocation. Preserve both short branch distances from the original image.
// Arguments are a support word in DI and a test bitmap in _page2Bitmap.
// Return 0 for advance, 1 for ordinary send, 2 for setup and send.
.text
.globl _page2Fixture
_page2Fixture:
    pushq %rbp
    movq %rsp, %rbp
    pushq %r14
    pushq %rbx
    movzwl %di, %eax
    jmp Lguard
Ladvance:                       // 0x100144b77
    xorl %eax, %eax
    popq %rbx
    popq %r14
    popq %rbp
    retq
    .space 59, 0x90
Lguard:                         // 0x100144bb9
    leaq _page2Bitmap(%rip), %rdx
    testb $4, 22(%rdx)
    jz Ladvance
    cmpw $0x4000, %ax
    jae Lsend
    movzbl %ah, %ecx
    testb %al, (%rdx,%rcx)
    jz Lsend                    // existing 0x100144bd2
    movl $2, %eax
    popq %rbx
    popq %r14
    popq %rbp
    retq
    .space 18, 0x90
Lsend:                          // 0x100144bf0
    movl $1, %eax
    popq %rbx
    popq %r14
    popq %rbp
    retq

// Keep the test branch local to this assembler atom. A public label at
// Lguard would make clang emit a near branch instead of the short form.
.globl _page2GuardStart
_page2GuardStart:
    leaq Lguard(%rip), %rax
    retq
