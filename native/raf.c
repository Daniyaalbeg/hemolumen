// SPDX-License-Identifier: CDDL-1.0
// Based on the lossless X-Trans format in LibRaw 0.22 src/decoders/fuji_compressed.cpp
// Copyright (C) 2016-2019 Alexey Danilchenko. Adapted to LibRaw by Alex Tutubalin.
// Modifications copyright (C) 2026 Daniyaal Beg. See LICENSES/CDDL-1.0.txt.
#include "/opt/homebrew/include/libraw/libraw.h"
#include <dispatch/dispatch.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>

typedef struct { const uint8_t *at, *end; uint64_t bits; unsigned left; int bad; } Stream;
typedef struct { int sum, n; } Model;
enum { STRIP = 768, WIDTH = 512, PITCH = WIDTH + 2 };
typedef struct {
    Stream stream;
    Model stats[6][41];
    uint16_t planes[3][8][PITCH];
} Block;

static unsigned be16(const uint8_t *p) { return p[0]*256u+p[1]; }
static unsigned be32(const uint8_t *p) { return be16(p)*65536u+be16(p+2); }
static unsigned le32(const uint8_t *p) { return p[0]+p[1]*256u+p[2]*65536u+p[3]*16777216u; }

// A unary prefix followed by an adaptive Rice suffix or a 14-bit escape.
static inline unsigned take(Stream *s, unsigned n) {
    if (!n) return 0;
    while (s->left < n) {
        if (s->at == s->end) { s->bad = 1; return 0; }
        s->bits = (s->bits<<8) | *s->at++;
        s->left += 8;
    }
    s->left -= n;
    return (s->bits >> s->left) & ((1u << n)-1);
}

static inline int quant(int x) {
    int m = abs(x);
    int k = (m != 0) + (m >= 18) + (m >= 67) + (m >= 276);
    return x < 0 ? -k : k;
}

static inline int delta(Stream *s, Model *models, int gradient) {
    if (s->left < 16 && s->end-s->at >= 4) {
        s->bits = (s->bits<<32) | be32(s->at);
        s->at += 4;
        s->left += 32;
    }
    unsigned n = 0;
    uint64_t prefix = s->left ? s->bits << (64-s->left) : 0;
    if (prefix) { n = __builtin_clzll(prefix); s->left -= n+1; }
    else {
        n = s->left;
        s->left = 0;
        while (!take(s,1)) {
            if (s->bad || ++n > 55) { s->bad = 1; return 0; }
        }
    }
    Model *m = &models[abs(gradient)];
    unsigned code;
    if (n >= 41) code = take(s,14)+1;
    else {
        unsigned k = 0;
        while (k < 15 && (m->n<<k) < m->sum) k++;
        code = (n<<k) + take(s,k);
    }
    if (code >= 16384) { s->bad = 1; return 0; }
    int residual = (code & 1) ? -(int)(code/2)-1 : (int)(code/2);
    m->sum += abs(residual);
    if (m->n == 64) { m->n >>= 1; m->sum >>= 1; }
    m->n++;
    return gradient < 0 ? -residual : residual;
}

// Probability contexts are shared between the two channels of a row.
// Missing even samples are predicted but consume no bits.
static inline void sample(Block *b, int c, int row, int x, int phase, int coded) {
    uint16_t *p = &b->planes[c][row][1+x];
    uint16_t *up = &b->planes[c][row-1][1+x];
    int t = up[0], l = up[-1], r = up[1], prediction, gradient;
    if (x & 1) {
        int a = p[-1], other = p[1];
        gradient = 9*quant(t-l) + quant(l-a);
        prediction = ((t > l && t > r) || (t < l && t < r))
            ? (a+other+2*t)/4 : (a+other)/2;
    } else {
        int f = b->planes[c][row-2][1+x];
        int dl = abs(t-l), dr = abs(t-r), df = abs(t-f);
        gradient = 9*quant(t-f) + quant(l-t);
        if (dl > df && dl > dr) l = f;
        else if (dr > dl && dr > df) r = f;
        prediction = (l+r+2*t)/4;
    }
    if (coded) prediction += delta(&b->stream,b->stats[phase+3*(x & 1)],gradient);
    *p = prediction & 16383;
}

