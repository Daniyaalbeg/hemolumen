// The only native code this app adds. It opens a file with LibRaw, copies out the facts and the
// sensor values Blood needs, and nothing else: colour, demosaic and tone are all done in Blood.
// Blood keeps include paths inside a package, so LibRaw is named by where Homebrew puts it.
#include "/opt/homebrew/include/libraw/libraw.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include "masked_border.h"

// i[]: 0 width, 1 height, 2 flip, 3 kind (1 Bayer, 2 linear RGB), 4 filters, 5 white,
//      6..9 black by position in the 2x2 tile, 10 raw width, 11 raw height,
//      12 left margin, 13 top margin
// `file` must stay readable until lm_close.
// f[]: 0..3 camera multipliers, 4..12 camera RGB to linear sRGB, 13 ISO, 14 shutter,
//      15 aperture, 16 focal length, 17..20 daylight multipliers
int64_t lm_open(const uint8_t *file, uint64_t file_len, int32_t *i, float *f, uint8_t *text, uint64_t text_len) {
    libraw_data_t *r = libraw_init(0);
    if (!r) return 0;
    if (libraw_open_buffer(r, file, file_len) != LIBRAW_SUCCESS) { libraw_close(r); return 0; }
    const libraw_image_sizes_t *s = &r->sizes;
    int bayer = r->idata.filters > 999 && r->idata.colors == 3;
    i[0] = s->width; i[1] = s->height; i[2] = s->flip; i[3] = bayer ? 1 : 2;
    i[4] = (int32_t)r->idata.filters;
    i[10] = s->raw_width; i[11] = s->raw_height;
    for (int k = 0; k < 4; k++) { f[k] = r->color.cam_mul[k]; f[17 + k] = r->color.pre_mul[k]; }
    for (int a = 0; a < 3; a++) for (int b = 0; b < 3; b++) f[4 + a * 3 + b] = r->color.rgb_cam[a][b];
    f[13] = r->other.iso_speed; f[14] = r->other.shutter; f[15] = r->other.aperture; f[16] = r->other.focal_len;
    if (text && text_len > 0) {
        text[0] = 0;
        snprintf((char *)text, text_len, "%s\n%s\n%s", r->idata.make, r->idata.model, r->lens.Lens);
    }
    return (int64_t)(intptr_t)r;
}

// LibRaw 0.22 looks for the black level in the wrong place in files from Canon's newest bodies (R6 Mark
// III, PowerShot V1) and gets four unrelated numbers. Real ones are within a few units of each other.
static int nonsense(const libraw_data_t *r) {
    const libraw_colordata_t *c = &r->color;
    if (strcmp(r->idata.make, "Canon")) return 0;
    unsigned lo = c->cblack[0], hi = c->cblack[0];
    for (int k = 1; k < 4; k++) { if (c->cblack[k] < lo) lo = c->cblack[k]; if (c->cblack[k] > hi) hi = c->cblack[k]; }
    return c->black == 0 && c->cblack[4] == 0 && hi - lo > 24;
}

// Black and white levels, and where the picture starts: 12 left margin, 13 top margin.
static void levels(libraw_data_t *r, int32_t *i) {
    const libraw_colordata_t *c = &r->color;
    i[0] = r->sizes.width; i[1] = r->sizes.height;
    i[5] = (int32_t)c->maximum;
    for (int y = 0; y < 2; y++) for (int x = 0; x < 2; x++) {
        unsigned b = c->black + c->cblack[libraw_COLOR(r, y, x) & 3];
        unsigned rows = c->cblack[4], cols = c->cblack[5];
        if (rows && cols) b += c->cblack[6 + (y % rows) * cols + (x % cols)];
        i[6 + y * 2 + x] = (int32_t)b;
    }
    if (nonsense(r) && r->sizes.left_margin >= 64 && r->rawdata.raw_image) {
        // Measure it where no light falls: the outer half of the border left of the picture.
        uint64_t sum[4] = {0}, n[4] = {0};
        for (int y = r->sizes.top_margin; y < r->sizes.top_margin + r->sizes.height; y++)
            for (int x = 2; x < r->sizes.left_margin / 2; x++) {
                int k = ((y + r->sizes.top_margin) & 1) * 2 + ((x + r->sizes.left_margin) & 1);
                sum[k] += r->rawdata.raw_image[(size_t)y * (r->sizes.raw_pitch / 2) + x]; n[k]++;
            }
        for (int k = 0; k < 4; k++) if (n[k]) i[6 + k] = (int32_t)(sum[k] / n[k]);
    }
    i[12] = r->sizes.left_margin; i[13] = r->sizes.top_margin;
    // Trim to the camera's own crop when it is just a border, so that the RAW lines up with the
    // camera's JPEG. Offsets stay even to keep the colour pattern in step.
    const libraw_raw_inset_crop_t *c0 = &r->sizes.raw_inset_crops[0];
    int x = ((int)c0->cleft - i[12]) & ~1, y = ((int)c0->ctop - i[13]) & ~1;
    // Some a7R IV files give a left edge of 0 for a crop that is in the middle.
    if (c0->cleft == 0 && c0->ctop > 0 && i[0] > c0->cwidth) x = ((i[0] - c0->cwidth) / 2) & ~1;
    if (c0->cwidth && c0->cheight && c0->cleft != 0xffff && c0->ctop != 0xffff && x >= 0 && y >= 0 &&
        x + c0->cwidth <= i[0] && y + c0->cheight <= i[1] && c0->cwidth * 100 >= i[0] * 94 && c0->cheight * 100 >= i[1] * 94) {
        i[12] += x; i[13] += y; i[0] = c0->cwidth; i[1] = c0->cheight;
    }
}

