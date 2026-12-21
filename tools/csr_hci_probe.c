/*
 * csr_hci_probe.c - CSRUSBFixup diagnostic
 *
 * Sends diagnostic HCI commands (Reset 0x0C03, Read Local Version 0x1001, or a
 * raw opcode with parameters, e.g. Write SCO Flow Control Enable 0x0C2F) to a
 * USB Bluetooth controller through Apple's IOUSBLib, using the SAME call that
 * bluetoothd's bm3_usb transport uses (IOUSBDeviceInterface DeviceRequest on
 * the default control pipe, bRequest=0, wValue=0, wIndex=<HCI interface>),
 * and reads the resulting HCI event from the interrupt IN pipe.
 *
 * It compares bmRequestType 0x21 (Class|Interface - what bluetoothd sends)
 * with 0x20 (Class|Device - what the Bluetooth USB transport spec, Linux,
 * Windows and BTstack send).
 *
 * The controller must not be in use (bluetoothHostControllerSwitchBehavior
 * = never, BTstack not running).  Needs no root.  Changes nothing persistent.
 *
 * Build:  clang -Wall -O2 -o csr_hci_probe csr_hci_probe.c \
 *             -framework IOKit -framework CoreFoundation
 * Usage:  ./csr_hci_probe [--vid 0x0a12] [--pid 0x0001] [--stop-on-silence]
 *                         [--read-size N] [--gap-ms N] [--seq STEP,STEP,...]
 *   STEP = <bmRequestType hex>:<command>[@<seconds to wait for the event>]
 *   command = reset | version | op<opcode hex>[-<parameter bytes hex>]
 *   STEP may also be pause<ms> (1..10000, not with --replay): extra idle time.
 *   --gap-ms N: idle time after every step, 0..1000 (default 100).
 *   Each step line ends with t=+<ms> since the first step started.
 *   LE Connection Complete events print their status only, never the address.
 *   --read-size N: bytes requested per interrupt-IN read.  Default 0 = the
 *       endpoint's max packet size (16 on this dongle), as Linux btusb reads;
 *       events are reassembled from the packets.  272 reproduces bluetoothd,
 *       which asks for mps rounded up past 256: such a read completes only on a
 *       short packet, so an event that exactly fills its packets (e.g. a 16-byte
 *       event) waits for a zero-length packet (ZLP) or for the next event.
 *   Each step logs its reads as "usb: 16+16+6" ("Z" = zero-length packet).
 *   e.g.  --seq 20:reset,20:version
 *   --replay requires the tested revision and expected Command Complete statuses.
 *
 * WARNING: this clone never completes some commands it advertises (verified:
 * Read Synchronous Flow Control Enable 0x0C2E; Write 0x0C2F per BTstack log)
 * and then ignores everything, even HCI Reset, until it is power-cycled
 * (USB re-enumeration and suspend/resume do not recover it).
 *
 * --radio is used with --replay by tools/replay_bluetoothd_init.sh for
 * bounded passive discovery, Classic inquiry and non-connectable advertising.
 * Only event counts and statuses are printed. No peer identity is recorded.
 */
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/usb/IOUSBLib.h>
#include <mach/mach.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

typedef IOUSBDeviceInterface245 **DevIf;
typedef IOUSBInterfaceInterface245 **IntfIf;

static const char *kr_name(IOReturn kr) {
    switch (kr) {
    case kIOReturnSuccess: return "kIOReturnSuccess";
    case kIOUSBPipeStalled: return "kIOUSBPipeStalled (device STALLed the request)";
    case kIOUSBTransactionTimeout: return "kIOUSBTransactionTimeout";
    case kIOReturnAborted: return "kIOReturnAborted";
    case kIOReturnNotResponding: return "kIOReturnNotResponding";
    case kIOReturnExclusiveAccess: return "kIOReturnExclusiveAccess";
    case kIOReturnNotOpen: return "kIOReturnNotOpen";
    case kIOReturnNotPermitted: return "kIOReturnNotPermitted";
    case kIOReturnBadArgument: return "kIOReturnBadArgument";
    case kIOReturnTimeout: return "kIOReturnTimeout";
    case kIOReturnNoDevice: return "kIOReturnNoDevice";
    default: return "other";
    }
}

typedef struct {
    int done;
    IOReturn result;
    UInt32 len;
    UInt8 buf[512];
} ReadCtx;

