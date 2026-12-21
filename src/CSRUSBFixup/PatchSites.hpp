//
//  PatchSites.hpp
//  CSRUSBFixup
//
//  Verified patch sites and the page-matching decision logic. Free of kernel
//  dependencies so that the exact same code is compiled into the kext and into
//  the user-space test harness (tools/test_patch_sites.cpp), which runs it over
//  every page of the real /usr/sbin/bluetoothd.
//
//  All sites verified on /usr/sbin/bluetoothd from macOS 15.8.4 (24H326),
//  x86_64 code directory hash (CDHash) 73fd548983cae80c90d23d27c632b03d342a0d53.
//  x86_64 slice at fat offset 0x4000, so in-page offsets equal slice offsets.
//  The nine pages holding the sites (file pages 0xd1000, 0xd3000, 0xd4000, 0x13f000,
//  0x148000, 0x149000, 0x162000, 0x65e000, 0x6b9000) match Apple's signed
//  page hashes in that code directory.
//  Note: a plain read() of bluetoothd can return bytes BlueToolFixup patched in
//  the page cache (board-id, vendor/chipset checks), so a whole-file SHA-256 is
//  not a stable identity; the CDHash and the signed page hashes are.
//  See docs/bluetoothd-analysis.md for the disassembly of each site.
//

#ifndef CSRUSBFIXUP_PATCHSITES_HPP
#define CSRUSBFIXUP_PATCHSITES_HPP

#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace csrusb {

// cs_validate_page always works on 4 KiB pages on x86_64.
static constexpr size_t kCsPageSize = 4096;

// Site 1: bm3_usb send-packet routine (function 0x1000cd90d), HCI command path.
// Context VM 0x1000cda44 .. 0x1000cda8d, fat file offset 0xd1a44.
static const uint8_t kCtxBmRequestType[] = {
	0x48, 0x8D, 0x75, 0xB8,                         // lea   rsi, [rbp-0x48]      ; IOUSBDevRequest on stack
	0x48, 0xC7, 0x46, 0x10, 0x00, 0x00, 0x00, 0x00, // mov   qword [rsi+0x10], 0  ; wLenDone
	0xC6, 0x06, 0x21,                               // mov   byte [rsi], 0x21     ; bmRequestType  <-- edit (+14)
	0x41, 0x0F, 0xB7, 0x46, 0x18,                   // movzx eax, word [r14+0x18]
	0x66, 0x89, 0x46, 0x06,                         // mov   [rsi+6], ax          ; wLength
	0x49, 0x8B, 0x46, 0x10,                         // mov   rax, [r14+0x10]
	0x48, 0x89, 0x46, 0x08,                         // mov   [rsi+8], rax         ; pData
	0x41, 0x0F, 0xB6, 0x47, 0x18,                   // movzx eax, byte [r15+0x18]
	0x66, 0x89, 0x46, 0x04,                         // mov   [rsi+4], ax          ; wIndex (HCI interface)
	0x66, 0xC7, 0x46, 0x02, 0x00, 0x00,             // mov   word [rsi+2], 0      ; wValue
	0xC6, 0x46, 0x01, 0x00,                         // mov   byte [rsi+1], 0      ; bRequest
	0x49, 0x8B, 0x7F, 0x20,                         // mov   rdi, [r15+0x20]      ; IOUSBDeviceInterface**
	0x48, 0x8B, 0x07,                               // mov   rax, [rdi]
	0x48, 0x8D, 0x15, 0x0A, 0x3E, 0x00, 0x00,       // lea   rdx, [rip+0x3e0a]    ; completion 0x1000d188f
	0x4C, 0x89, 0xF1,                               // mov   rcx, r14             ; refCon
	0xFF, 0x90, 0xD8, 0x00, 0x00, 0x00,             // call  [rax+0xD8]           ; DeviceRequestAsync
};
static const uint8_t kEditBmRequestType[] = {0x20}; // host-to-device | class | device (Bluetooth spec)

// Site 2: configuration chain step "WriteSCOFlowControlEnable" (sends command
// table index 0x5C = opcode 0x0C2F; callback 0x10013b60a).
// Context VM 0x10013b547 .. 0x10013b56f, fat file offset 0x13f547.
static const uint8_t kCtxGate0C2FChain[] = {
	0x48, 0x8B, 0x05, 0x62, 0x43, 0x91, 0x00,       // mov   rax, [rip+0x914362]  ; HCI config
	0x0F, 0xB6, 0x50, 0x10,                         // movzx edx, byte [rax+0x10] ; enable flag
	0x48, 0x8D, 0x35, 0xB1, 0x00, 0x00, 0x00,       // lea   rsi, [rip+0xb1]      ; callback 0x10013b60a
	0xBF, 0x5C, 0x00, 0x00, 0x00,                   // mov   edi, 0x5c            ; OI_HCICMD_WriteSCOFlowControlEnable
	0x31, 0xC0,                                     // xor   eax, eax
	0xE8, 0x0F, 0xB5, 0x00, 0x00,                   // call  0x100146a74          ; send HCI command <-- edit (+25)
	0x85, 0xC0,                                     // test  eax, eax
	0x74, 0x72,                                     // je    done
	0x89, 0xC3,                                     // mov   ebx, eax
	0x3D, 0x74, 0x02, 0x00, 0x00,                   // cmp   eax, 0x274           ; "not supported" -> callback(0x274), continue
};