// The levels as the file's tables give them, before unpacking. Returns 1 when the camera doesn't
// record a black level, as Canon's older ones don't: it is then measured from the sensor's masked
// border, from the strips left of the picture (columns 18 to 14) and right of it (16 to 19), for 17
// rows from row 15. Negative for a layout not handled here.
int32_t lm_levels(int64_t h, int32_t *i) {
    libraw_data_t *r = (libraw_data_t *)(intptr_t)h;
    const libraw_image_sizes_t *s = &r->sizes;
    levels(r, i);
    if (i[5] <= 0) return -1;
    i[15] = s->top_margin; i[17] = s->height;
    if (nonsense(r) && s->left_margin >= 64) {
        i[18] = 2; i[14] = s->left_margin / 2; i[16] = i[19] = s->raw_width;
        return 1;
    }
    if (i[6] > 0) return 0;
    if (!masked_border(s, i)) return -1;
    return s->top_margin + s->height > s->raw_height ? -1 : 1;
}

// Decode the sensor data. Levels are only final after this, so they are reported here.
int32_t lm_unpack(int64_t h, int32_t *i) {
    libraw_data_t *r = (libraw_data_t *)(intptr_t)h;
    int e = libraw_unpack(r);
    if (e != LIBRAW_SUCCESS) return e;
    levels(r, i);
    i[3] = (r->rawdata.raw_image && r->idata.filters > 999 && r->idata.colors == 3) ? 1 : 2;
    return 0;
}

// Copy a rectangle of the Bayer data.
int32_t lm_rows(int64_t h, uint16_t *dst, uint64_t len, int32_t left, int32_t top, int32_t w, int32_t rows) {
    libraw_data_t *r = (libraw_data_t *)(intptr_t)h;
    const libraw_image_sizes_t *s = &r->sizes;
    if (!r->rawdata.raw_image || left < 0 || top < 0 || w < 0 || rows < 0 || left + w > s->raw_width || top + rows > s->raw_height) return -1;
    if ((uint64_t)w * rows > len) return -2;
    size_t pitch = s->raw_pitch / 2;
    for (int y = 0; y < rows; y++)
        memcpy(dst + (size_t)y * w, r->rawdata.raw_image + (size_t)(y + top) * pitch + left, (size_t)w * 2);
    return 0;
}

// Anything that isn't plain Bayer (X-Trans, Foveon, sRAW, linear DNG): LibRaw makes linear
// camera RGB, no white balance, no gamma, 16 bits. Returns the byte count, or a negative error.
int64_t lm_linear(int64_t h, uint16_t *dst, uint64_t len, int32_t *wh, int32_t half) {
    libraw_data_t *r = (libraw_data_t *)(intptr_t)h;
    r->params.output_color = 0; r->params.output_bps = 16; r->params.no_auto_bright = 1;
    r->params.gamm[0] = r->params.gamm[1] = 1.0; r->params.user_flip = 0; r->params.half_size = half;
    r->params.use_camera_wb = 0; r->params.use_auto_wb = 0; r->params.highlight = 1;
    for (int k = 0; k < 4; k++) r->params.user_mul[k] = 1.0f;
    int e = libraw_dcraw_process(r);
    if (e != LIBRAW_SUCCESS) return e;
    libraw_processed_image_t *m = libraw_dcraw_make_mem_image(r, &e);
    if (!m) return e ? e : -1;
    int64_t n = -2;
    if (m->colors == 3 && m->bits == 16) {
        wh[0] = m->width; wh[1] = m->height;
        n = m->data_size;
        if (dst && (uint64_t)n <= len * 2) memcpy(dst, m->data, n);
    }
    libraw_dcraw_clear_mem(m);
    return n;
}

// The whole sensor, margins included, for checking other decoders against LibRaw's.
int32_t lm_sensor(int64_t h, uint16_t *dst, uint64_t len) {
    libraw_data_t *r = (libraw_data_t *)(intptr_t)h;
    const libraw_image_sizes_t *s = &r->sizes;
    if (!r->rawdata.raw_image || (uint64_t)s->raw_width * s->raw_height > len) return -1;
    for (int y = 0; y < s->raw_height; y++)
        memcpy(dst + (size_t)y * s->raw_width, r->rawdata.raw_image + (size_t)y * (s->raw_pitch / 2), (size_t)s->raw_width * 2);
    return 0;
}

void lm_close(int64_t h) { if (h) libraw_close((libraw_data_t *)(intptr_t)h); }

// A pipe that background threads poke to wake the window. Both ends never block.
int32_t lm_bell(int32_t *ends) {
    int fds[2];
    if (pipe(fds) != 0) return -1;
    for (int k = 0; k < 2; k++) { fcntl(fds[k], F_SETFL, O_NONBLOCK); fcntl(fds[k], F_SETFD, FD_CLOEXEC); ends[k] = fds[k]; }
    return 0;
}
void lm_ring(int32_t fd) { char c = 1; ssize_t n = write(fd, &c, 1); (void)n; }
void lm_hush(int32_t fd) { char b[256]; while (read(fd, b, sizeof b) > 0) {} }
