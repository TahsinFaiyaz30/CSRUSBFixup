//
// test_patch_sites.cpp - CSRUSBFixup offline test harness
//
// Runs the kext's real page-matching code (src/CSRUSBFixup/PatchSites.hpp)
// over every 4 KiB page of a file, exactly as the cs_validate_page hook would
// see them (page offset = file offset), and checks:
//   1. /usr/sbin/bluetoothd: each site decides Apply exactly once, on its
//      verified page; applying it yields AlreadyApplied on a second pass.
//   2. negative cases on the real pages: corrupted context -> NoContext,
//      unexpected edit bytes -> Unexpected, duplicated context -> Duplicate.
//   3. any other files given: no page may reach Apply/AlreadyApplied/
//      Duplicate/Unexpected (the kext would additionally reject them by path).
// Optionally writes the patched copy of the first file (--write-patched OUT)
// for disassembly.
//
// Build via scripts/test.sh, including tools/page2_fixture.S.
// Usage: build/test_patch_sites [--write-patched OUT] /usr/sbin/bluetoothd [other files...]
//
#include "PageIdentity.hpp"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>
#include <string>

using namespace csrusb;

static const char *name(Decision d) {
	switch (d) {
		case Decision::NotThisPage: return "NotThisPage";
		case Decision::NoContext: return "NoContext";
		case Decision::Duplicate: return "Duplicate";
		case Decision::AlreadyApplied: return "AlreadyApplied";
		case Decision::Unexpected: return "Unexpected";
		case Decision::Apply: return "Apply";
	}
	return "?";
}

static bool readFile(const char *path, std::vector<uint8_t> &out) {
	FILE *f = fopen(path, "rb");
	if (!f) return false;
	fseek(f, 0, SEEK_END);
	long n = ftell(f);
	fseek(f, 0, SEEK_SET);
	if (n < 0) { fclose(f); return false; }
	out.resize(static_cast<size_t>(n));
	bool ok = n == 0 || fread(out.data(), 1, out.size(), f) == out.size();
	fclose(f);
	return ok;
}

// User-space stand-in for KernelPatcher::findAndReplaceWithMask(ctx, size,
// context, size, nullptr, 0, replace, size, replaceMask, size, 1, 0).
static bool maskedWrite(uint8_t *ctx, const PatchSite &s, const uint8_t *replace, const uint8_t *replaceMask) {
	if (memcmp(ctx, s.context, s.size) != 0)
		return false;
	for (size_t i = 0; i < s.size; i++)
		ctx[i] = static_cast<uint8_t>((ctx[i] & ~replaceMask[i]) | (replace[i] & replaceMask[i]));
	return true;
}

static int failures = 0;
#define CHECK(cond, ...) do { if (!(cond)) { failures++; printf("  FAIL: " __VA_ARGS__); printf("\n"); } else { printf("  ok:   " __VA_ARGS__); printf("\n"); } } while (0)

// Independent assembly in the test executable, never in the kext.
extern "C" {
	int page2Fixture(uint16_t descriptor);
	const uint8_t *page2GuardStart();
	uint8_t page2Bitmap[64] {};
	void scanIdleFixture(void *);
	const uint8_t *scanIdleGuardStart();
}

static void testScanIdle(const std::vector<uint8_t> &image) {
	const auto guard = scanIdleGuardStart();
	const auto edit = kEditScanIdle;
	static_assert(sizeof(kEditScanIdle) == 51, "stay inside the stopped callback window");
	// Exclude only the two rel32 displacements to the fixture's local targets.
	CHECK(!memcmp(guard, edit, 23) && !memcmp(guard+27, edit+27, 17) &&
		  !memcmp(guard+48, edit+48, 3), "assembled scan decision and short exits match");
	auto destination = [&](size_t off) {
		int32_t rel;
		memcpy(&rel, edit+off, sizeof(rel));
		return 0x6b527c + static_cast<int>(off) + 4 + rel;
	};
	CHECK(destination(23) == 0x69cf30 && destination(44) == 0x6b5668 &&
		  0x6b527c + 16 + edit[15] == 0x6b52b4 && 0x6b527c + 32 + edit[31] == 0x6b52b4,
		  "Idle setter, Active tail and both original return targets");
	CHECK(!memcmp(image.data()+0x6b9253, "\x41\x81\xfe\xc8\x02\x00\x00\x0f\x85\x6f\x04\x00\x00", 13) &&
		  !memcmp(image.data()+0x6b92af, "\xe8\x56\x07\x00\x00\xe9\xef\x03\x00\x00", 10),
		  "original 712 discriminator and observer call/exit stay outside the edit");
	struct Observer {
		uint8_t prefix[0x7b0];
		uint32_t scan, observer, setters, transitions;
	} obj {};
	bool correct = true;
	for (uint32_t i = 0; i < 65540; ++i) {
		const uint32_t state = i < 65536 ? i : (i == 65536 ? 0x80000002U : UINT32_MAX - (i-65537));
		for (uint32_t obs = 0; obs < 5; ++obs) {
			obj.scan = state; obj.observer = obs; obj.setters = obj.transitions = 0;
			scanIdleFixture(&obj);
			const bool set = state == 2 || state == 4;
			correct &= obj.scan == (set ? 1U : state) && obj.setters == unsigned(set) &&
			           obj.transitions == unsigned(state == 4) &&
			           obj.observer == (state == 4 ? (obs == 1 ? 2U : 0U) : obs);
		}
	}
	CHECK(correct, "327700 scan/observer pairs, Starting goes Idle without dispatch, Stopping unchanged");
}

