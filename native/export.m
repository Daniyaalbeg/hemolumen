// The renderer produces encoded samples in the requested output space.
// ImageIO embeds the matching profile without a second conversion.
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

static CGImageRef tagged(const uint8_t *bytes, size_t length, size_t w, size_t h, int bits, int profile) {
    CGColorSpaceRef space = CGColorSpaceCreateWithName(profile == 1 ? kCGColorSpaceDisplayP3 : profile == 2 ? kCGColorSpaceAdobeRGB1998 : kCGColorSpaceSRGB);
    CGDataProviderRef data = CGDataProviderCreateWithData(NULL, bytes, length, NULL);
    CGImageRef image = NULL;
    CGBitmapInfo format = (CGBitmapInfo)kCGImageAlphaNoneSkipLast;
    if (bits == 16) format |= kCGBitmapByteOrder16Little;
    if (space && data)
        image = CGImageCreate(w, h, bits, bits*4, w*bits/2, space, format, data,
                              NULL, false, kCGRenderingIntentRelativeColorimetric);
    if (data) CGDataProviderRelease(data);
    if (space) CGColorSpaceRelease(space);
    return image;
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
        CGImageRef image = tagged(px,count,width,height,bits,profile);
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

#import <CoreText/CoreText.h>

// Draw only the glyph coverage into a small temporary mask. The photograph
// stays in its output colour space and retains all 16 bits for TIFF and PNG.
int32_t lm_watermark(uint8_t *px, size_t count, uint64_t w, uint64_t h,
                     const uint8_t *text, size_t n, int32_t bits) {
    @autoreleasepool {
        if ((bits != 8 && bits != 16) || w < 8 || h < 8 || w > 100000 || h > 100000 ||
            count != w*h*bits/2 || !n || n > 512) return 0;
        NSString *label = string(text,n);
        if (!label.length) return 0;
        CTFontRef font = CTFontCreateWithName(CFSTR("HelveticaNeue-Medium"), 48, NULL);
        if (!font) return 0;
        NSDictionary *attrs = @{(__bridge id)kCTFontAttributeName:(__bridge id)font,
                                (__bridge id)kCTForegroundColorFromContextAttributeName:@YES};
        NSAttributedString *s = [[NSAttributedString alloc] initWithString:label attributes:attrs];
        CFRelease(font);
        CTLineRef line = CTLineCreateWithAttributedString((__bridge CFAttributedStringRef)s);
        if (!line) return 0;
        CGFloat ascent = 0, descent = 0;
        double length = CTLineGetTypographicBounds(line, &ascent, &descent, NULL);
        CGFloat scale = MIN(.65*w / MAX(length,1), MAX(5.0, MIN(w,h)*.036)/48);
        size_t pad = MAX(1, MIN(w,h)/45);
        size_t mw = MIN(w-pad, (size_t)ceil((length+12)*scale)+2);
        size_t mh = MIN(h-pad, (size_t)ceil((ascent+descent+6)*scale)+2);
        CGColorSpaceRef gray = CGColorSpaceCreateDeviceGray();
        CGContextRef ctx = CGBitmapContextCreate(NULL, mw, mh, 8, 0, gray, (CGBitmapInfo)kCGImageAlphaNone);
        CGColorSpaceRelease(gray);
        if (!ctx) { CFRelease(line); return 0; }
        CGContextSetGrayFillColor(ctx, 0, 1);
        CGContextFillRect(ctx, CGRectMake(0,0,mw,mh));
        CGContextSetGrayFillColor(ctx, 1, 1);
        CGContextScaleCTM(ctx, scale, scale);
        CGContextSetTextPosition(ctx, 6, descent+3);
        CTLineDraw(line, ctx);
        CFRelease(line);
        const uint8_t *mask = CGBitmapContextGetData(ctx);
        size_t stride = CGBitmapContextGetBytesPerRow(ctx);
        for (size_t y=0; y<mh; y++) for (size_t x=0; x<mw; x++) {
            unsigned alpha = (mask[y*stride+x]*4)/5;
            unsigned shade = x && y ? mask[(y-1)*stride+x-1]/2 : 0;
            if (!(alpha || shade)) continue;
            size_t base = 4*((h-pad-mh+y)*w + w-pad-mw+x);
            for (size_t i=base; i<base+3; i++) {
                unsigned c = bits==16 ? ((uint16_t *)px)[i] : px[i];
                c = ((c*(255-shade)/255)*(255-alpha) + alpha*(bits==16 ? 65535 : 255) + 127)/255;
                if (bits==16) ((uint16_t *)px)[i] = c;
                else px[i] = c;
            }
        }
        CGContextRelease(ctx);
        return 1;
    }
}
