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
// Build: clang++ -std=c++14 -Wall -Wextra -O1 -I src/CSRUSBFixup \
//            -o build/test_patch_sites tools/test_patch_sites.cpp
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

// Copies one page (zero-padded at EOF), as the kernel would hand it over.
static void pageAt(const std::vector<uint8_t> &file, uint64_t off, uint8_t (&page)[kCsPageSize]) {
	memset(page, 0, sizeof(page));
	size_t n = file.size() - off < kCsPageSize ? file.size() - off : kCsPageSize;
	memcpy(page, file.data() + off, n);
}

int main(int argc, char **argv) {
	if (argc == 2 && !strcmp(argv[1], "--catalog")) {
		for (const auto &site : kSites)
			printf("%s %llu %zu\n", site.id, (unsigned long long)site.fileOffset, site.size);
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
