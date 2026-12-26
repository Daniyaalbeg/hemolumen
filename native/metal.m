// Synchronous boundary. Each caller owns its command buffer and all scratch
// space. Only immutable pipelines and the thread-safe queue live across calls.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include "mosaic.h"

#define MSL(...) #__VA_ARGS__
static const char *source = "#include <metal_stdlib>\n" MSL(
using namespace metal;

struct Mosaic {
    uint w,h,stride,left,top,black;
    float scale;
    uchar tile[36];
};

float sampleRaw(device const ushort *raw, constant Mosaic &m, int2 xy) {
    int2 v = clamp(xy, int2(0), int2(m.w-1,m.h-1));
    return clamp((float(raw[(v.y+m.top)*m.stride + v.x+m.left])-float(m.black))*m.scale,0.0f,65535.0f);
}

uint site(constant Mosaic &m, int2 pt) {
    return m.tile[((pt.y+6)%6)*6+(pt.x+6)%6];
}

// Interpolate green along the locally smoother axes. Measure gradients
// across like-coloured cells, never between two different CFA filters.
kernel void xtGreen(device const ushort *raw [[buffer(0)]], device float *g [[buffer(1)]],
                    constant Mosaic &m [[buffer(2)]], uint2 xy [[thread_position_in_grid]]) {
    int2 p = int2(xy);
    float value = sampleRaw(raw,m,p);
    if(site(m,p)!=1) {
        float total=0.0f, weights=0.0f;
        int2 axes[4] = {int2(1,0),int2(0,1),int2(1,1),int2(1,-1)};
        for(int j=0;j<4;j++) {
            int2 d=axes[j];
            int a=site(m,p-d)==1 ? 1 : 2;
            int b=site(m,p+d)==1 ? 1 : 2;
            int2 u=p-d*a, v=p+d*b;
            if(site(m,u)!=1 || site(m,v)!=1 || any(u<0) || any(v<0) ||
               any(u>=int2(m.w,m.h)) || any(v>=int2(m.w,m.h))) continue;
            float lo=sampleRaw(raw,m,u), hi=sampleRaw(raw,m,v);
            float w=1.0f / ((64.0f+abs(lo-hi))*float(a+b)*(j>=2?1.4f:1.0f));
            total+=w*(lo*b+hi*a)/float(a+b);
            weights+=w;
        }
        if(weights>0.0f) value=total/weights;
        else {
            for(int j=-1;j<=1;j++) for(int k=-1;k<=1;k++) {
                int2 q=p+int2(k,j);
                if(all(q>=0) && all(q<int2(m.w,m.h)) && site(m,q)==1) {
                    total+=sampleRaw(raw,m,q); weights++;
                }
            }
            if(weights>0.0f) value=total/weights;
        }
    }
    g[xy.y*m.w+xy.x]=value;
}

// Reconstruct R-G and B-G from the real samples in a 5x5 neighbourhood.
// Follow green edges and preserve the measured channel at every site.
kernel void xtChroma(device const ushort *raw [[buffer(0)]], device const float *g [[buffer(1)]],
                     constant Mosaic &m [[buffer(2)]], device ushort *out [[buffer(3)]],
                     uint2 xy [[thread_position_in_grid]]) {
    int2 p=int2(xy);
    uint at=xy.y*m.w+xy.x;
    float center=g[at];
    float2 sum=float2(0), weights=float2(0);
    uint channel=site(m,p);
    for(int y=-2;y<=2;y++) for(int x=-2;x<=2;x++) {
        int2 q=p+int2(x,y);
        if(any(q<0) || any(q>=int2(m.w,m.h))) continue;
        uint c=site(m,q);
        if(c==1 || c==channel) continue;
        float other=g[q.y*m.w+q.x];
        float w=1.0f/((0.25f+float(x*x+y*y))*(256.0f+abs(center-other)));
        sum[c/2]+=w*(sampleRaw(raw,m,q)-other);
        weights[c/2]+=w;
    }
    float2 rb=center+sum/max(weights,1.0e-12f);
    if(channel!=1) rb[channel/2]=sampleRaw(raw,m,p);
    out[3*at]=ushort(clamp(rb.x,0.0f,65535.0f));
    out[3*at+1]=ushort(center);
    out[3*at+2]=ushort(clamp(rb.y,0.0f,65535.0f));
}

// Blood supplies the matrix, image coordinates, controls and mask geometry.
// Transfer functions, film simulations, curves and imported LUTs stay in Blood.
struct Params {
    float m[12], part[4];
    float bloom, halation, grain, grainSize, vignette;
    float step, wide, near, weights[3], luma[3];
    uint w, h, mw, mh;
};

kernel void highlights(device const half4 *src [[buffer(0)]], device float *out [[buffer(1)]],
                       constant Params &p [[buffer(2)]], uint2 xy [[thread_position_in_grid]]) {
    uint2 start = xy * uint(p.step);
    uint2 end = min(start + uint(p.step), uint2(p.w, p.h));
    float sum = 0;
    for (uint y = start.y; y < end.y; ++y) {
        for (uint x = start.x; x < end.x; ++x) {
            float3 rgb = float3(src[y * p.w + x].xyz);
            float l = rgb.x * p.weights[0] + rgb.y * p.weights[1] + rgb.z * p.weights[2];
            sum += smoothstep(0.30f, 1.35f, l) * min(l, 3.0f);
        }
    }
    out[xy.y * p.mw + xy.x] = sum / float((end.x - start.x) * (end.y - start.y));
}

// Three transposed pairs. The horizontal and vertical passes are identical.
kernel void spread(device const float *src [[buffer(0)]], device float *out [[buffer(1)]],
                   constant uint4 &size [[buffer(2)]], uint2 xy [[thread_position_in_grid]]) {
    int radius = int(size.z);
    float sum = 0;
    for (int i = -radius; i <= radius; ++i)
        sum += src[xy.y * size.x + uint(clamp(int(xy.x) + i, 0, int(size.x) - 1))];
    out[xy.x * size.y + xy.y] = sum / float(2 * radius + 1);
}

float glow(device const float *mask, float2 uv, constant Params &p) {
    uint2 a = uint2(uv), b = min(a + 1u, uint2(p.mw, p.mh) - 1u);
    float2 f = uv - float2(a);
    float top = mix(mask[a.y*p.mw+a.x], mask[a.y*p.mw+b.x], f.x);
    float bottom = mix(mask[b.y*p.mw+a.x], mask[b.y*p.mw+b.x], f.x);
    return mix(top, bottom, f.y);
}

float speck(uint2 xy, float level) {
    ulong v = (ulong(xy.x)*0x9e3779b97f4a7c15ul) ^ (ulong(xy.y)*0xc2b2ae3d27d4eb4ful);
    v = (v ^ (v >> 29)) * 0xbf58476d1ce4e5b9ul;
    v ^= v >> 32;
    float n = float(uint(v) & 65535u) + float(uint(v >> 16) & 65535u) - 65535.0f;
    float t = level * 0.00392157f;
    return n * 0.0000105f * (0.30f + 2.8f * t * (1.0f - t)) * 0.5f;
}

float textureNoise(float2 pt, float level, float size) {
    float2 px = pt + 1048576.0f;
    float2 uv = px / size;
    uint2 ij = uint2(uv);
    float2 f = uv - float2(ij);
    float top = mix(speck(ij, level), speck(ij + uint2(1,0), level), f.x);
    float bottom = mix(speck(ij + uint2(0,1), level), speck(ij + 1u, level), f.x);
    float t = (size - 1.0f) * 0.125f;
    return (0.82f - t) * speck(uint2(px), level) + (0.72f + t) * mix(top, bottom, f.y);
}

float3 lerp3(float3 a, float3 b, float f) { return fma(b-a, float3(f), a); }

float3 grade(device const float *tone, device const float4 *cube, float3 rgb) {
    uint3 ix = min((as_type<uint3>(max(rgb, 0.0f) + 0.00048828125f) - 0x3a000000u) >> 14u, 8191u);
    float3 pos = float3(tone[ix.x], tone[ix.y], tone[ix.z]);
    uint3 cell = min(uint3(pos), 31u);
    float3 f = pos - float3(cell);
    uint o = (cell.z * 33 + cell.y) * 33 + cell.x;
    float3 a = lerp3(cube[o].xyz, cube[o+1].xyz, f.x);
    float3 b = lerp3(cube[o+33].xyz, cube[o+34].xyz, f.x);
    o += 1089;
    float3 c = lerp3(cube[o].xyz, cube[o+1].xyz, f.x);
    float3 d = lerp3(cube[o+33].xyz, cube[o+34].xyz, f.x);
    return lerp3(lerp3(a,b,f.y), lerp3(c,d,f.y), f.z);
}

kernel void resolve(device const half4 *src [[buffer(0)]], device uchar4 *out [[buffer(1)]],
                    constant Params &p [[buffer(2)]], device const float *wide [[buffer(3)]],
                    device const float *nearMask [[buffer(4)]], device const float *tone [[buffer(5)]],
                    device const float4 *cube [[buffer(6)]], uint2 xy [[thread_position_in_grid]]) {
    uint i = xy.y * p.w + xy.x;
    float3 raw = float3(src[i].xyz);
    float3 rgb;
    for (uint k = 0; k < 3; ++k)
        rgb[k] = raw.x * p.m[k] + raw.y * p.m[k+4] + raw.z * p.m[k+8];
    float2 uv = max((float2(xy) + 0.5f) / p.step - 0.5f, 0.0f);
    float b = p.bloom > 0 ? glow(wide, uv, p) * p.bloom * 0.0018f : 0;
    float h = p.halation > 0 ? glow(nearMask, uv, p) * p.halation * 0.004f : 0;
    float l = rgb.x*p.luma[0] + rgb.y*p.luma[1] + rgb.z*p.luma[2];
    rgb += b + (h * (1.0f - smoothstep(0.12f, 0.95f, l))) * float3(1.0f, 0.26f, 0.085f);
    float2 pt = float2(xy) + float2(p.part[0], p.part[1]);
    float2 center = float2(p.part[2], p.part[3]) * 0.5f;
    float d = dot(pt-center, pt-center) / dot(center, center);
    rgb *= max(1.0f + p.vignette * 0.011f * d * (0.35f + 0.65f * d), 0.02f);
    float3 col = grade(tone, cube, rgb);
    if (p.grain > 0)
        col += textureNoise(pt, dot(col, float3(0.2126f,0.7152f,0.0722f)), p.grainSize) * p.grain;
    uint phase = uint(abs(p.part[0])) ^ uint(abs(p.part[1]));
    float q = 0.25f + 0.5f * float((xy.x ^ xy.y ^ phase) & 1u);
    out[i] = uchar4(uchar3(clamp(col + q, 0.0f, 255.0f)), 255);
}
);