// Site 3: stand-alone setter for the same command (logs
// "OI_HCICMD_WriteSCOFlowControlEnable failed %!" on real errors only).
// Context VM 0x10015ed6b .. 0x10015ed9e, fat file offset 0x162d6b.
static const uint8_t kCtxGate0C2FSetter[] = {
	0x4C, 0x8D, 0x35, 0xFA, 0xB4, 0x90, 0x00,       // lea   r14, [rip+0x90b4fa]
	0x41, 0xC6, 0x06, 0x01,                         // mov   byte [r14], 1
	0x0F, 0xB6, 0x15, 0x40, 0x10, 0x8F, 0x00,       // movzx edx, byte [rip+0x8f1040]
	0x48, 0x8D, 0x35, 0x7F, 0x07, 0x00, 0x00,       // lea   rsi, [rip+0x77f]
	0xBF, 0x5C, 0x00, 0x00, 0x00,                   // mov   edi, 0x5c            ; OI_HCICMD_WriteSCOFlowControlEnable
	0x31, 0xC0,                                     // xor   eax, eax
	0xE8, 0xE4, 0x7C, 0xFE, 0xFF,                   // call  0x100146a74          ; send HCI command <-- edit (+32)
	0x41, 0xC6, 0x06, 0x00,                         // mov   byte [r14], 0
	0x85, 0xC0,                                     // test  eax, eax
	0x74, 0x51,                                     // je    done
	0x89, 0xC3,                                     // mov   ebx, eax
	0x3D, 0x74, 0x02, 0x00, 0x00,                   // cmp   eax, 0x274           ; "not supported" -> no error log
};

// "mov eax, 0x274" - same length as the 5-byte call it replaces. 0x274 is the
// status bluetoothd's sender (0x100146a74) itself returns when the controller's
// supported-commands bitmap does not list a command.
static const uint8_t kEditNotSupported[] = {0xB8, 0x74, 0x02, 0x00, 0x00};

// Site 4: bm3_usb "start reads" routine (function 0x1000d0218), size of the HCI
// event (interrupt-IN) read.  bluetoothd asks for the endpoint's max packet size
// rounded up past 256 bytes (272 for this dongle's 16).  Such a read completes
// only on a short packet, and this controller sends no zero-length packet after
// an event that exactly fills its packets (verified: the 16-byte Read Local
// Extended Features reply), so that event waits for the next one while
// bluetoothd times out.  With the 11 marked bytes turned into NOPs, ecx keeps
// the max packet size: one packet per read, as Linux btusb reads events.
// bluetoothd's reassembler (0x1000d0817, partial event kept at device+0x98)
// already joins events across reads and skips zero-length reads.
// Context VM 0x1000d0221 .. 0x1000d0261, fat file offset 0xd4221.
static const uint8_t kCtxEventReadSize[] = {
	0x31, 0xF6,                                     // xor   esi, esi
	0xE8, 0x3F, 0xC5, 0xFF, 0xFF,                   // call  0x1000cc767
	0x85, 0xC0,                                     // test  eax, eax
	0x0F, 0x85, 0x8B, 0x00, 0x00, 0x00,             // jne   0x1000d02bb
	0x0F, 0xB7, 0x4B, 0x66,                         // movzx ecx, word [rbx+0x66] ; interrupt-IN max packet size
	0x8D, 0x81, 0x00, 0x01, 0x00, 0x00,             // lea   eax, [rcx+0x100]
	0x31, 0xD2,                                     // xor   edx, edx
	0xF7, 0xF1,                                     // div   ecx
	0xF7, 0xDA,                                     // neg   edx
	0x8D, 0x04, 0x11,                               // lea   eax, [rcx+rdx]       <-- edit (+31), 11 bytes
	0x05, 0x00, 0x01, 0x00, 0x00,                   // add   eax, 0x100
	0x0F, 0xB7, 0xC8,                               // movzx ecx, ax              ; read size (272)
	0x48, 0x89, 0xDF,                               // mov   rdi, rbx
	0xBE, 0x04, 0x00, 0x00, 0x00,                   // mov   esi, 4               ; packet type: HCI event
	0x31, 0xD2,                                     // xor   edx, edx
	0xE8, 0x8B, 0xC6, 0xFF, 0xFF,                   // call  0x1000cc8e5          ; allocate the read (size ecx)
	0x48, 0x85, 0xC0,                               // test  rax, rax
	0x74, 0x49,                                     // je    fail
	0x48, 0x89, 0xC7,                               // mov   rdi, rax
};
// nopl 0x0(%rax,%rax,1); nopw 0x0(%rax,%rax,1) - ecx keeps the max packet size.
static const uint8_t kEditEventReadSize[] = {0x0F, 0x1F, 0x44, 0x00, 0x00, 0x66, 0x0F, 0x1F, 0x44, 0x00, 0x00};

