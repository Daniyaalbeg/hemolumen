// SPDX-License-Identifier: CDDL-1.0
//
// Copyright 2019-2025 LibRaw LLC (info@libraw.org)
// Modifications copyright (C) 2026 Daniyaal Beg
//
// LibRaw uses code from dcraw.c -- Dave Coffin's raw photo decoder,
// dcraw.c is copyright 1997-2018 by Dave Coffin, dcoffin a cybercom o net.
// LibRaw do not use RESTRICTED code from dcraw.c
//
// This follows part of LibRaw::crop_masked_pixels, in src/utils/utils_dcraw.cpp of LibRaw 0.22.0, which
// is offered under LGPL 2.1 or CDDL 1.0. It is used and shared here under the Common Development and
// Distribution License (CDDL) 1.0, in LICENSES/CDDL-1.0.txt.

// Where a Canon sensor is covered, so that black can be measured there: the strips left of the picture
// (columns 18 to 14) and right of it (16 to 19). Some models leak light into the cells beside the
// picture or at the outer edge, so LibRaw lists how far to stay away from both. Returns 0 for a layout
// not handled here.
static int masked_border(const libraw_image_sizes_t *s, int32_t *i) {
    const int (*m)[4] = s->mask;
    if (m[0][3] > 0 || m[1][1] < 0 || m[1][3] > 0 || m[2][3] || m[3][3]) return 0;
    i[18] = 2 + m[1][1]; i[14] = s->left_margin - 2 + m[0][3];
    i[16] = s->left_margin + s->width + 2 + m[1][1]; i[19] = s->raw_width + m[1][3];
    if (i[14] < i[18]) i[14] = i[18];
    if (i[19] < 0) i[19] = 0;
    if (i[16] > i[19]) i[16] = i[19];
    return 1;
}
