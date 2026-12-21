// Runtime checks for the tested 24H326 x86_64 kernel and bluetoothd pages.
// Kernel code uses the exported libkern SHA-256 routines. The offline harness
// uses CommonCrypto with the same byte ranges. No allocation or page copy.
#ifndef CSRUSBFIXUP_PAGEIDENTITY_HPP
#define CSRUSBFIXUP_PAGEIDENTITY_HPP

#include "PatchSites.hpp"
#ifdef KERNEL
#include <libkern/crypto/sha2.h>
#else
#include <CommonCrypto/CommonDigest.h>
#endif

namespace csrusb {

static constexpr char kKernelVersion[] =
	"Darwin Kernel Version 24.6.0: Fri Nov 20 15:31:39 PST 2026; root:xnu-11417.140.69.714.21~3/RELEASE_X86_64";

static inline bool kernelMatches(const char *running) {
	return running && strcmp(running, kKernelVersion) == 0;
}

// The x86_64 kernel's cs_validate_page sets each output to 0 or 0xF.
// Never change validation results. Only consider validated executable code.
static inline bool validationPassed(const int *valid, const int *tainted, const int *nx) {
	return valid && tainted && nx && *valid == 0xF && !*tainted && !*nx;
}

struct SignedPage {
	uint64_t offset;
	uint8_t digest[32];
};

// From the pinned x86_64 CodeDirectory. Rechecked by tools/verify_bundle.py.
static constexpr SignedPage kSignedPages[] = {
	{0xd1000, {
		0x9E, 0x23, 0xE9, 0xFE, 0x52, 0xE4, 0xDF, 0xCA, 0x31, 0x19, 0x01, 0x07, 0x68, 0xA2, 0x8C, 0x63,
		0x88, 0x99, 0x72, 0xE1, 0xC8, 0xD2, 0xBE, 0xF8, 0xB9, 0x31, 0x0C, 0xD3, 0x95, 0x6F, 0xEB, 0xBD,
	}},
	{0xd4000, {
		0x09, 0x8A, 0x1F, 0x1D, 0x71, 0xF7, 0xD1, 0x41, 0x82, 0xCC, 0x96, 0x2D, 0xC1, 0x83, 0xB5, 0x1B,
		0x2D, 0xCF, 0x31, 0x91, 0xEF, 0x29, 0x45, 0xC8, 0x77, 0x5F, 0x49, 0x8E, 0xC1, 0xC0, 0xAD, 0xE1,
	}},
	{0x13f000, {
		0xBD, 0xB9, 0x2A, 0x31, 0x8F, 0x61, 0x02, 0xE9, 0xF6, 0x2B, 0x31, 0xCC, 0x5A, 0x10, 0xA7, 0xCC,
		0x26, 0x79, 0x69, 0xF8, 0x0E, 0xA2, 0xA0, 0x83, 0xD0, 0x28, 0x2E, 0x48, 0xB1, 0xCC, 0x56, 0x76,
	}},
	{0x148000, {
		0x4C, 0xDD, 0xD6, 0xB5, 0x3C, 0xC7, 0xFF, 0xD6, 0x37, 0xC9, 0xF4, 0xAF, 0x3C, 0x61, 0xAC, 0xB3,
		0x01, 0x7D, 0xA7, 0x12, 0x60, 0x7E, 0x23, 0xB0, 0x49, 0xBD, 0xD9, 0x3E, 0xBD, 0x34, 0x0C, 0xC3,
	}},
	{0x149000, {
		0xE6, 0x21, 0xA9, 0xE5, 0xA9, 0x17, 0x83, 0x82, 0x03, 0x25, 0xFF, 0x2B, 0x9E, 0x21, 0xCD, 0xAA,
		0xCD, 0xA3, 0x79, 0xDF, 0x08, 0x50, 0x3D, 0x1B, 0x9D, 0xCF, 0x62, 0xA0, 0xC9, 0x69, 0x15, 0x3E,
	}},
	{0x162000, {
		0xAC, 0x80, 0xEE, 0xC9, 0xE4, 0x0C, 0x8C, 0xDC, 0x14, 0xAD, 0x13, 0x61, 0x68, 0x38, 0x43, 0xFE,
		0x93, 0x1A, 0x9F, 0x4F, 0x6A, 0x0C, 0xD8, 0xFB, 0xE8, 0xD0, 0x4E, 0xEF, 0xF1, 0x1E, 0xEC, 0x19,
	}},
};

struct PageHash {
#ifdef KERNEL
	SHA256_CTX ctx;
	void start() { SHA256_Init(&ctx); }
	void append(const uint8_t *data, size_t n) { SHA256_Update(&ctx, data, n); }
	void finish(uint8_t *out) { SHA256_Final(out, &ctx); }
#else
	CC_SHA256_CTX ctx;
	void start() { CC_SHA256_Init(&ctx); }
	void append(const uint8_t *data, size_t n) { CC_SHA256_Update(&ctx, data, static_cast<CC_LONG>(n)); }
	void finish(uint8_t *out) { CC_SHA256_Final(out, &ctx); }
#endif
};

static inline bool pageMatches(uint64_t offset, const uint8_t *page) {
	const SignedPage *signedPage = nullptr;
	for (const auto &p : kSignedPages)
		if (p.offset == offset) signedPage = &p;
	if (!page || !signedPage) return false;

	PageHash hash;
	hash.start();
	size_t cursor = 0;
	// BlueToolFixup's known VendorCheck may already be present. Feed the
	// signed byte only to the digest. The actual page is never reverted.
	if (offset == 0xd1000 && page[0x7FA] == 0xEB) {
		static const uint8_t original = 0x74;
		hash.append(page, 0x7FA);
		hash.append(&original, 1);
		cursor = 0x7FB;
	}
	// Sites need not be listed in address order. Only admit a complete,
	// known replacement or the exact signed bytes for every edit window.
	for (;;) {
		const PatchSite *next = nullptr;
		size_t pos = kCsPageSize;
		for (const auto &s : kSites) {
			if (pageBase(s.fileOffset) != offset) continue;
			size_t start = inPage(s.fileOffset) + s.editOffset;
			if (start >= cursor && start < pos) { next = &s; pos = start; }
		}
		if (!next) break;
		if (pos > cursor) hash.append(page + cursor, pos - cursor);
		const uint8_t *original = next->context + next->editOffset;
		if (memcmp(page + pos, original, next->editSize) != 0 &&
			memcmp(page + pos, next->edit, next->editSize) != 0)
			return false;
		hash.append(original, next->editSize);
		cursor = pos + next->editSize;
	}
	if (cursor < kCsPageSize) hash.append(page + cursor, kCsPageSize - cursor);
	uint8_t digest[32];
	hash.finish(digest);
	return memcmp(digest, signedPage->digest, sizeof(digest)) == 0;
}

} // namespace csrusb
#endif