// Site 5: init step "SetHostControllerToHostFlowControl" (function 0x100145511),
// the only sender of table index 0x5D = opcode 0x0C31.  The clone advertises
// 0x0C31 but never answers it and is wedged afterwards (test-results section 6).
// A 0x274 gate is NOT safe here: this step reports any sender error to the
// command chain (0x10021bcbc), which aborts the whole chain.  Instead the edit
// skips the send and calls the step's own completion callback 0x10014677f
// ("initCmdHostFlowControlCB") with status 0x2CD, the status that callback
// already logs as "HCI HostFlowControl unsupported (ignoring)" and turns into
// success; it then advances the chain (0x100142f0d -> 0x10021bc6c), exactly as
// for a controller that rejects the command.  Flow control stays at its reset
// default (off).  The init-command flag (0x100a6a26c), read only by the sender,
// is no longer set, as in bluetoothd's own steps that complete synchronously.
// Context VM 0x10014554f .. 0x100145590, fat file offset 0x14954f.
static const uint8_t kCtxGate0C31Init[] = {
	0x48, 0x8B, 0x05, 0x0A, 0x4D, 0x92, 0x00,       // mov   rax, [rip+0x924d0a]  ; HCI config
	0x0F, 0xB6, 0x48, 0x07,                         // movzx ecx, byte [rax+7]    ; Flow_Control_Enable
	0x8D, 0x51, 0x02,                               // lea   edx, [rcx+2]
	0x0F, 0xB6, 0xD2,                               // movzx edx, dl
	0x80, 0x78, 0x08, 0x00,                         // cmp   byte [rax+8], 0
	0x0F, 0x44, 0xD1,                               // cmove edx, ecx
	0xC6, 0x05, 0xFE, 0x4C, 0x92, 0x00, 0x01,       // mov   byte [rip+0x924cfe], 1 ; init-command flag <-- edit (+24), 12 bytes
	0x0F, 0xB6, 0xD2,                               // movzx edx, dl
	0x48, 0x8D, 0x35, 0x07, 0x12, 0x00, 0x00,       // lea   rsi, [rip+0x1207]    ; callback 0x10014677f
	0xBF, 0x5D, 0x00, 0x00, 0x00,                   // mov   edi, 0x5d            ; OI_HCICMD_SetHostControllerToHostFlowControl
	0x31, 0xC0,                                     // xor   eax, eax
	0xE8, 0xF0, 0x14, 0x00, 0x00,                   // call  0x100146a74          ; send HCI command
	0xC6, 0x05, 0xE1, 0x4C, 0x92, 0x00, 0x00,       // mov   byte [rip+0x924ce1], 0
	0x85, 0xC0,                                     // test  eax, eax
	0x74, 0x51,                                     // je    0x1001455e0          ; return
	0x89, 0xC3,                                     // mov   ebx, eax             ; error -> abort the chain
};
static const uint8_t kEditGate0C31Init[] = {
	0xBF, 0xCD, 0x02, 0x00, 0x00,                   // mov   edi, 0x2cd           ; "unsupported" status
	0xE8, 0x0E, 0x12, 0x00, 0x00,                   // call  0x10014677f          ; initCmdHostFlowControlCB
	0xEB, 0x6D,                                     // jmp   0x1001455e0          ; return
};

// Site 6: Write Num Broadcast Retransmissions (0x0C2A), chain. See docs/bluetoothd-analysis.md.
// A sender result of 0x274 takes the existing unsupported-command continuation.
// Context VM 0x10013b140 .. 0x10013b181, fat file offset 0x13f140.
static const uint8_t kCtxGate0C2AChain[] = {
	0x48, 0x8B, 0x05, 0x69, 0x47, 0x91, 0x00, 0x0F, 0xB7, 0x48,
	0x0C, 0x66, 0x89, 0x0D, 0xD6, 0x47, 0x91, 0x00, 0x0F, 0xB6,
	0x50, 0x0E, 0x48, 0x8D, 0x35, 0xB1, 0x00, 0x00, 0x00, 0xBF,
	0x57, 0x00, 0x00, 0x00, 0x31, 0xC0,
	0xE8, 0x0B, 0xB9, 0x00, 0x00,  // call 0x100146a74 <-- edit (+36)
	0x85, 0xC0, 0x74, 0x72, 0x89, 0xC3, 0x3D, 0x74, 0x02, 0x00,
	0x00, 0x75, 0x0C, 0xBF, 0x74, 0x02, 0x00, 0x00, 0xE8, 0x8E,
	0x00, 0x00, 0x00, 0xEB, 0x5D,
};

// Site 7: Write Num Broadcast Retransmissions (0x0C2A), restore. See docs/bluetoothd-analysis.md.
// A sender result of 0x274 takes the existing unsupported-command continuation.
// Context VM 0x10015ec43 .. 0x10015ec78, fat file offset 0x162c43.
static const uint8_t kCtxGate0C2ARestore[] = {
	0x4C, 0x8D, 0x35, 0x22, 0xB6, 0x90, 0x00, 0x41, 0xC6, 0x06,
	0x01, 0x0F, 0xB6, 0x15, 0x66, 0x11, 0x8F, 0x00, 0x48, 0x8D,
	0x35, 0xA7, 0x08, 0x00, 0x00, 0xBF, 0x57, 0x00, 0x00, 0x00,
	0x31, 0xC0,
	0xE8, 0x0C, 0x7E, 0xFE, 0xFF,  // call 0x100146a74 <-- edit (+32)
	0x41, 0xC6, 0x06, 0x00, 0x85, 0xC0, 0x74, 0x51, 0x89, 0xC3,
	0x3D, 0x74, 0x02, 0x00, 0x00, 0x74, 0x41,
};

