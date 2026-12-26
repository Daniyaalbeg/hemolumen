// ImageIO owns encoding and ColorSync handles conversion from the renderer's
// sRGB output. All borrowed pixel and path buffers expire at the end of the call.
#import <Foundation/Foundation.h>
#import <ImageIO/ImageIO.h>
#import <CoreGraphics/CoreGraphics.h>

static NSString *string(const uint8_t *s, size_t n) {
    return [[NSString alloc] initWithBytes:s length:n encoding:NSUTF8StringEncoding];
}

static NSDictionary *sourceProperties(NSString *path) {
    NSURL *url = [NSURL fileURLWithPath:path];
    CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)url, NULL);
    if (!src) return @{};
    NSDictionary *props = CFBridgingRelease(CGImageSourceCopyPropertiesAtIndex(src, 0, NULL));
    CFRelease(src);
    return props ?: @{};
}

// Retain photographic metadata only. Orientation, colour space and dimensions
// describe the developed output. GPS, MakerNotes, serials and thumbnails stay out.
static void cameraProperties(NSMutableDictionary *out, NSString *path, NSString *camera,
                             NSString *lens, const float *facts, size_t w, size_t h, int profile) {
    NSDictionary *src = sourceProperties(path);
    NSDictionary *tiff = src[(__bridge NSString *)kCGImagePropertyTIFFDictionary];
    NSDictionary *exif = src[(__bridge NSString *)kCGImagePropertyExifDictionary];
    NSMutableDictionary *a = [NSMutableDictionary dictionaryWithObject:@1 forKey:@"Orientation"];
    NSMutableDictionary *b = [@{@"PixelXDimension":@(w), @"PixelYDimension":@(h),
                                 @"ColorSpace":profile == 0 ? @1 : @65535} mutableCopy];
    for (NSString *key in @[@"Make", @"Model", @"DateTime"])
        if (tiff[key]) a[key] = tiff[key];
    for (NSString *key in @[@"DateTimeOriginal", @"DateTimeDigitized", @"OffsetTimeOriginal",
             @"SubsecTimeOriginal", @"LensMake", @"LensModel", @"FNumber", @"ApertureValue",
             @"ExposureTime", @"ExposureBiasValue", @"ExposureProgram", @"ISOSpeedRatings",
             @"FocalLength", @"FocalLenIn35mmFilm", @"Flash", @"MeteringMode", @"WhiteBalance"])
        if (exif[key]) b[key] = exif[key];
    if (!a[@"Model"] && camera.length) a[@"Model"] = camera;
    if (!b[@"LensModel"] && lens.length) b[@"LensModel"] = lens;
    if (!b[@"ISOSpeedRatings"] && facts[0] > 0) b[@"ISOSpeedRatings"] = @[@((int)facts[0])];
    if (!b[@"ExposureTime"] && facts[1] > 0) b[@"ExposureTime"] = @(facts[1]);
    if (!b[@"FNumber"] && facts[2] > 0) b[@"FNumber"] = @(facts[2]);
    if (!b[@"FocalLength"] && facts[3] > 0) b[@"FocalLength"] = @(facts[3]);
    out[(__bridge NSString *)kCGImagePropertyTIFFDictionary] = a;
    out[(__bridge NSString *)kCGImagePropertyExifDictionary] = b;
}

static CGImageRef converted(const uint8_t *bytes, size_t length, size_t w, size_t h, int bits, int profile) {
    CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGDataProviderRef data = CGDataProviderCreateWithData(NULL, bytes, length, NULL);
    CGImageRef image = NULL;
    CGBitmapInfo format = (CGBitmapInfo)kCGImageAlphaNoneSkipLast;
    if (bits == 16) format |= kCGBitmapByteOrder16Little;
    if (space && data)
        image = CGImageCreate(w, h, bits, bits*4, w*bits/2, space, format, data,
                              NULL, false, kCGRenderingIntentRelativeColorimetric);
    if (data) CGDataProviderRelease(data);
    if (space) CGColorSpaceRelease(space);
    if (!image || !profile) return image;
    space = CGColorSpaceCreateWithName(profile == 1 ? kCGColorSpaceDisplayP3 : kCGColorSpaceAdobeRGB1998);
    CGContextRef ctx = space ? CGBitmapContextCreate(NULL, w, h, bits, 0, space, format) : NULL;
    if (space) CGColorSpaceRelease(space);
    CGImageRef result = NULL;
    if (ctx) {
        CGContextSetRenderingIntent(ctx, kCGRenderingIntentRelativeColorimetric);
        CGContextDrawImage(ctx, CGRectMake(0, 0, w, h), image);
        result = CGBitmapContextCreateImage(ctx);
        CGContextRelease(ctx);
    }
    CGImageRelease(image);
    return result;
}

int32_t lm_export(const uint8_t *px, size_t count, uint64_t width, uint64_t height,
                  const uint8_t *input, size_t nin, const uint8_t *output, size_t nout,
                  const uint8_t *model, size_t nm, const uint8_t *glass, size_t ng,
                  const float *facts, size_t nf, int32_t kind, int32_t profile,
                  int32_t metadata, int32_t quality) {
    @autoreleasepool {
        const int bits = kind == 1 || kind == 2 ? 16 : 8;
        if (kind < 0 || kind > 3 || profile < 0 || profile > 2 || nf != 4 ||
            !width || !height || width > 100000 || height > 100000 ||
            count != width * height * bits / 2 || quality < 1 || quality > 100) return 0;
        NSString *path = string(output,nout);
        NSString *from = string(input,nin);
        if (!path.length || !from.length) return 0;
        NSMutableDictionary *opts = [NSMutableDictionary dictionary];
        if (kind == 0 || kind == 3)
            opts[(__bridge NSString *)kCGImageDestinationLossyCompressionQuality] = @(quality / 100.0);
        if (metadata) cameraProperties(opts,from,string(model,nm),string(glass,ng),facts,width,height,profile);
        CGImageRef image = converted(px,count,width,height,bits,profile);
        if (!image) return 0;
        NSArray *types = @[@"public.jpeg", @"public.tiff", @"public.png", @"public.heic"];
        NSMutableData *data = [NSMutableData data];
        CGImageDestinationRef dest = CGImageDestinationCreateWithData((__bridge CFMutableDataRef)data,
                                                       (__bridge CFStringRef)types[kind], 1, NULL);
        BOOL ok = NO;
        if (dest) {
            CGImageDestinationAddImage(dest, image, (__bridge CFDictionaryRef)opts);
            ok = CGImageDestinationFinalize(dest);
            CFRelease(dest);
        }
        CGImageRelease(image);
        if (!ok || data.length == 0) return 0;
        // Publish the complete file with an exclusive rename, even on exFAT.
        NSString *sibling = [path.stringByDeletingLastPathComponent
                             stringByAppendingPathComponent:[@".hl-" stringByAppendingString:NSUUID.UUID.UUIDString]];
        if (![data writeToFile:sibling options:NSDataWritingWithoutOverwriting error:nil]) return 0;
        int rc = renamex_np(sibling.fileSystemRepresentation, path.fileSystemRepresentation, RENAME_EXCL);
        if (rc) [[NSFileManager defaultManager] removeItemAtPath:sibling error:nil];
        return rc == 0;
    }
}
