//
//  CSRUSBFixup.cpp
//  CSRUSBFixup - Lilu plugin
//
//  Problem 1 - HCI command transfers are rejected (verified on hardware)
//  ----------------------------------------------------------------------
//  macOS 12+ talks to USB Bluetooth controllers from user space: the "bm3_usb"
//  transport inside /usr/sbin/bluetoothd sends every HCI command as a control
//  transfer on endpoint 0 via IOUSBDeviceInterface::DeviceRequestAsync with
//
//      bmRequestType = 0x21  (host-to-device | class | INTERFACE)
//      bRequest = 0, wValue = 0, wIndex = <HCI interface number, 0>
//
//  The Bluetooth Core spec USB transport (Vol 4, Part B) and every other host
//  stack (Linux btusb, Windows bthusb, BTstack) use bmRequestType 0x20
//  (host-to-device | class | DEVICE).  The tested "CSR8510 A10" clone
//  (USB 0A12:0001, bcdDevice 0x8891, HCI/LMP 0x0C, subversion 0x0201) STALLs
//  the 0x21 request and answers the 0x20 one.  bluetoothd's completion
//  callback ignores the transfer status, so the stall is silent and the stack
//  reports "HCI expected event 14 with opcode OI_DHCI_RESET_OPCODE timedout",
//  then sets bluetoothExternalDongleFailed and falls back.
//
//  Problem 2 - advertised commands the clone does not answer (verified on hardware)
//  ------------------------------------------------------------------------------
//  The clone's Read Local Supported Commands bitmap advertises Read/Write
//  Synchronous Flow Control Enable (octet 10, bits 3/4), but:
//    * Write (0x0C2F) was never answered in a BTstack capture (155 s);
//    * after Read (0x0C2E) the controller answered no further command, not even
//      HCI Reset; USB re-enumeration and USB suspend/resume did not recover it.
//  bluetoothd sends any command the controller advertises, so it would send
//  0x0C2F in its configuration chain.  (Linux never sends 0x0C2F to this
//  controller: hci_sync.c requires the driver opt-in quirk
//  HCI_QUIRK_SYNC_FLOWCTL_SUPPORTED, which btusb does not set.)
//
//  Problem 3 - events that fill whole packets stall (verified on hardware)
//  -----------------------------------------------------------------------
//  bluetoothd reads HCI events from the interrupt-IN endpoint 272 bytes at a
//  time (max packet size 16 rounded up past 256).  Such a read completes only
//  on a short or zero-length packet, and the clone sends no zero-length packet
//  after an event that exactly fills its packets (e.g. the 16-byte Read Local
//  Extended Features reply), so that event waits for the next one while
//  bluetoothd's command times out.  Linux btusb reads one packet at a time.
//
//  Problem 4 - Set Controller To Host Flow Control (verified on hardware)
//  -----------------------------------------------------------------------
//  The clone advertises 0x0C31 but never answers it, and answers no further
//  command until it is replugged.  bluetoothd sends it in its init chain.
//  Linux never sends 0x0C31.
//
//  Write Num Broadcast Retransmissions (0x0C2A) also wedges this clone.
//  Both configuration and parameter restore continue on sender status 0x274.
//
//  Problem 5 - LE initiation after a cancel (verified on hardware)
//  ---------------------------------------------------------------
//  After any successful LE Create Connection Cancel (0x200E) the clone
//  refuses LE Create Connection and LE Set Scan Enable with Command
//  Disallowed until HCI Reset. bluetoothd cancels a pending auto-connection
//  when its six-second fast connection scan timer changes the scan timing,
//  reissues it, gets 11 refusals and restarts with reason 654.
//
//  Fix
//  ---
//  In memory, when the containing code page of /usr/sbin/bluetoothd is
//  validated by the kernel (cs_validate_page - the mechanism BlueToolFixup and
//  RestrictEvents use), apply:
//    * hci-bmrequesttype : the immediate 0x21 -> 0x20 in the bm3_usb HCI
//                          command send routine (1 byte).
//    * gate-0c2f-chain,  : the two call sites that send Write Synchronous Flow
//      gate-0c2f-setter    Control Enable: "call send_hci_command" becomes
//                          "mov eax, 0x274", the exact status bluetoothd's own
//                          sender returns when the controller does NOT advertise
//                          a command.  bluetoothd then takes its existing
//                          "command not supported by this controller" path and
//                          continues; nothing is sent to the controller and no
//                          HCI event is fabricated.
//    * event-read-size   : the event read size computation becomes NOPs, so
//                          every interrupt-IN read is one max-size packet.
//                          bluetoothd's own reassembler joins longer events.
//    * gate-0c31-init    : the 0x0C31 init step does not send the command; it
//                          calls its own completion callback with the status
//                          that callback already treats as "HostFlowControl
//                          unsupported (ignoring)", which advances the init
//                          chain as for a controller that rejects 0x0C31.
//                          (A 0x274 gate would abort the chain here.)
//    * gate-0c63-capability: the native init step attempts Page 2 on
//      HCI 0x0C even when unsupported. Missing bit 22:2 now takes an
//      existing advance path. Advertised commands still reach the sender.
//    * le-keep-reduce,   : the two calls of the cancel routine in the scan
//      le-keep-scan-params timing update become NOPs. The pending connection
//                          keeps its running parameters until it completes.
//                          Other cancel callers are unchanged.
//  scan-idle-712           Release a failed scan start to Idle after
//                          Apple's stopped callback reports 712.
//  Nothing on disk is modified; removing the boot argument or the kext reverts
//  the plugin changes on the next boot.
//
//  Safety rules implemented here
//  -----------------------------
//  * Opt-in only: does nothing unless boot-arg -btlfxcsrusb is present.
//    -csrusbnogate keeps only the transport fixes; -csrusbnolekeep disables
//    both LE groups. -csrusbnoscanidle disables just the scan recovery.
//    -csrusboff disables the plugin
//    entirely (Lilu standard).
//  * Only Darwin 24 (macOS 15 Sequoia) (Lilu min/max kernel).
//  * Every patch is pinned to its verified location: the exact fat-file page
//    and in-page offset inside /usr/sbin/bluetoothd from macOS 15.8.4 (24H326).
//    The complete verified instruction context must be present there, must not
//    occur a second time in the page, and the page must belong to
//    /usr/sbin/bluetoothd. Require the exact kernel version, a successful
//    executable validation, and the signed page digest after accounting for
//    known in-memory edits. A missing context or validation is ignored.
//  * Only the bytes listed as "edit" are written (1 to 25 bytes per site).
//  * -csrusbnogate disables the HCI command gates (0x0C2F, 0x0C31, 0x0C2A, 0x0C63)
//    and the LE pending-connection sites, and keeps the transport fixes
//    (bmRequestType, event read size).
//