// Site 8: HCI Set Event Mask Page 2, descriptor 0x7E, opcode 0x0C63.
// Native boot 1 stopped on the local sender refusal (0x274). Keep the
// version check and the real sender, completion and error paths intact.
// At 0x100144bb9 EAX is zero-extended from descriptor 0x85's support
// word. That command controls optional Page 2 setup, not support for
// Page 2 itself. Check byte 22 bit 2 first. With this stack frame the
// adjacent advance tail at 0x100144b77 restores RBX/R14/RBP and jumps
// to 0x10021bc6c with the same chain. The earlier-version bypass at
// 0x100144c62 has no pops and cannot be entered from here.
// Context VM 0x100144b93..0x100144be1, fat file offset 0x148b93.
static const uint8_t kCtxEventMaskPage2[] = {
	0x48, 0x8D, 0x05, 0x3E, 0x56, 0x92, 0x00, 0x80, 0x78, 0x08, 0x0C, 0x0F,
	0x82, 0xBE, 0x00, 0x00, 0x00, 0x55, 0x48, 0x89, 0xE5, 0x41, 0x56, 0x53,
	0xBF, 0x85, 0x00, 0x00, 0x00, 0xE8, 0x58, 0x09, 0x05, 0x00, 0x0F, 0xB7,
	0x40, 0x04,
	// 25-byte capability check at +38
	0x3D, 0xFF, 0x3F, 0x00, 0x00, 0x77, 0x30, 0x89, 0xC1, 0xC1, 0xE9, 0x08,
	0x48, 0x8D, 0x15, 0xC4, 0x56, 0x92, 0x00, 0x0F, 0xB6, 0x0C, 0x11, 0x85,
	0xC1,
	0x74, 0x1C, 0x80, 0x0D, 0xF6, 0xAD, 0x90, 0x00, 0x02, 0x48, 0x8D, 0x05,
	0x7E, 0xE7, 0x8F, 0x00,
};
static const uint8_t kEditEventMaskPage2[] = {
	0x48, 0x8D, 0x15, 0xD0, 0x56, 0x92, 0x00, // lea  0x100a6a290(%rip-relative), rdx
	0xF6, 0x42, 0x16, 0x04,                   // test byte [rdx+22], 4
	0x74, 0xB1,                               // jz   0x100144b77 (advance)
	0x66, 0x3D, 0x00, 0x40,                   // cmp  ax, 0x4000 (EAX is zero-extended)
	0x73, 0x24,                               // jae  0x100144bf0 (original >0x3fff)
	0x0F, 0xB6, 0xCC,                         // movzx ecx, ah (octet)
	0x84, 0x04, 0x0A,                         // test byte [rdx+rcx], al (original mask)
}; // Existing jz at 0x100144bd2 selects the unmodified send path.
static_assert(sizeof(kEditEventMaskPage2) == 25, "Page 2 guard length");

// Sites 9 and 10: keep a pending LE auto-connection when the connection scan
// timing changes. Function 0x10065991a ("checkIfFastConnectionScanIsRequired",
// run by the six-second fast connection scan timer and by state changes)
// calls the cancel routine 0x10063d02c(manager, 0) in two places: when the
// new scan window/interval differ from the running ones, and when the fast
// timer is stopped with the timing unchanged. bluetoothd then expects to
// reissue LE Create Connection after the cancel completes. This clone
// refuses LE Create Connection and LE Set Scan Enable after any successful
// LE Create Connection Cancel until HCI Reset (test-results sections 38-40,
// docs/bluetoothd-analysis.md section 23), so the reissue fails 11 times and
// bluetoothd restarts with reason 654, which also drops Classic links. In the
// system log these two calls issued 131 of the 133 cancels.
// The edit replaces each call with a 5-byte NOP. Neither path uses the
// call's result. The connection state stays Connecting and the controller
// keeps initiating with the running parameters until the device connects.
// Nothing is sent and no event is fabricated. Every other cancel caller
// (device list changes, address changes, stack stop) is unchanged.
// Context VM 0x10065a3bc .. 0x10065a3ea, fat file offset 0x65e3bc.
static const uint8_t kCtxLeKeepReduce[] = {
	0x48, 0x8D, 0x0D, 0x8D, 0xF0, 0x32, 0x00,       // lea   rcx, [rip+0x32f08d]  ; "Reducing connection timing for current connections"
	0x4C, 0x89, 0xF6,                               // mov   rsi, r14
	0x31, 0xD2,                                     // xor   edx, edx
	0x41, 0xB9, 0x02, 0x00, 0x00, 0x00,             // mov   r9d, 2
	0xE8, 0x93, 0xAB, 0x18, 0x00,                   // call  __os_log_impl
	0x48, 0x8B, 0xBD, 0x60, 0xFE, 0xFF, 0xFF,       // mov   rdi, [rbp-0x1a0]     ; connection manager
	0x31, 0xF6,                                     // xor   esi, esi
	0xE8, 0x4B, 0x2C, 0xFE, 0xFF,                   // call  0x10063d02c          ; cancel pending connections <-- edit (+32)
	0xEB, 0x6A,                                     // jmp   0x10065a44d          ; function tail
	0x48, 0x8D, 0x05, 0x26, 0x07, 0x41, 0x00,       // lea   rax, [rip+0x410726]
};
// Context VM 0x10065a41c .. 0x10065a44d, fat file offset 0x65e41c.
static const uint8_t kCtxLeKeepScanParams[] = {
	0x48, 0x8D, 0x0D, 0x8D, 0xEF, 0x32, 0x00,       // lea   rcx, [rip+0x32ef8d]  ; "Cancelling connections due to connection scan params: ..."
	0x4C, 0x89, 0xE6,                               // mov   rsi, r12
	0x31, 0xD2,                                     // xor   edx, edx
	0x41, 0xB9, 0x0E, 0x00, 0x00, 0x00,             // mov   r9d, 0xe
	0xE8, 0x33, 0xAB, 0x18, 0x00,                   // call  __os_log_impl
	0x48, 0x8B, 0xBD, 0x60, 0xFE, 0xFF, 0xFF,       // mov   rdi, [rbp-0x1a0]     ; connection manager
	0x31, 0xF6,                                     // xor   esi, esi
	0xE8, 0xEB, 0x2B, 0xFE, 0xFF,                   // call  0x10063d02c          ; cancel pending connections <-- edit (+32)
	0x48, 0x8D, 0xBD, 0x6F, 0xFE, 0xFF, 0xFF,       // lea   rdi, [rbp-0x191]
	0xE8, 0xAD, 0x50, 0xC2, 0xFF,                   // call  0x10027f4fa          ; same as the unchanged path
};
// nopl 0x0(%rax,%rax,1)
static const uint8_t kEditSkipCall[] = {0x0F, 0x1F, 0x44, 0x00, 0x00};

