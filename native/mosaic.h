#pragma once
#include <stdint.h>
#include <stddef.h>
typedef struct {
    uint32_t w,h,stride,left,top,black;
    float scale;
    uint8_t tile[36];
} Mosaic;
extern int lm_demosaic(const uint16_t *raw, size_t n, const Mosaic *p, uint16_t *rgb);