typedef id<MTLComputePipelineState> Pipeline;
typedef id<MTLBuffer> Buffer;
typedef id<MTLComputeCommandEncoder> Encoder;
static id<MTLDevice> device;
static id<MTLCommandQueue> queue;
static Pipeline highlight, blur, resolve, green, chroma;
static BOOL trace;

static Pipeline pipeline(id<MTLLibrary> lib, NSString *name) {
    NSError *err = nil;
    id<MTLFunction> fn = [lib newFunctionWithName:name];
    Pipeline state = fn ? [device newComputePipelineStateWithFunction:fn error:&err] : nil;
    if (!state && trace) NSLog(@"Hemolumen Metal %@ failed: %@", name, err);
    return state;
}

static void prepare(void) {
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        trace = getenv("HEMOLUMEN_METAL_TRACE") != NULL;
        device = MTLCreateSystemDefaultDevice();
        if (!device || ![device supportsFamily:MTLGPUFamilyApple7]) return;
        MTLCompileOptions *options = [MTLCompileOptions new];
        options.mathMode = MTLMathModeSafe;
        NSError *err = nil;
        id<MTLLibrary> lib = [device newLibraryWithSource:@(source) options:options error:&err];
        if (!lib) {
            if (trace) NSLog(@"Hemolumen Metal compilation failed: %@", err);
            return;
        }
        highlight = pipeline(lib, @"highlights");
        blur = pipeline(lib, @"spread");
        resolve = pipeline(lib, @"resolve");
        green = pipeline(lib, @"xtGreen");
        chroma = pipeline(lib, @"xtChroma");
        if (highlight && blur && resolve) queue = [device newCommandQueue];
    });
}