// Site 11, 24H326 LeObserver::handleScanStoppedEvent. On a refused
// scan start, the second stopped event (712) leaves Starting latched.
// The existing status test and both log calls precede this window. For
// Starting only, use the real Idle setter then the existing return.
// Re-entering observer dispatch here can immediately reissue the scan.
// Preserve the Stopping path and all other states. See analysis §27.
// Context VM 0x1006b526b..0x1006b52b8. Edit 0x1006b527c..0x1006b52ae.
static const uint8_t kCtxScanIdle[] = {
	0xe8,0xfe,0x03,0x13,0x00,0x84,0xc0,0x74,0x08,
	0x4c,0x89,0xf7,0xe8,0xd6,0x9a,0x12,0x00,
	0x41,0x83,0xbc,0x24,0xb0,0x07,0x00,0x00,0x04,
	0x0f,0x85,0x1d,0x04,0x00,0x00,
	0x4c,0x89,0xe7,0xbe,0x01,0x00,0x00,0x00,0xe8,0x98,0x7c,0xfe,0xff,
	0x41,0x83,0xbc,0x24,0xb4,0x07,0x00,0x00,0x01,
	0x0f,0x85,0xc1,0x03,0x00,0x00,
	0x4c,0x89,0xe7,0xbe,0x02,0x00,0x00,0x00,
	0xe8,0x56,0x07,0x00,0x00,0xe9,0xef,0x03,0x00,0x00,
};
static const uint8_t kEditScanIdle[] = {
	0x41,0x8b,0x9c,0x24,0xb0,0x07,0x00,0x00, // ebx = scan state, callee saved
	0x8d,0x43,0xfe,0x83,0xe0,0xfd,           // eax = (state - 2) & ~2
	0x75,0x28,                               // others -> 0x1006b52b4, return
	0x4c,0x89,0xe7,0x8d,0x70,0x01,           // rdi = self, esi = 1 (Idle)
	0xe8,0x99,0x7c,0xfe,0xff,                // set scan state, 0x10069cf30
	0x83,0xfb,0x02,0x74,0x18,                // Starting -> 0x1006b52b4, return
	0x4c,0x89,0xe7,                          // Stopping only, rdi = self
	0x83,0xbf,0xb4,0x07,0x00,0x00,0x01,      // compare observer state with 1
	0x0f,0x85,0xbc,0x03,0x00,0x00,           // other -> 0x1006b5668, observer 0
	0x8d,0x73,0xfe,                          // esi = 4 - 2, observer 2 as before
}; // original observer call 0x1006b52af and exit 0x1006b52b4 remain intact