static void testPage2(const std::vector<uint8_t> &image) {
	// Compare everything except the test bitmap displacement. Check both
	// destinations independently, including the existing jz after the edit.
	const uint8_t *page2GuardBytes = page2GuardStart();
	int32_t relative = 0;
	memcpy(&relative, kEditEventMaskPage2 + 3, sizeof(relative));
	CHECK(0x144bc0 + relative == 0xa6a290, "Page 2 bitmap address agrees with sender");
	CHECK(!memcmp(page2GuardBytes, kEditEventMaskPage2, 3) &&
		  !memcmp(page2GuardBytes + 7, kEditEventMaskPage2 + 7, 18) &&
		  !memcmp(page2GuardBytes + 25, image.data() + 0x148bd2, 2),
		  "assembled guard matches the edit and the following branch apart from test data relocation");
	static const uint8_t tail[] = {
		0x48,0x8b,0x3d,0x1a,0xae,0x90,0x00,0x5b,0x41,0x5e,0x5d,0xe9,0xe5,0x70,0x0d,0x00
	};
	CHECK(!memcmp(image.data()+0x148b77, tail, sizeof(tail)) &&
		  !memcmp(image.data()+0x148a73, image.data()+0x148ba4, 7),
		  "advance tail and saved registers match the existing frame");
	CHECK(image.size() > 0xa47360 + 0x86*24 &&
		  !memcmp(image.data()+0xa47360+0x7e*24+2, "\x63\x0c\x04\x16", 4) &&
		  !memcmp(image.data()+0xa47360+0x85*24+2, "\x84\x0c\x80\x2d", 4),
		  "Page 2 and optional setup descriptor masks match this build");
	bool all = true;
	for (unsigned i = 0; i < 256; ++i) {
		for (unsigned j = 0; j < 256; ++j) {
			page2Bitmap[22] = static_cast<uint8_t>(i);
			page2Bitmap[45] = static_cast<uint8_t>(j);
			const int want = !(i & 4) ? 0 : ((j & 128) ? 2 : 1);
			if (page2Fixture(0x2d80) != want) all = false;
		}
	}
	CHECK(all, "all 65536 Page 2 and optional setup byte pairs choose the expected continuation");
	for (size_t i=0; i<sizeof(page2Bitmap); ++i) page2Bitmap[i] = static_cast<uint8_t>(i*23+7);
	page2Bitmap[22] |= 4;
	bool bounds = true;
	for (unsigned desc=0; desc<=0xffff; ++desc) {
		const bool setup = desc<=0x3fff && (page2Bitmap[desc >> 8] & desc);
		if (page2Fixture(static_cast<uint16_t>(desc)) != (setup ? 2 : 1)) bounds = false;
	}
	CHECK(bounds, "all 65536 descriptors preserve setup semantics when Page 2 is advertised");
}