static void dispatch(Encoder enc, Pipeline pipe, unsigned w, unsigned h) {
    [enc setComputePipelineState:pipe];
    [enc dispatchThreads:MTLSizeMake(w, h, 1) threadsPerThreadgroup:MTLSizeMake(16, 16, 1)];
}

static Buffer scratch(size_t bytes) {
    return [device newBufferWithLength:bytes options:MTLResourceStorageModePrivate];
}

static Buffer spread(Encoder enc, Buffer mask, Buffer tmp, unsigned w, unsigned h, unsigned radius) {
    if (!radius) return mask;
    Buffer dst = scratch(mask.length);
    if (!dst) return nil;
    for (int i = 0; i < 6; ++i) {
        BOOL vertical = i % 2;
        uint32_t dims[] = {vertical ? h : w, vertical ? w : h, radius, 0};
        [enc setBuffer:i == 0 ? mask : (vertical ? tmp : dst) offset:0 atIndex:0];
        [enc setBuffer:vertical ? dst : tmp offset:0 atIndex:1];
        [enc setBytes:dims length:sizeof dims atIndex:2];
        dispatch(enc, blur, dims[0], dims[1]);
    }
    return dst;
}

static Buffer upload(const void *bytes, size_t length) {
    return [device newBufferWithBytes:bytes length:length options:MTLResourceStorageModeShared];
}