static void read_cb(void *refcon, IOReturn result, void *arg0) {
    ReadCtx *c = (ReadCtx *)refcon;
    c->result = result;
    c->len = (UInt32)(uintptr_t)arg0;
    c->done = 1;
    CFRunLoopStop(CFRunLoopGetCurrent());
}

// AbortPipe may complete asynchronously. Never recycle an outstanding
// callback's stack buffer. The process exits if cancellation cannot drain.
static void wait_read(ReadCtx *c, CFAbsoluteTime deadline) {
    while (!c->done) {
        double seconds = deadline - CFAbsoluteTimeGetCurrent();
        if (seconds <= 0) break;
        CFRunLoopRunInMode(kCFRunLoopDefaultMode, seconds, true);
    }
}

static void cancel_read(IntfIf intf, UInt8 pipe, ReadCtx *c) {
    (*intf)->AbortPipe(intf, pipe);
    wait_read(c, CFAbsoluteTimeGetCurrent() + 1);
    if (!c->done) {
        fprintf(stderr, "STOPPED: interrupt read did not drain after abort\n");
        exit(1);
    }
}

/* HCI event reassembly.  A read can return part of an event (one packet at a
 * time) or several events (a read that collected a full-size packet and then
 * the packets of the next event). */
static UInt8 g_asm[1024];
static UInt32 g_asm_len = 0;

static void asm_append(const UInt8 *p, UInt32 n) {
    if (g_asm_len + n > sizeof g_asm) g_asm_len = 0; /* cannot happen with sane events: resync */
    memcpy(g_asm + g_asm_len, p, n);
    g_asm_len += n;
}

static int asm_pop(UInt8 *out, UInt32 *outlen) {
    if (g_asm_len < 2) return 0;
    UInt32 need = 2u + g_asm[1];
    if (g_asm_len < need) return 0;
    memcpy(out, g_asm, need);
    *outlen = need;
    memmove(g_asm, g_asm + need, g_asm_len - need);
    g_asm_len -= need;
    return 1;
}

static long long get_num_prop(io_service_t s, const char *key) {
    CFStringRef k = CFStringCreateWithCString(NULL, key, kCFStringEncodingUTF8);
    CFTypeRef v = IORegistryEntryCreateCFProperty(s, k, NULL, 0);
    CFRelease(k);
    long long out = -1;
    if (v && CFGetTypeID(v) == CFNumberGetTypeID()) CFNumberGetValue((CFNumberRef)v, kCFNumberLongLongType, &out);
    if (v) CFRelease(v);
    return out;
}

static void hexdump(const UInt8 *b, UInt32 n) {
    for (UInt32 i = 0; i < n; i++) printf("%02X ", b[i]);
}

/* Prints an event, hiding secrets: Return Link Keys (0x15) carries BD_ADDRs and
 * link keys, Read BD_ADDR (0x1009) the controller address (last 3 bytes). */
static void print_event(const UInt8 *e, UInt32 n) {
    if (n >= 3 && e[0] == 0x15) {
        printf("15 .. (Return Link Keys: %u key(s), contents redacted)", e[2]);
        return;
    }
    if (n >= 12 && e[0] == 0x0E && e[3] == 0x09 && e[4] == 0x10) {
        hexdump(e, 6);
        printf("(address redacted) ");
        return;
    }
    hexdump(e, n);
}

static void describe_event(const UInt8 *e, UInt32 n) {
    if (n >= 6 && e[0] == 0x0E) {
        UInt16 op = e[3] | (e[4] << 8);
        printf("  -> Command Complete opcode 0x%04X status 0x%02X", op, e[5]);
        if (op == 0x0C0D && n >= 10)
            printf(" (max keys %u, keys read %u)", e[6] | (e[7] << 8), e[8] | (e[9] << 8));
        if (op == 0x1001 && n >= 14)
            printf(" (HCI ver 0x%02X rev 0x%04X LMP ver 0x%02X manuf 0x%04X subver 0x%04X)",
                   e[6], e[7] | (e[8] << 8), e[9], e[10] | (e[11] << 8), e[12] | (e[13] << 8));
    } else if (n >= 6 && e[0] == 0x0F) {
        printf("  -> Command Status opcode 0x%04X status 0x%02X", e[4] | (e[5] << 8), e[2]);
    } else if (n >= 1) {
        printf("  -> event 0x%02X", e[0]);
    }
}