// Include the SDK declarations before Lilu redeclares version_major/minor.
#include <libkern/version.h>
#include <Headers/plugin_start.hpp>
#include <Headers/kern_api.hpp>
#include <Headers/kern_patcher.hpp>
#include <Headers/kern_util.hpp>
#include <Headers/kern_version.hpp>

#include <IOKit/IOService.h>
#include <kern/thread_call.h>
#include <libkern/OSAtomic.h>
#include <sys/vnode.h>

#include "PageIdentity.hpp"

#define MODULE_SHORT "csrusb"

#pragma mark - IOService (registry presence and status properties)

class EXPORT CSRUSBFixup : public IOService {
	OSDeclareDefaultStructors(CSRUSBFixup)
public:
	IOService *probe(IOService *provider, SInt32 *score) override;
	bool start(IOService *provider) override;
};

OSDefineMetaClassAndStructors(CSRUSBFixup, IOService)

static CSRUSBFixup *gSelf {nullptr};

#pragma mark - Verified patch sites

// The site table and the page decision logic live in PatchSites.hpp so the
// same code is exercised by tools/test_patch_sites.cpp against the real binary.
using namespace csrusb;
static_assert(PAGE_SIZE == kCsPageSize, "cs_validate_page page size");

#pragma mark - State

struct SiteState {
	bool active;
	volatile SInt32 patched;
	volatile SInt32 already;
	volatile SInt32 refused;
	volatile SInt32 foreign;
};

static SiteState gState[kSiteCount] {};
static bool gKernelMatches {false};
static bool gEnabled {false};
static bool gGatesEnabled {false};
static bool gLeKeepEnabled {false};
static bool gScanIdleEnabled {false};
static bool gRouted {false};
static mach_vm_address_t orgCsValidatePage {};
static volatile SInt32 gLogBudget {48};
static thread_call_t gStatusCall {nullptr};

static void publishStatus(thread_call_param_t, thread_call_param_t) {
	auto self = gSelf;
	if (!self)
		return;
	self->setProperty("csrusb-kernel-match", gKernelMatches);
	self->setProperty("csrusb-enabled", gEnabled);
	self->setProperty("csrusb-gates-enabled", gGatesEnabled);
	self->setProperty("csrusb-lekeep-enabled", gLeKeepEnabled);
	self->setProperty("csrusb-scanidle-enabled", gScanIdleEnabled);
	self->setProperty("csrusb-routed", gRouted);
	char key[64];
	for (size_t i = 0; i < kSiteCount; i++) {
		snprintf(key, sizeof(key), "csrusb-%s-active", kSites[i].id);
		self->setProperty(key, gState[i].active);
		snprintf(key, sizeof(key), "csrusb-%s-patched", kSites[i].id);
		self->setProperty(key, static_cast<unsigned long long>(gState[i].patched), 32);
		snprintf(key, sizeof(key), "csrusb-%s-already", kSites[i].id);
		self->setProperty(key, static_cast<unsigned long long>(gState[i].already), 32);
		snprintf(key, sizeof(key), "csrusb-%s-refused", kSites[i].id);
		self->setProperty(key, static_cast<unsigned long long>(gState[i].refused), 32);
		snprintf(key, sizeof(key), "csrusb-%s-foreign", kSites[i].id);
		self->setProperty(key, static_cast<unsigned long long>(gState[i].foreign), 32);
	}
}

