// Little CMS ships in the app with LibRaw. A proof is an ephemeral transform
// from the rendered pixels, through the printer and paper, to the sRGB canvas.
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#include "/opt/homebrew/include/lcms2.h"

int32_t lm_proof(uint8_t *px, size_t length, int32_t space, const uint8_t *icc, size_t size) {
    @autoreleasepool {
        if (!length || length % 4 || length / 4 > UINT32_MAX || size > 32*1024*1024) return 0;
        CGColorSpaceRef rgb = CGColorSpaceCreateWithName(space == 1 ? kCGColorSpaceDisplayP3 :
                                          space == 2 ? kCGColorSpaceAdobeRGB1998 : kCGColorSpaceSRGB);
        if (!rgb) return 0;
        NSData *src = CFBridgingRelease(CGColorSpaceCopyICCData(rgb));
        CGColorSpaceRelease(rgb);
        cmsHPROFILE input = src ? cmsOpenProfileFromMem(src.bytes, (cmsUInt32Number)src.length) : NULL;
        cmsHPROFILE print = size ? cmsOpenProfileFromMem(icc,(cmsUInt32Number)size) : NULL;
        cmsHPROFILE screen = cmsCreate_sRGBProfile();
        cmsHTRANSFORM t = NULL;
        if (input && screen) {
            int intent = INTENT_RELATIVE_COLORIMETRIC;
            int flags = cmsFLAGS_COPY_ALPHA | cmsFLAGS_BLACKPOINTCOMPENSATION;
            if (print) t = cmsCreateProofingTransform(input,TYPE_RGBA_8,screen,TYPE_RGBA_8,print,
                                        intent,intent,flags | cmsFLAGS_SOFTPROOFING);
            else if (!size) t = cmsCreateTransform(input,TYPE_RGBA_8,screen,TYPE_RGBA_8,intent,flags);
        }
        if (t) {
            cmsDoTransform(t,px,px,(cmsUInt32Number)(length / 4));
            cmsDeleteTransform(t);
        }
        if (screen) cmsCloseProfile(screen);
        if (input) cmsCloseProfile(input);
        if (print) cmsCloseProfile(print);
        return t != NULL;
    }
}
