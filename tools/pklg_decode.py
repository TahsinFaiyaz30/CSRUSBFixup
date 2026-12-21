#!/usr/bin/env python3
"""
pklg_decode.py - decode Apple PacketLogger (.pklg) captures, including the
ones written by BTstack's hci_dump (HCI_DUMP_PACKETLOGGER).

Record layout (big-endian, BTstack/PacketLogger classic):
    u32 len        ; = 9 + payload length
    u32 ts_sec
    u32 ts_usec
    u8  type       ; 0x00 cmd, 0x01 evt, 0x02 ACL out, 0x03 ACL in,
                   ; 0x08 SCO out, 0x09 SCO in, 0xFC log text, ...
    u8  payload[len-9]

Usage:
  pklg_decode.py <file.pklg> [--summary] [--no-redact] [--max N]

By default Bluetooth device addresses in decoded output are partially
redacted (first 3 bytes = OUI kept) so outputs can be shared/committed.
"""
import struct
import sys
from collections import Counter, OrderedDict

CMD_NAMES = {
    0x0401: "Inquiry", 0x0402: "Inquiry Cancel", 0x0405: "Create Connection",
    0x0406: "Disconnect", 0x0409: "Accept Connection Request",
    0x040B: "Link Key Request Reply", 0x040C: "Link Key Request Negative Reply",
    0x0419: "Remote Name Request", 0x041B: "Read Remote Supported Features",
    0x041C: "Read Remote Extended Features", 0x041D: "Read Remote Version Information",
    0x0428: "Setup Synchronous Connection", 0x042B: "IO Capability Request Reply",
    0x042C: "User Confirmation Request Reply",
    0x080D: "Write Link Policy Settings", 0x080F: "Write Default Link Policy Settings",
    0x0C01: "Set Event Mask", 0x0C03: "Reset", 0x0C05: "Set Event Filter",
    0x0C0D: "Read Stored Link Key", 0x0C12: "Delete Stored Link Key",
    0x0C13: "Write Local Name", 0x0C14: "Read Local Name",
    0x0C16: "Write Connection Accept Timeout", 0x0C18: "Write Page Timeout",
    0x0C1A: "Write Scan Enable", 0x0C1C: "Write Page Scan Activity",
    0x0C1E: "Write Inquiry Scan Activity", 0x0C23: "Read Class of Device",
    0x0C24: "Write Class of Device", 0x0C2D: "Read Transmit Power Level",
    0x0C2F: "Write Synchronous Flow Control Enable",
    0x0C31: "Set Controller To Host Flow Control", 0x0C33: "Host Buffer Size",
    0x0C38: "Read Number Of Supported IAC", 0x0C3A: "Write Current IAC LAP",
    0x0C43: "Write Inquiry Scan Type", 0x0C45: "Write Inquiry Mode",
    0x0C47: "Write Page Scan Type", 0x0C51: "Read Extended Inquiry Response",
    0x0C52: "Write Extended Inquiry Response", 0x0C56: "Write Simple Pairing Mode",
    0x0C58: "Read Inquiry Response Transmit Power Level",
    0x0C5A: "Read Default Erroneous Data Reporting",
    0x0C5B: "Write Default Erroneous Data Reporting",
    0x0C63: "Set Event Mask Page 2", 0x0C6D: "Write LE Host Supported",
    0x0C7A: "Write Secure Connections Host Support",
    0x0C7B: "Read Authenticated Payload Timeout",
    0x0C7C: "Write Authenticated Payload Timeout",
    0x1001: "Read Local Version Information", 0x1002: "Read Local Supported Commands",
    0x1003: "Read Local Supported Features", 0x1004: "Read Local Extended Features",
    0x1005: "Read Buffer Size", 0x1009: "Read BD_ADDR",
    0x100B: "Read Local Supported Codecs",
    0x1405: "Read RSSI", 0x1408: "Read Encryption Key Size",
    0x2001: "LE Set Event Mask", 0x2002: "LE Read Buffer Size",
    0x2003: "LE Read Local Supported Features", 0x2005: "LE Set Random Address",
    0x2006: "LE Set Advertising Parameters",
    0x2007: "LE Read Advertising Channel Tx Power", 0x2008: "LE Set Advertising Data",
    0x2009: "LE Set Scan Response Data", 0x200A: "LE Set Advertising Enable",
    0x200B: "LE Set Scan Parameters", 0x200C: "LE Set Scan Enable",
    0x200D: "LE Create Connection", 0x200E: "LE Create Connection Cancel",
    0x200F: "LE Read Filter Accept List Size", 0x2010: "LE Clear Filter Accept List",
    0x2011: "LE Add Device To Filter Accept List", 0x2016: "LE Read Remote Features",
    0x2018: "LE Rand", 0x201C: "LE Read Supported States",
    0x2022: "LE Set Data Length", 0x2023: "LE Read Suggested Default Data Length",
    0x2024: "LE Write Suggested Default Data Length",
    0x2027: "LE Add Device To Resolving List", 0x2029: "LE Clear Resolving List",
    0x202A: "LE Read Resolving List Size", 0x202D: "LE Set Address Resolution Enable",
    0x202E: "LE Set Resolvable Private Address Timeout",
    0x202F: "LE Read Maximum Data Length", 0x2031: "LE Set Default PHY",
    0x2036: "LE Set Extended Advertising Parameters",
    0x2039: "LE Set Extended Advertising Enable",
    0x203A: "LE Read Maximum Advertising Data Length",
    0x203B: "LE Read Number of Supported Advertising Sets",
    0x2041: "LE Set Extended Scan Parameters", 0x2042: "LE Set Extended Scan Enable",
    0x204B: "LE Read Transmit Power", 0x204E: "LE Set Privacy Mode",
}

