# SPDX-License-Identifier: GPL-2.0-only
"""Compare the original and patched zram page classifiers on 4 KiB pages."""
from pathlib import Path
import subprocess
import sys
import tempfile

from display_thermal import extract


HEADER = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#define PAGE_SIZE 4096
#define WORDS (PAGE_SIZE / sizeof(unsigned long))
_Static_assert(WORDS == 512, "test requires a 64-bit unsigned long");
"""

CASES = r"""
static unsigned long page[WORDS];
static unsigned int cases;

static void check(bool same)
{
    unsigned long saved[WORDS];
    unsigned long sentinel = ~page[0], a = sentinel, b = sentinel;
    unsigned long expected = same ? page[0] : sentinel;

    memcpy(saved, page, sizeof(page));
    assert(original(page, &a) == same && a == expected);
    assert(!memcmp(saved, page, sizeof(page)));
    assert(page_same_filled(page, &b) == same && b == expected);
    assert(!memcmp(saved, page, sizeof(page)));
    cases++;
}

int main(void)
{
    const unsigned long fills[] = { 0, ~0UL, 1UL << 63, 0x0123456789abcdefUL };
    unsigned long seed = 1;

    for (unsigned int f = 0; f < sizeof(fills) / sizeof(*fills); f++) {
        for (unsigned int i = 0; i < WORDS; i++)
            page[i] = fills[f];
        check(true);
        for (unsigned int i = 0; i < WORDS; i++) {
            for (unsigned int bit = 0; bit < 64; bit++) {
                page[i] ^= 1UL << bit;
                check(false);
                page[i] = fills[f];
            }
        }
    }
    for (unsigned int n = 0; n < 2048; n++) {
        for (unsigned int i = 0; i < WORDS; i++) {
            seed = seed * 6364136223846793005UL + 1;
            page[i] = seed;
        }
        if (n & 1)
            page[WORDS - 1] = page[0];
        check(false);
    }
    printf("zram page_same_filled passed %u cases\n", cases);
    return 0;
}
"""


def program(root):
    path = "drivers/block/zram/zram_drv.c"
    pattern = r"^static bool page_same_filled\(.*?^\}"
    before = subprocess.check_output(["git", "show", "HEAD:" + path], cwd=root, text=True)
    original = extract(before, pattern)
    candidate = extract((root / path).read_text(), pattern)
    if candidate == original:
        raise ValueError("zram patch missing from the build tree")
    return HEADER + original.replace("page_same_filled", "original", 1) + candidate + CASES


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        exe = Path(folder) / "zram-same"
        subprocess.run(["gcc", "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-no-pie", "-x", "c", "-", "-o", exe],
                       input=program(Path(sys.argv[1])), text=True, check=True)
        subprocess.run([exe], check=True)