// No partial pixel buffer is returned on failure, including out-of-memory or
// an interrupted command. The Blood caller can immediately take over.
int32_t lm_grade(const void *src, size_t count, uint64_t w, uint64_t h, const float *params, size_t np,
                 const float *tone, size_t nt, const float *cube, size_t nc, uint8_t *out, size_t n) {
    const char *mode = getenv("HEMOLUMEN_RENDERER");
    if (mode && !strcmp(mode, "cpu")) return 0;
    if (!w || !h || w > UINT32_MAX / h || w*h*4 != n || count != n ||
        np != 30 || nt != 8192 || nc != 33*33*33*4 || params[21] < 1) return 0;
    @autoreleasepool {
        prepare();
        if (!queue || n*2 > device.maxBufferLength) return 0;
        unsigned step = (unsigned)params[21];
        unsigned mw = (unsigned)((w+step-1) / step), mh = (unsigned)((h+step-1) / step);
        struct { float values[30]; uint32_t w,h,mw,mh; } p = {{0}, (unsigned)w, (unsigned)h, mw, mh};
        memcpy(p.values, params, sizeof p.values);
        Buffer input = upload(src, count*2), tones = upload(tone, nt*4), colors = upload(cube, nc*4);
        Buffer result = [device newBufferWithLength:n options:MTLResourceStorageModeShared];
        Buffer mask = scratch((size_t)mw*mh*4), tmp = scratch((size_t)mw*mh*4);
        if (!input || !tones || !colors || !result || !mask || !tmp) return 0;
        id<MTLCommandBuffer> cmd = [queue commandBuffer];
        Encoder enc = [cmd computeCommandEncoder];
        if (!enc) return 0;
        [enc setBuffer:input offset:0 atIndex:0];
        [enc setBuffer:mask offset:0 atIndex:1];
        [enc setBytes:&p length:sizeof p atIndex:2];
        dispatch(enc, highlight, mw, mh);
        Buffer wide = spread(enc, mask, tmp, mw, mh, params[16] > 0 ? params[22] : 0);
        Buffer nearMask = spread(enc, mask, tmp, mw, mh, params[17] > 0 ? params[23] : 0);
        if (!wide || !nearMask) { [enc endEncoding]; return 0; }
        [enc setBuffer:input offset:0 atIndex:0];
        [enc setBuffer:result offset:0 atIndex:1];
        [enc setBytes:&p length:sizeof p atIndex:2];
        [enc setBuffer:wide offset:0 atIndex:3];
        [enc setBuffer:nearMask offset:0 atIndex:4];
        [enc setBuffer:tones offset:0 atIndex:5];
        [enc setBuffer:colors offset:0 atIndex:6];
        dispatch(enc, resolve, w, h);
        [enc endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
        if (cmd.status != MTLCommandBufferStatusCompleted) {
            if (trace) NSLog(@"Hemolumen Metal command failed: %@", cmd.error);
            return 0;
        }
        memcpy(out, result.contents, n);
        if (trace) fprintf(stderr, "Hemolumen Metal completed %llux%llu\n", w, h);
        return 1;
    }
}

int lm_demosaic(const uint16_t *raw, size_t n, const Mosaic *p, uint16_t *rgb) {
    const char *mode = getenv("HEMOLUMEN_RENDERER");
    if (mode && !strcmp(mode,"cpu")) return 0;
    @autoreleasepool {
        prepare();
        size_t pixels = (size_t)p->w * p->h;
        if (!queue || !green || !chroma || pixels*6 > device.maxBufferLength) return 0;
        Buffer input = upload(raw,n*2), guide = scratch(pixels*4);
        Buffer result = [device newBufferWithLength:pixels*6 options:MTLResourceStorageModeShared];
        if (!input || !guide || !result) return 0;
        id<MTLCommandBuffer> cmd = [queue commandBuffer];
        Encoder enc = [cmd computeCommandEncoder];
        if (!enc) return 0;
        [enc setBuffer:input offset:0 atIndex:0];
        [enc setBuffer:guide offset:0 atIndex:1];
        [enc setBytes:p length:sizeof *p atIndex:2];
        dispatch(enc, green, p->w, p->h);
        [enc setBuffer:result offset:0 atIndex:3];
        dispatch(enc, chroma, p->w, p->h);
        [enc endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
        if (cmd.status != MTLCommandBufferStatusCompleted) return 0;
        memcpy(rgb,result.contents,pixels*6);
        return 1;
    }
}