// Exercise every mixture of original and known edits on each target page.
// Every valid mixture must still reject a change outside the edit windows.
static void testCachedPages(const std::vector<uint8_t> &image) {
	for (const auto &p : kSignedPages) {
		std::vector<const PatchSite *> sites;
		for (const auto &s : kSites)
			if (pageBase(s.fileOffset) == p.offset) sites.push_back(&s);
		bool ok = !sites.empty();
		const bool vendor = p.offset == 0xd1000;
		const size_t n = size_t(1) << (sites.size() + (vendor ? 1 : 0));
		for (size_t subset = 0; subset < n; ++subset) {
			uint8_t page[kCsPageSize];
			memcpy(page, image.data() + p.offset, sizeof(page));
			if (vendor) page[0x7fa] = (subset & (n / 2)) ? 0xeb : 0x74;
			for (size_t i = 0; i < sites.size(); ++i) {
				const auto &s = *sites[i];
				if ((subset >> i) & 1)
					memcpy(page + inPage(s.fileOffset) + s.editOffset, s.edit, s.editSize);
			}
			if (p.offset == 0xd3000 && subset == 2) {
				ok &= !pageMatches(p.offset, page); // caller without helper
				continue;
			}
			ok &= pageMatches(p.offset, page);
			for (size_t i = 0; i < sites.size(); ++i)
				ok &= decide(*sites[i], p.offset, page) ==
					  (((subset >> i) & 1) ? Decision::AlreadyApplied : Decision::Apply);
			page[kCsPageSize-1] ^= 1;
			ok &= !pageMatches(p.offset, page);
		}
		CHECK(ok, "%zu cached edit combinations and corresponding unknown mutations at 0x%llx",
			  n, (unsigned long long)p.offset);
	}
}

// Copies one page (zero-padded at EOF), as the kernel would hand it over.
static void pageAt(const std::vector<uint8_t> &file, uint64_t off, uint8_t (&page)[kCsPageSize]) {
	memset(page, 0, sizeof(page));
	size_t n = file.size() - off < kCsPageSize ? file.size() - off : kCsPageSize;
	memcpy(page, file.data() + off, n);
}