static inline void requestStatusPublish() {
	if (gStatusCall)
		thread_call_enter(gStatusCall);
}

static inline bool takeLogBudget() {
	return OSDecrementAtomic(&gLogBudget) > 0;
}

#pragma mark - Page patching

// Separate, non-inlined helper so the 1 KiB path buffer is only on the stack
// for the rare pages that already matched a verified context.
static __attribute__((noinline)) bool isBluetoothd(vnode_t vp) {
	if (!vp)
		return false;
	char path[PATH_MAX];
	int len = PATH_MAX;
	if (vn_getpath(vp, path, &len) != 0)
		return false;
	return strcmp(path, "/usr/sbin/bluetoothd") == 0;
}

static __attribute__((noinline)) void handleSitePage(size_t idx, vnode_t vp, memory_object_offset_t pageOffset, uint8_t *page) {
	const PatchSite &s = kSites[idx];
	SiteState &st = gState[idx];
	const size_t where = inPage(s.fileOffset);
	const uint64_t editFileOffset = pageOffset + where + s.editOffset;

	Decision d = decide(s, pageOffset, page);
	// Another file with a page at this offset (the common case) or another
	// build: leave it alone silently.
	if (d == Decision::NotThisPage || d == Decision::NoContext)
		return;

	if (!isBluetoothd(vp)) {
		OSIncrementAtomic(&st.foreign);
		if (takeLogBudget())
			SYSLOG(MODULE_SHORT, "%s: verified context found outside /usr/sbin/bluetoothd (file offset 0x%llx) - ignored", s.id, editFileOffset);
		requestStatusPublish();
		return;
	}

	if ((d == Decision::Apply || d == Decision::AlreadyApplied) &&
		(!pageMatches(pageOffset, page) ||
		 (s.fileOffset == 0xd3ae7 && memcmp(page + 0x8c4, kEditUsbOpen, sizeof(kEditUsbOpen))))) {
		OSIncrementAtomic(&st.refused);
		if (takeLogBudget())
			SYSLOG(MODULE_SHORT, "%s: unexpected page digest at 0x%llx - leaving page untouched", s.id, pageOffset);
		requestStatusPublish();
		return;
	}

	switch (d) {
		case Decision::Duplicate:
			OSIncrementAtomic(&st.refused);
			if (takeLogBudget())
				SYSLOG(MODULE_SHORT, "%s: context occurs more than once in bluetoothd page 0x%llx - refusing to patch", s.id, pageOffset);
			break;
		case Decision::AlreadyApplied:
			OSIncrementAtomic(&st.already);
			if (takeLogBudget())
				SYSLOG(MODULE_SHORT, "%s: already applied at file offset 0x%llx", s.id, editFileOffset);
			break;
		case Decision::Unexpected:
			OSIncrementAtomic(&st.refused);
			if (takeLogBudget())
				SYSLOG(MODULE_SHORT, "%s: unexpected bytes at file offset 0x%llx - refusing to patch", s.id, editFileOffset);
			break;
		case Decision::Apply: {
			// Write exactly the edit window of exactly this context. Lilu's writer
			// handles kernel write protection (same call BlueToolFixup and
			// RestrictEvents use from their cs_validate_page hooks).
			uint8_t replace[kMaxContext], replaceMask[kMaxContext];
			uint8_t *ctx = page + where;
			bool ok = buildReplacement(s, replace, replaceMask) &&
				KernelPatcher::findAndReplaceWithMask(ctx, s.size, s.context, s.size, nullptr, 0,
					replace, s.size, replaceMask, s.size, 1, 0) &&
				memcmp(ctx + s.editOffset, s.edit, s.editSize) == 0;
			if (ok) {
				OSIncrementAtomic(&st.patched);
				if (takeLogBudget())
					SYSLOG(MODULE_SHORT, "%s: applied (%s) at file offset 0x%llx", s.id, s.what, editFileOffset);
			} else {
				OSIncrementAtomic(&st.refused);
				if (takeLogBudget())
					SYSLOG(MODULE_SHORT, "%s: write failed at file offset 0x%llx", s.id, editFileOffset);
			}
			break;
		}
		default:
			break;
	}
	requestStatusPublish();
}