// Sites 12 and 13. See tools/usb_start_fixture.S for the exact instructions.
// Same validated page, helper first. The second edit requires the complete
// helper. Device setup still propagates real IOKit errors to Apple's caller.
static const uint8_t kCtxUsbOpen[] = {
	0x55, 0x48, 0x89, 0xE5, 0x41, 0x56, 0x53, 0x49, 0x89, 0xFE, 0x48, 0x8D, 0x3D, 0xD2, 0xFE, 0x79,
	0x00, 0x31, 0xC0, 0xE8, 0xAE, 0xC9, 0x14, 0x00, 0x49, 0x8B, 0x7E, 0x20, 0x48, 0x8B, 0x07, 0xFF,
	0x90, 0xE8, 0x00, 0x00, 0x00, 0x89, 0xC3, 0x85, 0xC0, 0x74, 0x20, 0x81, 0xFB, 0xC5, 0x02, 0x00,
	0xE0, 0x75, 0x21, 0x49, 0x8B, 0x76, 0x08, 0x41, 0x8B, 0x56, 0x10, 0x48, 0x8D, 0x3D, 0xC1, 0xFE,
	0x79, 0x00, 0x31, 0xC0, 0xE8, 0x7D, 0xC9, 0x14, 0x00, 0xEB, 0x27, 0x41, 0xC7, 0x06, 0x01, 0x00,
	0x00, 0x00, 0xEB, 0x10, 0x48, 0x8D, 0x3D, 0xE1, 0xFE, 0x79, 0x00, 0x89, 0xDE, 0x31, 0xC0, 0xE8,
	0x62, 0xC9, 0x14, 0x00, 0x48, 0x8D, 0x3D, 0xFE, 0xFE, 0x79, 0x00, 0x31, 0xC0, 0xE8, 0x54, 0xC9,
	0x14, 0x00, 0x89, 0xD8, 0x5B, 0x41, 0x5E, 0x5D, 0xC3, 0x55, 0x48, 0x89, 0xE5, 0x41, 0x57, 0x41,
	0x56, 0x41, 0x55, 0x41, 0x54, 0x53, 0x48, 0x81, 0xEC, 0x98, 0x00, 0x00, 0x00, 0x49, 0x89, 0xFF,
};
static const uint8_t kEditUsbOpen[] = {
	0x48, 0x89, 0xFB, 0x48, 0x8B, 0x7F, 0x20, 0x48, 0x8B, 0x07, 0xFF, 0x90, 0xE8, 0x00, 0x00, 0x00,
	0x85, 0xC0, 0x75, 0x06, 0xC7, 0x03, 0x01, 0x00, 0x00, 0x00, 0x5B, 0x41, 0x5E, 0x5D, 0xC3, 0x55,
	0x48, 0x89, 0xE5, 0x41, 0x56, 0x53, 0x49, 0x8B, 0x5F, 0x20, 0x50, 0x50, 0x48, 0x89, 0xDF, 0x48,
	0x8B, 0x03, 0x48, 0x89, 0xE6, 0xFF, 0x50, 0x78, 0x59, 0x5A, 0x85, 0xC0, 0x75, 0x32, 0x66, 0x81,
	0xF9, 0x91, 0x88, 0x75, 0x2B, 0x48, 0x89, 0xDF, 0x48, 0x8B, 0x03, 0x6A, 0x01, 0x5E, 0xFF, 0x90,
	0x00, 0x01, 0x00, 0x00, 0x85, 0xC0, 0x75, 0x18, 0xBF, 0x40, 0x0D, 0x03, 0x00, 0xE8, 0x60, 0x60,
	0x71, 0x00, 0x48, 0x89, 0xDF, 0x48, 0x8B, 0x03, 0x31, 0xF6, 0xFF, 0x90, 0x00, 0x01, 0x00, 0x00,
	0xEB, 0xA8,
};
static const uint8_t kCtxUsbStart[] = {
	0x48, 0xB8, 0xFF, 0xFF, 0x01, 0x00, 0x01, 0x00, 0xFF, 0xFF, 0x48, 0x89, 0x85, 0x48, 0xFF, 0xFF,
	0xFF, 0x49, 0x8B, 0x7F, 0x20, 0x48, 0x8B, 0x07, 0x48, 0x89, 0xDE, 0xFF, 0x50, 0x68, 0x41, 0xBD,
	0xBC, 0x02, 0x00, 0xE0, 0x85, 0xC0, 0x0F, 0x85, 0xDD, 0x03, 0x00, 0x00, 0x49, 0x8B, 0x7F, 0x20,
	0x48, 0x8B, 0x07, 0x48, 0x8B, 0x75, 0x88, 0xFF, 0x50, 0x70, 0x85, 0xC0, 0x0F, 0x85, 0xC7, 0x03,
	0x00, 0x00, 0xC7, 0x45, 0xCC, 0x00, 0x00, 0x00, 0x00, 0x0F, 0x57, 0xC0, 0x41, 0x0F, 0x11, 0x04,
	0x24, 0x49, 0x8B, 0x7F, 0x20, 0x48, 0x8B, 0x07, 0x48, 0x8D, 0xB5, 0x48, 0xFF, 0xFF, 0xFF, 0x48,
	0x8D, 0x55, 0xCC, 0xFF, 0x90, 0xE0, 0x00, 0x00, 0x00, 0x41, 0x89, 0xC5, 0x85, 0xC0, 0x0F, 0x85,
	0x95, 0x03, 0x00, 0x00, 0x48, 0x89, 0x5D, 0x98, 0x4C, 0x89, 0x65, 0xC0, 0x66, 0x41, 0xC7, 0x47,
	0x18, 0x00, 0x01, 0x66, 0x41, 0x81, 0x7F, 0x14, 0xAC, 0x05, 0x75, 0x22, 0x48, 0x8B, 0x45, 0x88,
	0x0F, 0xB7, 0x00, 0x05, 0x70, 0x7D, 0xFF, 0xFF, 0x83, 0xF8, 0x06, 0x77, 0x11, 0xB9, 0x53, 0x00,
	0x00, 0x00, 0x0F, 0xA3, 0xC1, 0x73, 0x07, 0x66, 0x41, 0xC7, 0x47, 0x18, 0x02, 0x03, 0x8B, 0x7D,
	0xCC, 0xE8, 0xE1, 0x4D, 0x71, 0x00,
};
static const uint8_t kEditUsbStart[] = {
	0x75, 0x4D, 0x49, 0x8B, 0x7F, 0x20, 0x48, 0x8B, 0x07, 0x48, 0x8B, 0x75, 0x88, 0xFF, 0x50, 0x70,
	0x85, 0xC0, 0x75, 0x3B, 0x81, 0x3B, 0x12, 0x0A, 0x01, 0x00, 0x75, 0x09, 0xE8, 0xB5, 0xFD, 0xFF,
	0xFF, 0x85, 0xC0, 0x75, 0x23, 0x89, 0x45, 0xCC, 0x0F, 0x57, 0xC0, 0x41, 0x0F, 0x11, 0x04, 0x24,
	0x49, 0x8B, 0x7F, 0x20, 0x48, 0x8B, 0x07, 0x48, 0x8D, 0xB5, 0x48, 0xFF, 0xFF, 0xFF, 0x48, 0x8D,
	0x55, 0xCC, 0xFF, 0x90, 0xE0, 0x00, 0x00, 0x00, 0x41, 0x89, 0xC5, 0x85, 0xC0, 0x74, 0x05, 0xE9,
	0x8F, 0x03, 0x00, 0x00, 0x48, 0x89, 0x5D, 0x98, 0x4C, 0x89, 0x65, 0xC0, 0x66, 0x41, 0xC7, 0x47,
	0x18, 0x00, 0x01, 0x66, 0x81, 0x3B, 0xAC, 0x05, 0x75, 0x1D, 0x0F, 0xB7, 0x43, 0x02, 0x2D, 0x90,
	0x82, 0x00, 0x00, 0x83, 0xF8, 0x06, 0x77, 0x0F, 0x6A, 0x53, 0x59, 0x0F, 0xA3, 0xC1, 0x73, 0x07,
	0x66, 0x41, 0xC7, 0x47, 0x18, 0x02, 0x03, 0x90,
};

