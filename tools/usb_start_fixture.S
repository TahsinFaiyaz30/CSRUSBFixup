// Offline x86_64 fixture. No USB access. Keep the two blocks at Apple's
// relative positions. The two external branches are rebound only in the
// fixture. test_usb_start.cpp checks every byte and both real destinations.
.text
.globl _openStart
// BTDeviceOpen. Both real callers log nonzero status and skip configure.
// Keep the original rbp, r14, rbx unwind layout and exact open/flag semantics.
_openStart:
 pushq %rbp
 movq %rsp,%rbp
 pushq %r14
 pushq %rbx
 movq %rdi,%rbx
 movq 32(%rdi),%rdi
 movq (%rdi),%rax
 call *0xe8(%rax)
 test %eax,%eax
 jne Lret
 movl $1,(%rbx)
Lret:
 popq %rbx
 popq %r14
 popq %rbp
 ret
// Invoked only after SetConfiguration and both descriptor reads. The
// caller holds the device in r15. No interface iterator or pipe exists yet.
// Use the same unwind frame as BTDeviceOpen. Preserve call alignment.
Lhelper:
 pushq %rbp
 movq %rsp,%rbp
 pushq %r14
 pushq %rbx
 movq 32(%r15),%rbx
 pushq %rax
 pushq %rax  // 16-byte aligned scratch, initialized from successful getter
 movq %rbx,%rdi
 movq (%rbx),%rax
 movq %rsp,%rsi
 call *0x78(%rax)
 popq %rcx
 popq %rdx
 test %eax,%eax
 jne Lend
 cmpw $0x8891,%cx
 jne Lend
 movq %rbx,%rdi
 movq (%rbx),%rax
 pushq $1
 popq %rsi
 call *0x100(%rax)
 test %eax,%eax
 jne Lend
 movl $200000,%edi  // 200 ms requested, matching btusb_setup_csr
 call _testWait   // production targets the 24H326 usleep stub
 movq %rbx,%rdi
 movq (%rbx),%rax
 xorl %esi,%esi
 call *0x100(%rax)
Lend:
 jmp Lret
LopenEnd:
 .space 0xcfaf8-0xcf936,0x90
// Preserve Apple's GetDeviceVendor/Product errors, interface iterator,
// Apple product mask, saved locals and continuation to IOIteratorNext.
LcheckStart:
 movq 32(%r15),%rdi
 movq (%rdi),%rax
 movq %rbx,%rsi
 call *0x68(%rax)
 movl $0xe00002bc,%r13d
 test %eax,%eax
 jne Lfail
 movq 32(%r15),%rdi
 movq (%rdi),%rax
 movq -0x78(%rbp),%rsi
 call *0x70(%rax)
 test %eax,%eax
 jne Lfail
 cmpl $0x00010a12,(%rbx)
 jne Literator
 call Lhelper
 test %eax,%eax
 jne Lerror
Literator:
 movl %eax,-0x34(%rbp)
 xorps %xmm0,%xmm0
 movups %xmm0,(%r12)
 movq 32(%r15),%rdi
 movq (%rdi),%rax
 leaq -0xb8(%rbp),%rsi
 leaq -0x34(%rbp),%rdx
 call *0xe0(%rax)
Lerror:
 movl %eax,%r13d
 test %eax,%eax
 je Lclass
Lfail:
 jmp Lfailed
Lclass:
 movq %rbx,-0x68(%rbp)
 movq %r12,-0x40(%rbp)
 movw $0x100,0x18(%r15)
 cmpw $0x5ac,(%rbx)
 jne Ldone
 movzwl 2(%rbx),%eax
 subl $0x8290,%eax
 cmpl $6,%eax
 ja Ldone
 pushq $0x53
 popq %rcx
 btl %eax,%ecx
 jnc Ldone
 movw $0x302,0x18(%r15)
Ldone:
 nop
LcheckEnd:
// Test-only continuation and prologue for the two snippets above.
 movzwl 0x18(%r15),%eax
 jmp Lexit
 .space 0xcfef0-0xcfb95-10,0x90
Lfailed:
 movl %r13d,%eax
Lexit:
 addq $0x98,%rsp
 popq %rbx
 popq %r12
 popq %r13
 popq %r14
 popq %r15
 popq %rbp
 ret
.globl _testConfigure
_testConfigure:
 pushq %rbp
 movq %rsp,%rbp
 pushq %r15
 pushq %r14
 pushq %r13
 pushq %r12
 pushq %rbx
 subq $0x98,%rsp
 movq %rdi,%r15
 leaq 0x14(%r15),%rbx
 leaq 0x16(%r15),%rax
 movq %rax,-0x78(%rbp)
 leaq 0x28(%r15),%r12
 movabsq $0xffff00010001ffff,%rax
 movq %rax,-0xb8(%rbp)
 jmp LcheckStart