EVT_NAMES = {
    0x01: "Inquiry Complete", 0x02: "Inquiry Result", 0x03: "Connection Complete",
    0x04: "Connection Request", 0x05: "Disconnection Complete",
    0x07: "Remote Name Request Complete", 0x08: "Encryption Change",
    0x0B: "Read Remote Supported Features Complete",
    0x0C: "Read Remote Version Information Complete",
    0x0E: "Command Complete", 0x0F: "Command Status", 0x10: "Hardware Error",
    0x13: "Number Of Completed Packets", 0x16: "PIN Code Request",
    0x17: "Link Key Request", 0x18: "Link Key Notification",
    0x22: "Inquiry Result with RSSI", 0x23: "Read Remote Extended Features Complete",
    0x2C: "Synchronous Connection Complete", 0x2F: "Extended Inquiry Result",
    0x31: "IO Capability Request", 0x32: "IO Capability Response",
    0x33: "User Confirmation Request", 0x36: "Simple Pairing Complete",
    0x3E: "LE Meta", 0xFF: "Vendor Specific",
}

LE_SUB = {0x01: "LE Connection Complete", 0x02: "LE Advertising Report",
          0x03: "LE Connection Update Complete", 0x04: "LE Read Remote Features Complete",
          0x0A: "LE Enhanced Connection Complete", 0x0D: "LE Extended Advertising Report"}

TYPE_NAMES = {0x00: "CMD", 0x01: "EVT", 0x02: "ACL>", 0x03: "ACL<", 0x08: "SCO>",
              0x09: "SCO<", 0xFB: "INFO", 0xFC: "LOG", 0xFD: "LOG2", 0xFE: "LOG3"}

STATUS = {0x00: "Success", 0x01: "Unknown HCI Command", 0x02: "Unknown Connection ID",
          0x0C: "Command Disallowed", 0x11: "Unsupported Feature or Parameter Value",
          0x12: "Invalid HCI Command Parameters"}

REDACT = True


def bdaddr(b):
    s = ":".join(f"{x:02X}" for x in reversed(b))
    if REDACT:
        s = s[:8] + ":xx:xx:xx"
    return s


def opname(op):
    if (op >> 10) == 0x3F:
        return f"Vendor 0x{op:04X}"
    return CMD_NAMES.get(op, f"OGF 0x{op >> 10:02X} OCF 0x{op & 0x3FF:03X}")


def decode_cmd(p):
    if len(p) < 3:
        return "short command", None
    op, plen = struct.unpack_from("<HB", p, 0)
    params = p[3:]
    extra = ""
    if op == 0x0401 and len(params) >= 5:
        extra = f" LAP={params[2]:02X}{params[1]:02X}{params[0]:02X} len={params[3]}*1.28s max={params[4]}"
    elif op in (0x0C56, 0x0C45, 0x0C2F, 0x0C1A, 0x0C6D, 0x200A, 0x0C43, 0x0C47) and params:
        extra = f" value=0x{params[0]:02X}"
    elif op == 0x200C and len(params) >= 2:
        extra = f" enable={params[0]} filter_dup={params[1]}"
    elif op == 0x2006 and len(params) >= 15:
        imin, imax, atype, own, ptype = struct.unpack_from("<HHBBB", params, 0)
        extra = (f" int={imin * 0.625:.1f}-{imax * 0.625:.1f}ms adv_type={atype} own_addr_type={own}"
                 f" chan_map=0x{params[13]:02X} filter={params[14]}")
    elif op == 0x2005 and len(params) >= 6:
        extra = f" addr={bdaddr(params[0:6])}"
    elif op == 0x2008 and params:
        extra = f" len={params[0]}"
    elif op == 0x0C01 and len(params) >= 8:
        extra = f" mask={params[::-1].hex()}"
    return f"{opname(op)} (0x{op:04X}) plen={plen}{extra}", op