int main(int argc, char **argv) {
	if (argc == 2 && !strcmp(argv[1], "--catalog")) {
		for (const auto &site : kSites) {
			printf("%s %llu %zu %zu ", site.id, (unsigned long long)site.fileOffset, site.size, site.editOffset);
			for (size_t i=0; i<site.editSize; ++i) printf("%02x", site.context[site.editOffset+i]);
			putchar(' ');
			for (size_t i=0; i<site.editSize; ++i) printf("%02x", site.edit[i]);
			putchar('\n');
		}
		return 0;
	}
	const char *writePatched = nullptr;
	std::vector<const char *> files;
	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--write-patched") && i + 1 < argc) writePatched = argv[++i];
		else files.push_back(argv[i]);
	}
	if (files.empty()) files.push_back("/usr/sbin/bluetoothd");

	// ---- 1. the target binary ----
	std::vector<uint8_t> bin;
	if (!readFile(files[0], bin)) { printf("cannot read %s\n", files[0]); return 2; }
	printf("== %s (%zu bytes, %zu pages)\n", files[0], bin.size(), (bin.size() + kCsPageSize - 1) / kCsPageSize);

	// A test run on 0.3.4 may see the previous complete helper. Require
	// that exact copy and validate the entire page with the new fixture
	// in private memory. The kext itself rejects the old helper.
	static_assert(sizeof(kEditUsbOpen) == 114, "USB helper changed");
	uint8_t prior[sizeof(kEditUsbOpen)];
	memcpy(prior, kEditUsbOpen, sizeof(prior));
	memcpy(prior + 89, "\x20\x4e\x00\x00", 4);
	if (bin.size() >= 0xd4000 && !memcmp(bin.data()+0xd38c4, prior, sizeof(prior))) {
		uint8_t page[kCsPageSize];
		pageAt(bin, 0xd3000, page);
		memcpy(page+0x8c4, kEditUsbOpen, sizeof(prior));
		if (!pageMatches(0xd3000, page)) return 1;
		memcpy(bin.data()+0xd38c4, kEditUsbOpen, sizeof(prior));
		printf("   verified prior 0.3.4 USB helper in private test copy\n");
	}

	const int valid = 15, clear = 0, partial = 1;
	CHECK(validationPassed(&valid, &clear, &clear), "validated code eligible");
	CHECK(!validationPassed(&clear, &clear, &clear) && !validationPassed(&partial, &clear, &clear),
		  "unvalidated and partially validated pages rejected");
	CHECK(!validationPassed(&valid, &valid, &clear) && !validationPassed(&valid, &clear, &valid),
		  "tainted and non-executable pages rejected");
	CHECK(!validationPassed(nullptr, &clear, &clear) && !validationPassed(&valid, nullptr, &clear) &&
		  !validationPassed(&valid, &clear, nullptr), "missing validation outputs rejected");
	CHECK(kernelMatches(kKernelVersion) && !kernelMatches("Darwin Kernel Version 24.6.0") &&
		  !kernelMatches(nullptr), "exact kernel version required");
	for (const auto &p : kSignedPages) {
		if (p.offset + kCsPageSize > bin.size()) { printf("truncated target\n"); return 2; }
		uint8_t page[kCsPageSize];
		pageAt(bin, p.offset, page);
		CHECK(pageMatches(p.offset, page), "full signed page matches at 0x%llx", (unsigned long long)p.offset);
		page[0] ^= 1;
		CHECK(!pageMatches(p.offset, page), "change outside context rejected");
		if (p.offset == 0xd1000) {
			page[0] ^= 1;
			page[0x7FA] = 0x74;
			CHECK(pageMatches(p.offset, page), "unmodified VendorCheck accepted");
			page[0x7FA] = 0xEB;
			CHECK(pageMatches(p.offset, page), "known BlueToolFixup VendorCheck accepted");
			page[0x7FA] = 0x90;
			CHECK(!pageMatches(p.offset, page), "other VendorCheck byte rejected");
		}
	}

	// The page cache on a trial boot can contain the already installed
	// edit. Only normalize our private buffer after validating the entire
	// page. Unexpected bytes still fail the run.
	if (failures) return 1;
	for (const auto &site : kSites) {
		uint8_t *ctx = bin.data() + site.fileOffset;
		if (decide(site, pageBase(site.fileOffset), bin.data()+pageBase(site.fileOffset)) == Decision::AlreadyApplied) {
			printf("   cached trial edit, testing from signed bytes: %s\n", site.id);
			memcpy(ctx+site.editOffset, site.context+site.editOffset, site.editSize);
		}
	}
	// Test both timing values even when the live page was evicted.
	{
		uint8_t fixture[kCsPageSize];
		pageAt(bin, 0xd3000, fixture);
		memcpy(fixture+0xb0d, kEditUsbStart, sizeof(kEditUsbStart));
		memcpy(fixture+0x8c4, prior, sizeof(prior));
		CHECK(!pageMatches(0xd3000, fixture), "runtime rejects cached 0.3.4");
		fixture[0x8c4+89] = 0x40;
		CHECK(!pageMatches(0xd3000, fixture), "runtime rejects torn USB timing");
		memcpy(fixture+0x8c4, kEditUsbOpen, sizeof(kEditUsbOpen));
		CHECK(pageMatches(0xd3000, fixture), "runtime recognizes complete 200 ms helper");
	}
	testCachedPages(bin);
	testPage2(bin);
	testScanIdle(bin);
	std::vector<uint8_t> patched = bin;
	for (size_t si = 0; si < kSiteCount; si++) {
		const PatchSite &s = kSites[si];
		size_t apply = 0, other = 0;
		uint64_t applyPage = 0;
		for (uint64_t off = 0; off < bin.size(); off += kCsPageSize) {
			uint8_t page[kCsPageSize];
			pageAt(bin, off, page);
			Decision d = decide(s, off, page);
			if (d == Decision::Apply) { apply++; applyPage = off; }
			else if (d != Decision::NotThisPage && d != Decision::NoContext) {
				other++;
				printf("  page 0x%llx -> %s\n", (unsigned long long)off, name(d));
			}
		}
		printf("-- site %-18s fileOffset 0x%llx editOffset +%zu editSize %zu\n", s.id, (unsigned long long)s.fileOffset, s.editOffset, s.editSize);
		CHECK(apply == 1 && applyPage == pageBase(s.fileOffset), "decides Apply exactly once, on page 0x%llx (got %zu, page 0x%llx)",
			  (unsigned long long)pageBase(s.fileOffset), apply, (unsigned long long)applyPage);
		CHECK(other == 0, "no page decides Duplicate/Unexpected/AlreadyApplied (got %zu)", other);

		// Apply to the page exactly like the kext, then re-decide.
		uint8_t page[kCsPageSize];
		pageAt(patched, pageBase(s.fileOffset), page);
		uint8_t replace[kMaxContext], replaceMask[kMaxContext];
		uint8_t *ctx = page + inPage(s.fileOffset);
		bool ok = pageMatches(pageBase(s.fileOffset), page) && buildReplacement(s, replace, replaceMask) && maskedWrite(ctx, s, replace, replaceMask) &&
				  memcmp(ctx + s.editOffset, s.edit, s.editSize) == 0;
		CHECK(ok, "edit written");
		size_t changed = 0;
		for (size_t i = 0; i < kCsPageSize; i++) {
			uint64_t fo = pageBase(s.fileOffset) + i;
			if (fo < patched.size() && page[i] != patched[fo]) changed++;
		}
		size_t expectChanged = 0;
		for (size_t i = 0; i < s.editSize; i++) expectChanged += s.edit[i] != s.context[s.editOffset + i];
		CHECK(changed == expectChanged, "only the edit bytes changed in the page (%zu byte(s) changed, expected %zu)", changed, expectChanged);
		CHECK(decide(s, pageBase(s.fileOffset), page) == Decision::AlreadyApplied, "second pass decides AlreadyApplied");
		memcpy(patched.data() + pageBase(s.fileOffset), page,
			   bin.size() - pageBase(s.fileOffset) < kCsPageSize ? bin.size() - pageBase(s.fileOffset) : kCsPageSize);

		// ---- 2. negative cases on the real page ----
		uint8_t neg[kCsPageSize];
		size_t where = inPage(s.fileOffset);
		size_t flip = s.editOffset == 0 ? s.size - 1 : 0; // a context byte outside the edit window
		pageAt(bin, pageBase(s.fileOffset), neg);
		neg[where + flip] ^= 0x01;
		CHECK(decide(s, pageBase(s.fileOffset), neg) == Decision::NoContext, "corrupted context byte -> NoContext (refuse silently)");

		pageAt(bin, pageBase(s.fileOffset), neg);
		neg[where + s.editOffset] ^= 0x40;
		CHECK(!pageMatches(pageBase(s.fileOffset), neg) && decide(s, pageBase(s.fileOffset), neg) == Decision::Unexpected, "unexpected edit-window bytes -> Unexpected (refuse)");

		pageAt(bin, pageBase(s.fileOffset), neg);
		size_t dupAt = where >= s.size + 8 ? 0 : where + s.size + 8;
		memcpy(neg + dupAt, s.context, s.size);
		CHECK(decide(s, pageBase(s.fileOffset), neg) == Decision::Duplicate, "context duplicated in page -> Duplicate (refuse)");

		CHECK(decide(s, pageBase(s.fileOffset) + kCsPageSize, page) == Decision::NotThisPage, "same bytes at another page offset -> NotThisPage");
	}

	// All edits must coexist, including multiple commands on the same page.
	for (const auto &site : kSites) {
		uint8_t page[kCsPageSize];
		pageAt(patched, pageBase(site.fileOffset), page);
		CHECK(pageMatches(pageBase(site.fileOffset), page) && decide(site, pageBase(site.fileOffset), page) == Decision::AlreadyApplied,
			  "%s still matches after every edit", site.id);
	}

	if (writePatched) {
		FILE *f = fopen(writePatched, "wb");
		bool wrote = f && fwrite(patched.data(), 1, patched.size(), f) == patched.size();
		if (f) fclose(f);
		if (wrote) printf("wrote patched copy to %s\n", writePatched);
		else { printf("cannot write %s\n", writePatched); failures++; }
	}

	// ---- 3. other files: nothing may get past NoContext ----
	size_t scanned = 0, flagged = 0;
	for (size_t fi = 1; fi < files.size(); fi++) {
		std::vector<uint8_t> other;
		if (!readFile(files[fi], other)) continue;
		scanned++;
		for (size_t si = 0; si < kSiteCount; si++) {
			uint64_t off = pageBase(kSites[si].fileOffset);
			if (off >= other.size()) continue;
			uint8_t page[kCsPageSize];
			pageAt(other, off, page);
			Decision d = decide(kSites[si], off, page);
			if (d != Decision::NotThisPage && d != Decision::NoContext) {
				flagged++;
				printf("  %s: site %s -> %s\n", files[fi], kSites[si].id, name(d));
			}
		}
	}
	if (files.size() > 1)
		CHECK(flagged == 0, "%zu other file(s) scanned, none reaches a patch decision (flagged %zu)", scanned, flagged);

	printf("%s: %d failure(s)\n", failures ? "FAILED" : "PASSED", failures);
	return failures ? 1 : 0;
}