static int unpack_strip(Stream src, uint16_t *out, int width, int height, int col, const char tile[6][6]) {
    Block b = {.stream=src};
    for (int i=0; i<6; ++i) for (int j=0; j<41; ++j) b.stats[i][j] = (Model){256,1};
    int keep = width-col < STRIP ? width-col : STRIP;
    for (int y=0; y<height; y+=6) {
        for (int j=0; j<6; ++j) {
            int c = j & 1 ? 2 : 0;
            int rows[] = {2+j/2,2+j,2+j/2};
            for (int k=0; k<WIDTH+8; k+=2) {
                if (k < WIDTH) {
                    int code = j==2 || j==5 ? (k&2) : (j==3 || j==4) && !(k&2);
                    for (int a=0; a<2; a++) {
                        int plane = a+(j&1);
                        sample(&b,plane,rows[plane],k,j%3,plane==1 ? (j%3!=2) : code);
                    }
                }
                if (k>=8) for (int a=0;a<2;a++) {
                    int plane = a+(j&1);
                    sample(&b,plane,rows[plane],k-7,j%3,1);
                }
                if (b.stream.bad) return 0;
            }
            for (int a=0; a<2; a++) {
                int plane = a ? c : 1;
                int row = rows[plane];
                uint16_t *cur = b.planes[plane][row];
                uint16_t *prev = b.planes[plane][row-1];
                cur[0] = prev[1]; cur[WIDTH+1] = prev[WIDTH];
                if (row<7) {
                    b.planes[plane][row+1][0] = cur[1];
                    b.planes[plane][row+1][WIDTH+1] = cur[WIDTH];
                }
            }
        }
        for (int j=0;j<6;j++) for (int x=0;x<keep;x++) {
            int c = tile[j][x%6];
            int i = 2*(x/3)+(x%3 != 0);
            out[(size_t)(y+j)*width+col+x] = b.planes[c][2+(c==1 ? j : j/2)][i+1];
        }
        for (int c=0; c<3; c++) {
            int depth = c==1 ? 6 : 3;
            memcpy(b.planes[c], &b.planes[c][depth], 2*sizeof b.planes[c][0]);
            b.planes[c][2][0] = b.planes[c][1][1];
            b.planes[c][2][WIDTH+1] = b.planes[c][1][WIDTH];
        }
    }
    return 1;
}

// Follow the RAF sensor IFD, then check every strip boundary before dispatch.
int32_t lm_raf_unpack(int64_t handle, const uint8_t *file, size_t len, uint16_t *out, size_t n) {
    libraw_data_t *r = (libraw_data_t *)(intptr_t)handle;
    if (len<108 || memcmp(file,"FUJIFILMCCD-RAW ",16) || r->idata.filters!=9) return 0;
    size_t base = be32(file+100);
    if (base+8>len || le32(file+base)!=0x002a4949) return 0;
    size_t at = base + le32(file+base+4);
    if (at+14>len || le32(file+at+2)!=0x000df000) return 0;
    at = base + le32(file+at+10);
    if (at+2>len) return 0;
    unsigned entries = file[at] + 256u*file[at+1];
    if (at+2+12*entries>len) return 0;
    size_t start=0, bytes=0;
    unsigned width=0, rows=0, depth=0;
    for (unsigned k=0;k<entries;k++) {
        const uint8_t *entry = file+at+2+12*k;
        if (le32(entry+4)!=1) continue;
        if (le32(entry)==0x0004f001) width=le32(entry+8);
        if (le32(entry)==0x0004f002) rows=le32(entry+8);
        if (le32(entry)==0x0004f003) depth=le32(entry+8);
        if (le32(entry)==0x0004f007) start=base+le32(entry+8);
        if (le32(entry)==0x0004f008) bytes=le32(entry+8);
    }
    if (!start || start+bytes>len || bytes<16) return 0;
    const uint8_t *h = file+start;
    // Uncompressed X-Trans stores one little-endian word per sensor site.
    // Match the camera geometry as well as the exact byte count.
    if (bytes==2*n && depth==14 && width==r->sizes.raw_width && rows==r->sizes.raw_height &&
        (size_t)width*rows==n) {
        for (size_t i=0; i<n; ++i) {
            unsigned value=h[2*i]+256u*h[2*i+1];
            if (value>16383) return 0;
            out[i]=(uint16_t)value;
        }
        return 1;
    }
    int w=be16(h+9), height=be16(h+5), count=h[13];
    if (memcmp(h,"IS\x01\x10\x0e",5) || !w || w%24 || !height || height%6 ||
        w!=r->sizes.raw_width || height!=r->sizes.raw_height || (size_t)w*height!=n ||
        count<1 || count>16 || count!=(w+767)/768 || be16(h+7)!=count*768u ||
        be16(h+11)!=768 || be16(h+14)!=height/6u) return 0;
    for(int y=0;y<6;y++) for(int x=0;x<6;x++) if((unsigned)r->idata.xtrans_abs[y][x]>2)return 0;
    Stream stream[16];
    size_t next=16+((count*4+15)&~15);
    for(int i=0;i<count;i++) {
        if(next>bytes) return 0;
        size_t size=be32(h+16+i*4);
        if(!size || next+size>bytes) return 0;
        stream[i]=(Stream){.at=h+next,.end=h+next+size};
        next+=size;
    }
    int ok[16];
    int *status=ok;
    Stream *input=stream;
    dispatch_apply(count, dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0), ^(size_t i) {
        status[i]=unpack_strip(input[i],out,w,height,(int)i*STRIP,r->idata.xtrans_abs);
    });
    for(int i=0;i<count;i++) if(!ok[i])return 0;
    return 1;
}