// EIR and LE advertising data use the same length/type/value fields.
// Test a requested label in memory only. Never print names or addresses.
static int name_matches(const UInt8 *p, size_t n, const char *prefix) {
    if (!prefix || !*prefix) return 0;
    const size_t length = strlen(prefix);
    while (n && p[0] && p[0] < n) {
        size_t field = p[0];
        if ((p[1] == 0x08 || p[1] == 0x09) && field - 1 >= length &&
            !strncasecmp((const char *)p + 2, prefix, length)) return 1;
        p += field + 1;
        n -= field + 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    int vid = 0x0A12, pid = 0x0001;
    const char *seq = "21:reset,20:reset,21:version,20:version,21:reset,20:reset";
    int stop_on_silence = 0, replay = 0, failed = 0, radio = 0;
    unsigned le_reports = 0, inquiry_results = 0, le_matches = 0, classic_matches = 0;
    const char *prefix = getenv("CSRUSB_NAME_PREFIX");
    int inquiry_done = -1, capture_error = 0;
    UInt32 read_size_opt = 0;
    long gap_ms = 100;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--gap-ms") && i + 1 < argc) {
            gap_ms = strtol(argv[++i], NULL, 10);
            if (gap_ms < 0 || gap_ms > 1000) { fprintf(stderr, "--gap-ms must be 0..1000\n"); return 2; }
        }
        else if (!strcmp(argv[i], "--vid") && i + 1 < argc) vid = (int)strtol(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "--pid") && i + 1 < argc) pid = (int)strtol(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "--seq") && i + 1 < argc) seq = argv[++i];
        else if (!strcmp(argv[i], "--radio")) radio = 1;
        else if (!strcmp(argv[i], "--replay")) replay = stop_on_silence = 1;
        else if (!strcmp(argv[i], "--stop-on-silence")) stop_on_silence = 1;
        else if (!strcmp(argv[i], "--read-size") && i + 1 < argc) read_size_opt = (UInt32)strtoul(argv[++i], NULL, 0);
        else { fprintf(stderr, "usage: %s [--vid N] [--pid N] [--stop-on-silence] [--read-size N] [--gap-ms N] [--seq 21:reset,20:version,...]\n", argv[0]); return 2; }
    }

    if (radio && !replay) return 2;
    CFMutableDictionaryRef match = IOServiceMatching(kIOUSBDeviceClassName);
    CFNumberRef nv = CFNumberCreate(NULL, kCFNumberIntType, &vid);
    CFNumberRef np = CFNumberCreate(NULL, kCFNumberIntType, &pid);
    CFDictionarySetValue(match, CFSTR(kUSBVendorID), nv);
    CFDictionarySetValue(match, CFSTR(kUSBProductID), np);
    CFRelease(nv); CFRelease(np);
    io_service_t svc = IOServiceGetMatchingService(kIOMainPortDefault, match);
    if (!svc) { printf("device %04x:%04x not found\n", vid, pid); return 1; }
    printf("device %04X:%04X bcdDevice 0x%04X locationID 0x%08X\n", vid, pid,
           (unsigned)get_num_prop(svc, "bcdDevice"), (unsigned)get_num_prop(svc, "locationID"));

    uint64_t registry_id = 0;
    if (IORegistryEntryGetRegistryEntryID(svc, &registry_id) != KERN_SUCCESS) return 1;
    printf("USB entry ID 0x%llx\n", (unsigned long long)registry_id);
    const char *expected = getenv("CSRUSB_ENTRY_ID");
    if ((expected && strtoull(expected, NULL, 0) != registry_id) ||
        (replay && (vid != 0x0A12 || pid != 1 || get_num_prop(svc, "bcdDevice") != 0x8891))) {
        fprintf(stderr, "Unexpected USB attachment or revision. No command sent.\n");
        IOObjectRelease(svc);
        return 1;
    }

    IOCFPlugInInterface **plug = NULL;
    SInt32 score = 0;
    kern_return_t kr = IOCreatePlugInInterfaceForService(svc, kIOUSBDeviceUserClientTypeID,
                                                         kIOCFPlugInInterfaceID, &plug, &score);
    IOObjectRelease(svc);
    if (kr || !plug) { printf("IOCreatePlugInInterfaceForService(device) failed 0x%08x\n", kr); return 1; }
    DevIf dev = NULL;
    (*plug)->QueryInterface(plug, CFUUIDGetUUIDBytes(kIOUSBDeviceInterfaceID245), (LPVOID *)&dev);
    IODestroyPlugInInterface(plug);
    if (!dev) { printf("QueryInterface(device) failed\n"); return 1; }

    kr = (*dev)->USBDeviceOpen(dev);
    printf("USBDeviceOpen: 0x%08x %s\n", kr, kr_name(kr));
    if (kr != kIOReturnSuccess) { (*dev)->Release(dev); return 1; }

    /* find interface 0 (HCI: class E0/01/01, endpoints intr-IN, bulk-OUT, bulk-IN) */
    IOUSBFindInterfaceRequest req = {kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare,
                                     kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare};
    io_iterator_t it = 0;
    kr = (*dev)->CreateInterfaceIterator(dev, &req, &it);
    if (kr) { printf("CreateInterfaceIterator failed 0x%08x\n", kr); return 1; }
    IntfIf intf = NULL;
    UInt8 ifnum = 0xFF;
    io_service_t isvc;
    while ((isvc = IOIteratorNext(it))) {
        IOCFPlugInInterface **ip = NULL;
        if (IOCreatePlugInInterfaceForService(isvc, kIOUSBInterfaceUserClientTypeID,
                                              kIOCFPlugInInterfaceID, &ip, &score) == 0 && ip) {
            IntfIf cand = NULL;
            (*ip)->QueryInterface(ip, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID245), (LPVOID *)&cand);
            IODestroyPlugInInterface(ip);
            UInt8 n = 0xFF;
            if (cand) (*cand)->GetInterfaceNumber(cand, &n);
            if (cand && n == 0 && !intf) { intf = cand; ifnum = n; }
            else if (cand) (*cand)->Release(cand);
        }
        IOObjectRelease(isvc);
    }
    IOObjectRelease(it);
    if (!intf) { printf("HCI interface 0 not found\n"); return 1; }

    kr = (*intf)->USBInterfaceOpen(intf);
    printf("USBInterfaceOpen(if %u): 0x%08x %s\n", ifnum, kr, kr_name(kr));
    if (kr) { printf("cannot open HCI interface (in use by bluetoothd/BTstack?) - aborting\n"); return 1; }

    UInt8 nep = 0, intr_pipe = 0;
    UInt16 intr_mps = 0;
    (*intf)->GetNumEndpoints(intf, &nep);
    for (UInt8 p = 1; p <= nep; p++) {
        UInt8 dir, num, tt, interval; UInt16 mps;
        if ((*intf)->GetPipeProperties(intf, p, &dir, &num, &tt, &mps, &interval) == 0) {
            printf("  pipe %u: ep 0x%02X type %u mps %u\n", p, (dir == kUSBIn ? 0x80 : 0) | num, tt, mps);
            if (dir == kUSBIn && tt == kUSBInterrupt && !intr_pipe) { intr_pipe = p; intr_mps = mps; }
        }
    }
    if (!intr_pipe) { printf("no interrupt IN pipe\n"); return 1; }
    UInt32 rsize = read_size_opt ? read_size_opt : intr_mps;
    if (rsize == 0 || rsize > sizeof(((ReadCtx *)0)->buf)) rsize = sizeof(((ReadCtx *)0)->buf);
    const int packet_reads = (intr_mps && rsize == intr_mps);
    printf("interrupt-IN reads of %u byte(s)%s\n", (unsigned)rsize,
           packet_reads ? " (one packet per read, as Linux btusb)" : (rsize == 272 ? " (as bluetoothd)" : ""));

    if (replay && (intr_mps != 16 || !packet_reads)) {
        fprintf(stderr, "Unexpected event endpoint or read size. No command sent.\n");
        return 1;
    }

    CFRunLoopSourceRef src = NULL;
    kr = (*intf)->CreateInterfaceAsyncEventSource(intf, &src);
    if (kr || !src) { printf("CreateInterfaceAsyncEventSource failed 0x%08x\n", kr); return 1; }
    CFRunLoopAddSource(CFRunLoopGetCurrent(), src, kCFRunLoopDefaultMode);

    /* drain anything stale (e.g. a pending event); stop after 200 ms of silence */
    for (int drained = 0; drained < 64; drained++) {
        ReadCtx c = {0};
        if ((*intf)->ReadPipeAsync(intf, intr_pipe, c.buf, rsize, read_cb, &c)) return 1;
        wait_read(&c, CFAbsoluteTimeGetCurrent() + 0.2);
        if (!c.done) { cancel_read(intf, intr_pipe, &c); break; }
        if (c.result != kIOReturnSuccess || drained == 63) return 1;
        printf("stale data drained: %u byte(s)\n", (unsigned)c.len);
    }
    g_asm_len = 0;

    char *s = strdup(seq), *save = NULL;
    int step = 0, ok20 = 0, ok21 = 0, tot20 = 0, tot21 = 0;
    const CFAbsoluteTime t_start = CFAbsoluteTimeGetCurrent();
    for (char *tok = strtok_r(s, ",", &save); tok; tok = strtok_r(NULL, ",", &save)) {
        unsigned rt = 0; char what[96] = {0};
        if (!strncmp(tok, "pause", 5)) {
            // pause<ms>: idle time added after the previous step's gap.
            long ms = strtol(tok + 5, NULL, 10);
            if (replay || ms < 1 || ms > 10000) { printf("bad or disallowed step %s\n", tok); failed = 1; break; }
            printf("[-] pause %ld ms | t=+%.0f ms\n", ms, (CFAbsoluteTimeGetCurrent() - t_start) * 1000);
            fflush(stdout);
            usleep((useconds_t)(ms * 1000));
            continue;
        }
        if (sscanf(tok, "%x:%95s", &rt, what) != 2) continue;
        double wait_s = 1.5;
        char *at = strchr(what, '@');
        if (at) { wait_s = atof(at + 1); *at = 0; if (wait_s <= 0 || wait_s > 30) wait_s = 1.5; }
        UInt8 cmd[3 + 32];
        UInt16 cmdlen = 3;
        if (!strcmp(what, "reset")) { cmd[0] = 0x03; cmd[1] = 0x0C; cmd[2] = 0; }
        else if (!strcmp(what, "version")) { cmd[0] = 0x01; cmd[1] = 0x10; cmd[2] = 0; }
        else if (radio && !strcmp(what, "private")) {
            // Fresh non-resolvable private address. Keep it out of the log.
            cmd[0] = 0x05; cmd[1] = 0x20; cmd[2] = 6;
            arc4random_buf(cmd + 3, 6);
            cmd[8] &= 0x3F;
            cmd[3] = (cmd[3] & 0xFC) | 1;  // at least one zero and one one
            cmdlen = 9;
        }
        else if (!strncmp(what, "op", 2)) {
            char *end = NULL;
            unsigned long op = strtoul(what + 2, &end, 16);
            if (end == what + 2 || op > 0xFFFF) { printf("bad opcode in %s\n", what); continue; }
            unsigned plen = 0;
            if (*end == '-') {
                const char *h = end + 1;
                while (h[0] && h[1] && plen < 32) {
                    unsigned b; if (sscanf(h, "%2x", &b) != 1) break;
                    cmd[3 + plen++] = (UInt8)b; h += 2;
                }
            }
            cmd[0] = (UInt8)(op & 0xFF); cmd[1] = (UInt8)(op >> 8); cmd[2] = (UInt8)plen;
            cmdlen = (UInt16)(3 + plen);
        }
        else { printf("unknown command %s\n", what); continue; }
        step++;

        const UInt16 sent_op = (UInt16)(cmd[0] | (cmd[1] << 8));
        if (replay && (rt != 0x20 || sent_op == 0x0C2E || sent_op == 0x0C2F ||
                       sent_op == 0x0C31 || sent_op == 0x0C2A || sent_op == 0x0C5B || sent_op == 0x0C0D || sent_op == 0x200E)) {
            printf("STOPPED: unsafe replay step %d (%s), no command sent\n", step, what);
            failed = 1;
            break;
        }
        ReadCtx c = {0};
        IOReturn rk = (*intf)->ReadPipeAsync(intf, intr_pipe, c.buf, rsize, read_cb, &c);
        if (rk != kIOReturnSuccess) {
            printf("STOPPED: cannot start interrupt read (0x%08x), no command sent\n", rk);
            failed = 1;
            break;
        }
        IOUSBDevRequestTO r = {0};
        r.bmRequestType = (UInt8)rt; r.bRequest = 0; r.wValue = 0; r.wIndex = ifnum;
        r.wLength = cmdlen; r.pData = cmd; r.noDataTimeout = 1000; r.completionTimeout = 1000;
        IOReturn ck = (*dev)->DeviceRequestTO(dev, &r);
        printf("[%d] bmRequestType=0x%02X %-11s DeviceRequest -> 0x%08x %-45s", step, rt, what, ck, kr_name(ck));
        fflush(stdout);
        /* Collect interrupt-IN reads, reassemble events, and wait for the
         * Command Complete / Command Status of THIS opcode.  Other events are
         * summarised without addresses (LE advertising reports only counted)
         * and do not count as an answer. */
        int matched = 0, others = 0, adv_reports = 0, read_pending = (rk == kIOReturnSuccess);
        char usb_log[160] = "";
        size_t ul = 0;
        int nreads = 0;
        UInt32 match_len = 0;
        CFAbsoluteTime deadline = CFAbsoluteTimeGetCurrent() + wait_s;
        int expected_complete = 0;
        const int scan = radio && sent_op == 0x200C && cmdlen == 5 && cmd[3] == 1;
        const int inquiry = radio && sent_op == 0x0401;
        int collecting = 0;
        while (read_pending) {
            wait_read(&c, deadline);
            if (!c.done) break;
            read_pending = 0;
            if (c.result != kIOReturnSuccess || c.len > rsize) { capture_error = 1; printf(" | read completed with 0x%08x %s", c.result, kr_name(c.result)); break; }
            if (nreads++ < 16 && ul < sizeof usb_log - 8)
                ul += (size_t)(c.len ? snprintf(usb_log + ul, sizeof usb_log - ul, "%s%u", ul ? "+" : "", (unsigned)c.len)
                                     : snprintf(usb_log + ul, sizeof usb_log - ul, "%sZ", ul ? "+" : ""));
            asm_append(c.buf, c.len);
            UInt8 e[300];
            UInt32 n = 0;
            while (asm_pop(e, &n)) {
                int is_cc = (n >= 6 && e[0] == 0x0E && (UInt16)(e[3] | (e[4] << 8)) == sent_op);
                int is_cs = (n >= 6 && e[0] == 0x0F && (UInt16)(e[4] | (e[5] << 8)) == sent_op);
                if (!matched && (is_cc || is_cs)) {
                    matched = 1; match_len = n;
                    // 0x0C2C really returns Unknown HCI Command. The static
                    // settings and restore callbacks tolerate it (analysis §3d).
                    expected_complete = is_cc && (e[5] == 0x00
                        || (sent_op == 0x0C2C && e[5] == 0x01));
                    if (inquiry) expected_complete = is_cs && e[2] == 0;
                    if ((scan || inquiry) && expected_complete && ck == kIOReturnSuccess) {
                        collecting = 1;
                        deadline = CFAbsoluteTimeGetCurrent() + (scan ? 10.0 : 9.0);
                    }
                    if (replay && expected_complete && is_cc && e[5]) printf(" [expected nonzero status]");
                    printf(" | event: "); print_event(e, n); describe_event(e, n);
                } else if (n >= 4 && e[0] == 0x3E && e[2] == 0x02) {
                    size_t start = 4;
                    for (unsigned i = 0; i < e[3]; i++) {
                        if (start + 10 > n || start + 10 + e[start + 8] > n) {
                            capture_error = 1;
                            break;
                        }
                        size_t len = e[start + 8];
                        le_matches += name_matches(e + start + 9, len, prefix);
                        start += 10 + len;
                        adv_reports++;
                        le_reports++;
                    }
                    if (start != n) capture_error = 1;
                } else if (inquiry && n >= 3 && (e[0] == 0x02 || e[0] == 0x22 || e[0] == 0x2F)) {
                    // Extended Inquiry Result has one 240-byte EIR at offset 17.
                    if (e[0] == 0x2F) {
                        if (n != 257 || e[2] != 1) { capture_error = 1; continue; }
                        classic_matches += name_matches(e + 17, n - 17, prefix);
                    } else if (n != 3u + 14u * e[2]) { capture_error = 1; continue; }
                    inquiry_results += e[2];
                } else if (inquiry && n == 3 && e[0] == 0x01) {
                    inquiry_done = e[2];
                    collecting = 0;
                    printf(" | Inquiry Complete status 0x%02X", e[2]);
                } else if (n >= 4 && e[0] == 0x3E && (e[2] == 0x01 || e[2] == 0x0A)) {
                    // LE (Enhanced) Connection Complete: status only, no address.
                    printf(" | LE Connection Complete status 0x%02X", e[3]);
                } else if (others < 4) {
                    printf(" | other event 0x%02X len %u", e[0], (unsigned)n);
                    if (n >= 6 && e[0] == 0x0E) printf(" (Command Complete 0x%04X)", e[3] | (e[4] << 8));
                    if (n >= 6 && e[0] == 0x0F) printf(" (Command Status 0x%04X)", e[4] | (e[5] << 8));
                    others++;
                }
            }
            if (matched && !collecting) break;
            if (CFAbsoluteTimeGetCurrent() >= deadline) break;
            memset(&c, 0, sizeof c);
            read_pending = ((*intf)->ReadPipeAsync(intf, intr_pipe, c.buf, rsize, read_cb, &c) == kIOReturnSuccess);
            if (!read_pending) capture_error = 1;
        }
        /* With one-packet reads the end of an event that exactly fills its
         * packets is visible: does the device send a zero-length packet? */
        int zlp = -1;
        if (matched && packet_reads && match_len % intr_mps == 0) {
            memset(&c, 0, sizeof c);
            read_pending = ((*intf)->ReadPipeAsync(intf, intr_pipe, c.buf, rsize, read_cb, &c) == kIOReturnSuccess);
            if (read_pending) {
                wait_read(&c, CFAbsoluteTimeGetCurrent() + 0.15);
                if (c.done) {
                    read_pending = 0;
                    if (c.result == kIOReturnSuccess && c.len == 0) zlp = 1;
                    else { zlp = 0; if (c.result == kIOReturnSuccess) asm_append(c.buf, c.len); }
                } else {
                    zlp = 0;
                }
            }
        }
        if (read_pending && !c.done) {
            cancel_read(intf, intr_pipe, &c);
            if (c.done && c.len) printf(" | aborted read already held %u byte(s)", (unsigned)c.len);
        }
        if (adv_reports) printf(" | %d LE advertising report(s) (contents not shown)", adv_reports);
        if (!matched) printf(" | no Command Complete/Status for 0x%04X within %.1f s", sent_op, wait_s);
        if (ul) printf(" | usb: %s", usb_log);
        if (zlp == 1) printf(" | ZLP after the %u-byte event", (unsigned)match_len);
        if (zlp == 0) printf(" | NO ZLP after the %u-byte event", (unsigned)match_len);
        if (g_asm_len) printf(" | %u byte(s) of an incomplete event buffered", (unsigned)g_asm_len);
        printf(" | t=+%.0f ms\n", (CFAbsoluteTimeGetCurrent() - t_start) * 1000);
        int good = (ck == kIOReturnSuccess && matched && (!replay || expected_complete));
        if (inquiry && inquiry_done != 0) good = 0;
        if (radio && good && sent_op == 0x200A && cmdlen == 4 && cmd[3] == 1) {
            fflush(stdout);
            sleep(2);
        }
        if (rt == 0x20) { tot20++; ok20 += good; } else if (rt == 0x21) { tot21++; ok21 += good; }
        if (stop_on_silence && !good) {
            failed = 1;
            if (matched || ck != kIOReturnSuccess) {
                printf("STOPPED: USB failure or unexpected completion for step %d (%s)\n", step, what);
                break;
            }
            printf("STOPPED: no answer for step %d (%s). The controller may now ignore every command\n"
                   "         until it is unplugged and plugged back in.\n", step, what);
            break;
        }
        usleep((useconds_t)(gap_ms * 1000));
    }
    free(s);
    if (radio) {
        if (prefix && *prefix) printf("Local name prefix matches: %u LE, %u Classic (reports, not unique devices)\n",
                                       le_matches, classic_matches);
        printf("RADIO: %u LE reports, %u Classic results, inquiry status %d, read error %d\n",
               le_reports, inquiry_results, inquiry_done, capture_error);
    }
    if (replay) printf("SUMMARY: replay completions accepted %d/%d\n", ok20, tot20);
    else printf("SUMMARY: bmRequestType 0x21 answered %d/%d, 0x20 answered %d/%d\n", ok21, tot21, ok20, tot20);

    CFRunLoopRemoveSource(CFRunLoopGetCurrent(), src, kCFRunLoopDefaultMode);
    CFRelease(src);
    (*intf)->USBInterfaceClose(intf);
    (*intf)->Release(intf);
    (*dev)->USBDeviceClose(dev);
    (*dev)->Release(dev);
    return (failed || capture_error || step == 0) ? 1 : 0;
}