static void patchedCsValidatePage(vnode_t vp, memory_object_t pager, memory_object_offset_t page_offset, const void *data, int *validated_p, int *tainted_p, int *nx_p) {
	FunctionCast(patchedCsValidatePage, orgCsValidatePage)(vp, pager, page_offset, data, validated_p, tainted_p, nx_p);
	if (UNLIKELY(data == nullptr || !validationPassed(validated_p, tainted_p, nx_p)))
		return;

	// Hot path: one integer comparison per site. Only pages at a verified file
	// offset are looked at; the content and the path are checked after that.
	for (size_t i = 0; i < kSiteCount; i++) {
		if (UNLIKELY(page_offset == pageBase(kSites[i].fileOffset)) && gState[i].active)
			handleSitePage(i, vp, page_offset, static_cast<uint8_t *>(const_cast<void *>(data)));
	}
}

#pragma mark - Plugin start

static void pluginStart() {
	gKernelMatches = kernelMatches(::version);
	const bool requested = checkKernelArgument("-btlfxcsrusb");
	if (requested && !gKernelMatches) {
		SYSLOG(MODULE_SHORT, "kernel build differs from the verified 24H326 kernel - inactive");
		return;
	}
	gEnabled = requested;
	gGatesEnabled = gEnabled && !checkKernelArgument("-csrusbnogate");
	gLeKeepEnabled = gGatesEnabled && !checkKernelArgument("-csrusbnolekeep");
	gScanIdleEnabled = gLeKeepEnabled && !checkKernelArgument("-csrusbnoscanidle");
	SYSLOG(MODULE_SHORT, "CSRUSBFixup %s, kernel %d.%d, %s%s%s", xStringify(MODULE_VERSION),
		   static_cast<int>(getKernelVersion()), static_cast<int>(getKernelMinorVersion()),
		   gEnabled ? "enabled by -btlfxcsrusb" : "inactive (add -btlfxcsrusb to enable)",
		   gEnabled ? (gGatesEnabled ? ", HCI command gates on" : ", HCI command gates off (-csrusbnogate)") : "",
		   gGatesEnabled ? (gLeKeepEnabled ? ", LE pending connections kept" : ", LE pending-connection sites off (-csrusbnolekeep)") : "");
	if (!gEnabled)
		return;

	for (size_t i = 0; i < kSiteCount; i++) {
		switch (kSites[i].group) {
			case Group::UsbStart:  gState[i].active = gScanIdleEnabled && !checkKernelArgument("-csrusbnostart"); break;
			case Group::Transport: gState[i].active = true; break;
			case Group::Gate:      gState[i].active = gGatesEnabled; break;
			case Group::LeKeep:    gState[i].active = gLeKeepEnabled; break;
			case Group::ScanIdle:  gState[i].active = gScanIdleEnabled; break;
		}
	}

	gStatusCall = thread_call_allocate(publishStatus, nullptr);

	lilu.onPatcherLoadForce([](void *, KernelPatcher &patcher) {
		KernelPatcher::RouteRequest csRoute("_cs_validate_page", patchedCsValidatePage, orgCsValidatePage);
		gRouted = patcher.routeMultipleLong(KernelPatcher::KernelID, &csRoute, 1);
		if (gRouted)
			SYSLOG(MODULE_SHORT, "routed _cs_validate_page; waiting for /usr/sbin/bluetoothd pages");
		else
			SYSLOG(MODULE_SHORT, "failed to route _cs_validate_page - patches NOT active");
		requestStatusPublish();
	});
}

#pragma mark - IOService

IOService *CSRUSBFixup::probe(IOService *provider, SInt32 *score) {
	return ADDPR(startSuccess) ? IOService::probe(provider, score) : nullptr;
}

bool CSRUSBFixup::start(IOService *provider) {
	if (!IOService::start(provider)) {
		SYSLOG(MODULE_SHORT, "failed to start the parent");
		return false;
	}
	setProperty("VersionInfo", kextVersion);
	setProperty("csrusb-verified-build", "macOS 15.8.4 (24H326) /usr/sbin/bluetoothd x86_64");
	gSelf = this;
	publishStatus(nullptr, nullptr);
	registerService();
	return true;
}

#pragma mark - Lilu configuration

static const char *bootargOff[] {
	"-csrusboff"
};

static const char *bootargDebug[] {
	"-csrusbdbg"
};

static const char *bootargBeta[] {
	"-csrusbbeta"
};

PluginConfiguration ADDPR(config) {
	xStringify(PRODUCT_NAME),
	parseModuleVersion(xStringify(MODULE_VERSION)),
	LiluAPI::AllowNormal,
	bootargOff,
	arrsize(bootargOff),
	bootargDebug,
	arrsize(bootargDebug),
	bootargBeta,
	arrsize(bootargBeta),
	KernelVersion::Sequoia,
	KernelVersion::Sequoia,
	pluginStart
};
