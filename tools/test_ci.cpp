// Test the real match decisions and compare the Release executable with
// the compiled catalog. This suite never reads a macOS daemon image.
#include "PageIdentity.hpp"
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <set>
#include <string>
#include <vector>

using namespace csrusb;

int main(int argc, char **argv) {
    assert(argc == 2);
    std::ifstream input(argv[1], std::ios::binary);
    assert(input);
    std::vector<uint8_t> binary((std::istreambuf_iterator<char>(input)), {});
    auto contains = [&](const void *ptr, size_t count) {
        const auto *p = static_cast<const uint8_t *>(ptr);
        return std::search(binary.begin(), binary.end(), p, p + count) != binary.end();
    };
    assert(contains(kKernelVersion, sizeof(kKernelVersion)));
    assert(!kernelMatches("Darwin Kernel Version 24.6.0"));
    const int valid = 15, partial = 1, clear = 0;
    assert(validationPassed(&valid, &clear, &clear));
    assert(!validationPassed(&partial, &clear, &clear));
    assert(!validationPassed(&valid, &partial, &clear));
    assert(!validationPassed(&valid, &clear, &partial));
    std::set<uint64_t> pages, pins;
    std::set<std::string> names;
    for (const auto &p : kSignedPages) {
        assert(pins.insert(p.offset).second);
        assert(contains(p.digest, sizeof(p.digest)));
    }
    for (const auto &site : kSites) {
        assert(names.insert(site.id).second);
        assert(contains(site.id, strlen(site.id) + 1));
        assert(contains(site.context, site.size));
        assert(contains(site.edit, site.editSize));
        const auto base = pageBase(site.fileOffset);
        pages.insert(base);
        uint8_t page[kCsPageSize] = {};
        const size_t off = inPage(site.fileOffset);
        auto *ctx = page + off;
        memcpy(ctx, site.context, site.size);
        assert(!pageMatches(base, page)); // synthetic page must fail the full digest
        assert(decide(site, base + kCsPageSize, page) == Decision::NotThisPage);
        assert(decide(site, base, page) == Decision::Apply);
        uint8_t replace[kMaxContext], mask[kMaxContext];
        assert(buildReplacement(site, replace, mask));
        for (size_t i = 0; i < site.size; i++) {
            const bool changed = i >= site.editOffset && i < site.editOffset + site.editSize;
            assert(mask[i] == (changed ? 0xff : 0));
            if (mask[i]) ctx[i] = replace[i];
        }
        assert(decide(site, base, page) == Decision::AlreadyApplied);
        ctx[site.editOffset] ^= 1;
        if (!memcmp(ctx + site.editOffset, site.context + site.editOffset, site.editSize))
            ctx[site.editOffset] ^= 2;
        assert(decide(site, base, page) == Decision::Unexpected);
        ctx[0] ^= 1;
        assert(decide(site, base, page) == Decision::NoContext);
        memcpy(ctx, site.context, site.size);
        memcpy(page + (off >= site.size ? 0 : kCsPageSize - site.size), site.context, site.size);
        assert(decide(site, base, page) == Decision::Duplicate);
    }
    assert(names.size() == 13 && pins.size() == 9 && pins == pages);
    printf("Checked %zu sites on %zu pinned pages against the x86_64 kext\n", names.size(), pins.size());
}