def decode_evt(p, state):
    if len(p) < 2:
        return "short event", None
    code, plen = p[0], p[1]
    d = p[2:]
    name = EVT_NAMES.get(code, f"Event 0x{code:02X}")
    if code == 0x0E and len(d) >= 3:
        ncmd, op = struct.unpack_from("<BH", d, 0)
        ret = d[3:]
        st = ret[0] if ret else None
        s = f"{name} for {opname(op)} (0x{op:04X}) ncmd={ncmd}"
        if st is not None:
            s += f" status=0x{st:02X} ({STATUS.get(st, '?')})"
        if op == 0x1001 and len(ret) >= 9:
            hv, hr, lv, man, ls = struct.unpack_from("<BHBHH", ret, 1)
            s += f" HCI ver=0x{hv:02X} rev=0x{hr:04X} LMP ver=0x{lv:02X} subver=0x{ls:04X} manuf=0x{man:04X}"
            state["version"] = (hv, hr, lv, man, ls)
        elif op == 0x1009 and len(ret) >= 7:
            s += f" BD_ADDR={bdaddr(ret[1:7])}"
        elif op == 0x1005 and len(ret) >= 8:
            acl, sco, nacl, nsco = struct.unpack_from("<HBHH", ret, 1)
            s += f" ACL={acl}x{nacl} SCO={sco}x{nsco}"
        elif op == 0x2002 and len(ret) >= 4:
            lacl, nle = struct.unpack_from("<HB", ret, 1)
            s += f" LE ACL={lacl}x{nle}"
        elif op == 0x1003 and len(ret) >= 9:
            s += f" features={ret[1:9].hex()}"
            state["features"] = ret[1:9]
        elif op == 0x1002 and len(ret) >= 65:
            state["supported_cmds"] = ret[1:65]
            s += " (64-byte supported-commands bitmap)"
        elif op == 0x0C14 and len(ret) > 1:
            nm = ret[1:].split(b"\0")[0].decode("utf-8", "replace")
            s += f" name='{nm}'"
        return s, op
    if code == 0x0F and len(d) >= 4:
        st, ncmd, op = struct.unpack_from("<BBH", d, 0)
        return f"{name} for {opname(op)} (0x{op:04X}) status=0x{st:02X} ({STATUS.get(st, '?')}) ncmd={ncmd}", op
    if code == 0x01 and d:
        return f"{name} status=0x{d[0]:02X}", None
    if code in (0x02, 0x22, 0x2F) and d:
        n = d[0]
        addrs = []
        if n and len(d) >= 7:
            addrs.append(bdaddr(d[1:7]))
        return f"{name} num={n} first={addrs[0] if addrs else '-'}", None
    if code == 0x3E and d:
        sub = d[0]
        sname = LE_SUB.get(sub, f"sub 0x{sub:02X}")
        if sub == 0x02 and len(d) >= 11:
            n = d[1]
            etype, atype = d[2], d[3]
            addr = bdaddr(d[4:10])
            dlen = d[10]
            rssi = d[11 + dlen] - 256 if len(d) > 11 + dlen and d[11 + dlen] > 127 else (d[11 + dlen] if len(d) > 11 + dlen else None)
            return f"LE Meta: {sname} n={n} evt_type={etype} addr_type={atype} addr={addr} data_len={dlen} rssi={rssi}", None
        return f"LE Meta: {sname}", None
    if code == 0x10 and d:
        return f"{name} code=0x{d[0]:02X}", None
    return f"{name} plen={plen} {d[:16].hex()}", None


def parse(path):
    data = open(path, "rb").read()
    off = 0
    recs = []
    while off + 13 <= len(data):
        ln, sec, usec, typ = struct.unpack_from(">IIIB", data, off)
        if ln < 9 or off + 4 + ln > len(data):
            break
        payload = data[off + 13: off + 4 + ln]
        recs.append((sec + usec / 1e6, typ, payload))
        off += 4 + ln
    return recs, off, len(data)