// Shared geometry for the preview and the full-resolution Metal reconstruction.
// Restrict this fast path to models with a uniform black level and plain RGB CFA.
#include "mosaic.h"

int32_t lm_xtrans(int64_t handle, const uint16_t *raw, size_t n,
                  uint16_t *half, size_t nh, uint16_t *full, size_t nf) {
    libraw_data_t *r=(libraw_data_t *)(intptr_t)handle;
    const libraw_image_sizes_t *s=&r->sizes;
    const libraw_colordata_t *c=&r->color;
    unsigned w=s->width,h=s->height;
    if (w<24 || h<24 || (w|h)&1 || w+s->left_margin>s->raw_width || h+s->top_margin>s->raw_height ||
        n!=(size_t)s->raw_width*s->raw_height || nh!=(size_t)w*h/4*3 ||
        (nf && nf!=(size_t)w*h*3) || r->idata.filters!=9 || c->maximum!=16383) return 0;
    Mosaic p={.w=w,.h=h,.stride=s->raw_width,.left=s->left_margin,.top=s->top_margin,.black=c->black};
    if (c->cblack[4] || c->cblack[5]) {
        if (c->cblack[4]!=6 || c->cblack[5]!=6) return 0;
        for(int i=0;i<36;i++) if(c->cblack[i+6]!=c->cblack[6]) return 0;
        p.black+=c->cblack[6];
    }
    if (p.black>4096) return 0;
    unsigned colors[3]={0};
    for (int i=0;i<36;i++) {
        int k=r->idata.xtrans[i/6][i%6];
        if ((unsigned)k>2 || c->cblack[k]) return 0;
        colors[k]++;
        p.tile[i]=(uint8_t)k;
    }
    if(colors[0]!=8 || colors[1]!=20 || colors[2]!=8) return 0;
    unsigned peak=0;
    for(unsigned y=0;y<h;y++){
        const uint16_t *row=raw+(size_t)(y+p.top)*p.stride+p.left;
        for(unsigned x=0;x<w;x++) if(row[x]>peak) peak=row[x];
    }
    unsigned range=c->maximum-p.black;
    if(peak>p.black && peak-p.black>range*0.75 && peak-p.black<range) range=peak-p.black;
    p.scale=65535.0f/range;
    // Compact the last sample of each colour in every 2x2 block. All-green
    // blocks borrow chroma from their immediate horizontal neighbours.
    dispatch_apply(h/2,dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^(size_t j) {
        const uint16_t *row=raw+(2*j+p.top)*p.stride+p.left;
        uint16_t *dst=half+j*(w/2)*3;
        for(unsigned x=0;x<w;x+=2) {
            uint16_t *pixel=dst+x/2*3;
            for(unsigned dy=0;dy<2;dy++) for(unsigned dx=0;dx<2;dx++){
                int value=row[dy*p.stride+x+dx]- (int)p.black;
                int k=p.tile[(2*j+dy)%6*6+(x+dx)%6];
                pixel[k]=value<1?0:value>=(int)range?65535:(uint16_t)(value*p.scale);
            }
        }
        for(unsigned x=1;x+1<w/2;x++) {
            unsigned i=(2*j%6)*6, k=(2*x)%6;
            if(p.tile[i+k]==1 && p.tile[i+k+1]==1 && p.tile[i+6+k]==1 && p.tile[i+6+k+1]==1)
                for(unsigned a=0;a<3;a+=2) dst[x*3+a]=(dst[x*3+a-3]+dst[x*3+a+3])/2;
        }
    });
    if(nf && !lm_demosaic(raw,n,&p,full)) return 0;
    if(getenv("HEMOLUMEN_METAL_TRACE")) fprintf(stderr,"Hemolumen native RAF %ux%u%s\n",w,h,nf?" Metal":" preview");
    return 1;
}