// The scan recovery group also requires the LE pending-connection group.
enum class Group : uint8_t {
	UsbStart,   // configure the matched clone before any interface is claimed
	Transport,  // USB transport fixes
	Gate,       // initialization commands this clone advertises but does not answer
	LeKeep,     // keep a pending LE connection instead of cancelling it
	ScanIdle,   // unwind a refused scan start without synchronously retrying
};

struct PatchSite {
	const char *id;
	const char *what;
	uint64_t fileOffset;        // verified fat-file offset of the context start
	const uint8_t *context;     // verified original bytes, compared exactly
	size_t size;
	size_t editOffset;          // first byte written, relative to the context
	const uint8_t *edit;        // bytes written
	size_t editSize;
	Group group;
};

static constexpr PatchSite kSites[] = {
	{"hci-bmrequesttype", "bm3_usb HCI command bmRequestType 0x21 -> 0x20",
		0xd1a44, kCtxBmRequestType, sizeof(kCtxBmRequestType), 14, kEditBmRequestType, sizeof(kEditBmRequestType), Group::Transport},
	{"gate-0c2f-chain", "skip Write Synchronous Flow Control Enable (0x0C2F) in the configuration chain",
		0x13f547, kCtxGate0C2FChain, sizeof(kCtxGate0C2FChain), 25, kEditNotSupported, sizeof(kEditNotSupported), Group::Gate},
	{"gate-0c2f-setter", "skip Write Synchronous Flow Control Enable (0x0C2F) in its stand-alone setter",
		0x162d6b, kCtxGate0C2FSetter, sizeof(kCtxGate0C2FSetter), 32, kEditNotSupported, sizeof(kEditNotSupported), Group::Gate},
	{"event-read-size", "bm3_usb HCI event reads of one max-size packet (272 -> 16 bytes here)",
		0xd4221, kCtxEventReadSize, sizeof(kCtxEventReadSize), 31, kEditEventReadSize, sizeof(kEditEventReadSize), Group::Transport},
	{"gate-0c31-init", "skip Set Controller To Host Flow Control (0x0C31) at init via its own \"unsupported (ignoring)\" callback",
		0x14954f, kCtxGate0C31Init, sizeof(kCtxGate0C31Init), 24, kEditGate0C31Init, sizeof(kEditGate0C31Init), Group::Gate},
	{"gate-0c2a-chain", "skip Write Num Broadcast Retransmissions (0x0C2A) during chain",
		0x13f140, kCtxGate0C2AChain, sizeof(kCtxGate0C2AChain), 36, kEditNotSupported, sizeof(kEditNotSupported), Group::Gate},
	{"gate-0c2a-restore", "skip Write Num Broadcast Retransmissions (0x0C2A) during restore",
		0x162c43, kCtxGate0C2ARestore, sizeof(kCtxGate0C2ARestore), 32, kEditNotSupported, sizeof(kEditNotSupported), Group::Gate},
	{"gate-0c63-capability", "require advertised Set Event Mask Page 2 (0x0C63) before setup",
		0x148b93, kCtxEventMaskPage2, sizeof(kCtxEventMaskPage2), 38, kEditEventMaskPage2, sizeof(kEditEventMaskPage2), Group::Gate},
	{"le-keep-reduce", "keep the pending LE connection when the fast connection scan timer stops (no 0x200E)",
		0x65e3bc, kCtxLeKeepReduce, sizeof(kCtxLeKeepReduce), 32, kEditSkipCall, sizeof(kEditSkipCall), Group::LeKeep},
	{"le-keep-scan-params", "keep the pending LE connection when the connection scan timing changes (no 0x200E)",
		0x65e41c, kCtxLeKeepScanParams, sizeof(kCtxLeKeepScanParams), 32, kEditSkipCall, sizeof(kEditSkipCall), Group::LeKeep},
	{"scan-idle-712", "release Starting after a stopped callback with status 712",
		0x6b926b, kCtxScanIdle, sizeof(kCtxScanIdle), 17, kEditScanIdle, sizeof(kEditScanIdle), Group::ScanIdle},
	{"usb-start-helper", "USB open and matched port helper",
		0xd38bd, kCtxUsbOpen, sizeof(kCtxUsbOpen), 7, kEditUsbOpen, sizeof(kEditUsbOpen), Group::UsbStart},
	{"usb-start-cycle", "cycle 0A12:0001 rev 8891 before interface enumeration",
		0xd3ae7, kCtxUsbStart, sizeof(kCtxUsbStart), 38, kEditUsbStart, sizeof(kEditUsbStart), Group::UsbStart},
};