def main():
    global REDACT
    args = sys.argv[1:]
    summary_only = "--summary" in args
    if "--no-redact" in args:
        REDACT = False
    maxn = None
    if "--max" in args:
        maxn = int(args[args.index("--max") + 1])
    files = [a for a in args if not a.startswith("--") and not a.isdigit()]
    for path in files:
        recs, used, total = parse(path)
        print(f"===== {path}: {len(recs)} records, parsed {used}/{total} bytes")
        if not recs:
            continue
        t0 = recs[0][0]
        state = {}
        pending = OrderedDict()
        sent = Counter()
        completed = Counter()
        statuses = Counter()
        evt_counter = Counter()
        logs = Counter()
        printed = 0
        unanswered = []
        for ts, typ, p in recs:
            rel = ts - t0
            tname = TYPE_NAMES.get(typ, f"0x{typ:02X}")
            if typ == 0x00:
                text, op = decode_cmd(p)
                if op is not None:
                    sent[op] += 1
                    if op in pending:
                        unanswered.append((pending[op], op))
                    pending[op] = rel
            elif typ == 0x01:
                text, op = decode_evt(p, state)
                evt_counter[p[0] if p else -1] += 1
                if op is not None:
                    completed[op] += 1
                    pending.pop(op, None)
                    if p[0] == 0x0E and len(p) >= 6:
                        statuses[(op, p[5])] += 1
                    elif p[0] == 0x0F and len(p) >= 3:
                        statuses[(op, p[2])] += 1
            elif typ in (0xFB, 0xFC, 0xFD, 0xFE):
                text = p.split(b"\0")[0].decode("utf-8", "replace").rstrip()
                key = text
                for tok in text.split():
                    if any(c.isdigit() for c in tok):
                        key = key.replace(tok, "#")
                logs[key[:120]] += 1
            else:
                text = f"{len(p)} bytes {p[:12].hex()}"
            if not summary_only and (maxn is None or printed < maxn):
                print(f"{rel:9.3f} {tname:5} {text}")
                printed += 1
        print("----- summary -----")
        print(f"duration: {recs[-1][0] - t0:.3f} s")
        for op, n in sorted(sent.items(), key=lambda kv: list(sent).index(kv[0])):
            c = completed.get(op, 0)
            sts = ", ".join(f"0x{st:02X}x{k}" for (o, st), k in statuses.items() if o == op)
            flag = "" if c >= n else "   <-- NO RESPONSE for some" if c else "   <-- NEVER ANSWERED"
            print(f"  cmd 0x{op:04X} {opname(op):45} sent={n:3} answered={c:3} statuses[{sts}]{flag}")
        if pending:
            print("  outstanding at end of capture:", ", ".join(f"0x{op:04X} {opname(op)} (sent at {t:.3f}s)" for op, t in pending.items()))
        print("  events:", ", ".join(f"{EVT_NAMES.get(k, hex(k))}x{v}" for k, v in evt_counter.most_common()))
        if "version" in state:
            hv, hr, lv, man, ls = state["version"]
            print(f"  controller: HCI 0x{hv:02X} rev 0x{hr:04X} LMP 0x{lv:02X} sub 0x{ls:04X} manufacturer 0x{man:04X}")
        if "supported_cmds" in state:
            sc = state["supported_cmds"]
            # octet/bit positions from Core spec Vol 4 Part E 6.27
            checks = {"Reset (o5b7)": (5, 7),
                      "Read Sync Flow Control Enable (o10b3)": (10, 3),
                      "Write Sync Flow Control Enable (o10b4)": (10, 4),
                      "Setup Synchronous Connection (o16b3)": (16, 3),
                      "Set Event Mask Page 2 (o22b2)": (22, 2),
                      "LE Set Advertising Parameters (o25b5)": (25, 5),
                      "LE Set Scan Parameters (o26b2)": (26, 2),
                      "Write Secure Connections Host Support (o33b6)": (33, 6),
                      "LE Set Data Length (o35b1)": (35, 1),
                      "LE Add Device To Resolving List (o35b6)": (35, 6),
                      "LE Set Address Resolution Enable (o36b4)": (36, 4),
                      "LE Set Default PHY (o37b0)": (37, 0),
                      "LE Set Extended Adv Params (o37b5)": (37, 5),
                      "LE Set Extended Scan Params (o39b0)": (39, 0)}
            print("  supported-commands bitmap:", sc.hex())
            for k, (o, b) in checks.items():
                print(f"    {k}: {'yes' if sc[o] & (1 << b) else 'no'}")
        if "features" in state:
            f = state["features"]
            print(f"  LMP features: {f.hex()}  (eSCO={'yes' if f[3] & 0x80 else 'no'}, LE={'yes' if f[4] & 0x40 else 'no'},"
                  f" SSP={'yes' if f[6] & 0x08 else 'no'}, EIR={'yes' if f[6] & 0x01 else 'no'}, SCO-link={'yes' if f[1] & 0x08 else 'no'})")
        if logs:
            print("  most frequent log lines:")
            for k, v in logs.most_common(25):
                print(f"    {v:6} x {k}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