static constexpr size_t kSiteCount = sizeof(kSites) / sizeof(kSites[0]);
static constexpr size_t kMaxContext = sizeof(kCtxUsbStart);

static constexpr uint64_t pageBase(uint64_t off) { return off & ~static_cast<uint64_t>(kCsPageSize - 1); }
static constexpr size_t inPage(uint64_t off) { return static_cast<size_t>(off & (kCsPageSize - 1)); }

// Layout checks: every context fits the replace buffer, lies inside one page,
// and every edit lies inside its context.
static constexpr bool validLayout() {
	for (size_t i = 0; i < kSiteCount; ++i) {
		const auto &site = kSites[i];
		if ((site.group != Group::UsbStart && site.size > 80) || !site.size || site.size > kMaxContext || !site.editSize ||
			inPage(site.fileOffset) + site.size > kCsPageSize ||
			site.editOffset >= site.size || site.editSize > site.size - site.editOffset)
			return false;
		for (size_t j = 0; j < i; ++j) {
			const auto &other = kSites[j];
			if (site.fileOffset < other.fileOffset + other.size &&
				other.fileOffset < site.fileOffset + site.size)
				return false;
		}
	}
	return true;
}
static_assert(validLayout(), "invalid layout or overlapping patch contexts");

// Compares the verified context outside the edit window.
static inline bool contextMatches(const PatchSite &s, const uint8_t *p) {
	for (size_t i = 0; i < s.size; i++) {
		if (i >= s.editOffset && i < s.editOffset + s.editSize)
			continue;
		if (p[i] != s.context[i])
			return false;
	}
	return true;
}

// True if the context (outside the edit window) occurs anywhere else in the page.
static inline bool occursElsewhere(const PatchSite &s, const uint8_t *page, size_t where) {
	for (size_t off = 0; off + s.size <= kCsPageSize; off++) {
		if (off != where && page[off] == s.context[0] && contextMatches(s, page + off))
			return true;
	}
	return false;
}

enum class Decision {
	NotThisPage,     // page offset is not a verified one
	NoContext,       // verified offset, but the code there is something else
	Duplicate,       // context occurs a second time in the page: refuse
	AlreadyApplied,  // edit bytes already present
	Unexpected,      // context present, edit window holds unexpected bytes: refuse
	Apply,           // context present with the verified original bytes
};

// Pure decision for one site and one validated page. The caller checks that
// the page belongs to /usr/sbin/bluetoothd before acting on Apply.
static inline Decision decide(const PatchSite &s, uint64_t pageOffset, const uint8_t *page) {
	if (pageOffset != pageBase(s.fileOffset))
		return Decision::NotThisPage;
	const size_t where = inPage(s.fileOffset);
	const uint8_t *ctx = page + where;
	if (!contextMatches(s, ctx))
		return Decision::NoContext;
	if (occursElsewhere(s, page, where))
		return Decision::Duplicate;
	if (memcmp(ctx + s.editOffset, s.edit, s.editSize) == 0)
		return Decision::AlreadyApplied;
	if (memcmp(ctx + s.editOffset, s.context + s.editOffset, s.editSize) != 0)
		return Decision::Unexpected;
	return Decision::Apply;
}

// Builds the masked replacement for the context: only the edit window is
// marked for writing.
static inline bool buildReplacement(const PatchSite &s, uint8_t (&replace)[kMaxContext], uint8_t (&replaceMask)[kMaxContext]) {
	if (s.size > kMaxContext || s.editOffset + s.editSize > s.size)
		return false;
	memset(replace, 0, sizeof(replace));
	memset(replaceMask, 0, sizeof(replaceMask));
	memcpy(replace, s.context, s.size);
	memcpy(replace + s.editOffset, s.edit, s.editSize);
	for (size_t i = 0; i < s.editSize; i++)
		replaceMask[s.editOffset + i] = 0xFF;
	return true;
}

} // namespace csrusb

#endif /* CSRUSBFIXUP_PATCHSITES_HPP */
