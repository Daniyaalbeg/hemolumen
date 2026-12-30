// Narrow Foundation bridge for sidecar metadata. Only read XML from a
// bounded in-memory buffer and never resolve a DTD or an external entity.
#import <Foundation/Foundation.h>
#import <Vision/Vision.h>

static int32_t emit(NSDictionary *dict, uint8_t *output, size_t cap) {
    NSData *data = [NSJSONSerialization dataWithJSONObject:dict options:0 error:nil];
    if (!data.length || data.length > cap || data.length > INT32_MAX) return -1;
    memcpy(output, data.bytes, data.length);
    return (int32_t)data.length;
}

int32_t lm_read_xmp(const uint8_t *input, size_t n, uint8_t *out, size_t cap) {
    @autoreleasepool {
        if (!n || n > 4194304) return -1;
        NSString *text = [[NSString alloc] initWithBytes:input length:n encoding:NSUTF8StringEncoding];
        if (!text || [text containsString:@"<!DOCTYPE"] || [text containsString:@"<!ENTITY"]) return -1;
        NSXMLDocument *doc = [[NSXMLDocument alloc] initWithXMLString:text
            options:NSXMLNodeLoadExternalEntitiesNever error:nil];
        if (!doc.rootElement || doc.DTD) return -1;
        // Match namespace URIs, independent of the prefix chosen by the editor.
        NSString *xmp = @"http://ns.adobe.com/xap/1.0/";
        NSString *dc = @"http://purl.org/dc/elements/1.1/";
        NSString *rdf = @"http://www.w3.org/1999/02/22-rdf-syntax-ns#";
        NSMutableArray *values = [NSMutableArray array], *words = [NSMutableArray array];
        for (NSXMLNode *node = doc.rootElement; node; node = node.nextNode) {
            if (node.kind != NSXMLElementKind) continue;
            for (NSXMLNode *attr in ((NSXMLElement *)node).attributes)
                if ([attr.localName isEqual:@"Rating"] && [attr.URI isEqual:xmp]) [values addObject:attr];
            if ([node.localName isEqual:@"Rating"] && [node.URI isEqual:xmp]) [values addObject:node];
            NSXMLNode *subject = node.parent.parent;
            if ([node.localName isEqual:@"li"] && [node.URI isEqual:rdf] &&
                [subject.localName isEqual:@"subject"] && [subject.URI isEqual:dc]) [words addObject:node];
            if (values.count > 1 || words.count > 512) return -1;
        }
        if (!values.count && !words.count) return -1;
        NSInteger stars = -1;
        if (values.count) {
            NSString *s = [[values.firstObject stringValue] stringByTrimmingCharactersInSet:
                           NSCharacterSet.whitespaceAndNewlineCharacterSet];
            if (s.length != 1 || [s characterAtIndex:0] < '0' || [s characterAtIndex:0] > '5') return -1;
            stars = s.integerValue;
        }
        NSMutableOrderedSet *tags = [NSMutableOrderedSet orderedSet];
        for (NSXMLNode *node in words) {
            NSString *value = [node.stringValue stringByTrimmingCharactersInSet:
                               NSCharacterSet.whitespaceAndNewlineCharacterSet];
            if (value.length > 512) return -1;
            if (value.length) [tags addObject:value];
        }
        return emit(@{@"stars": @(stars), @"tags": tags.array}, out, cap);
    }
}

// Vision revision 2 produces a normalised 768-element descriptor. Store a
// compact signed approximation for offline nearest-neighbour searches.
static BOOL descriptor(CGImageRef image, uint8_t *out) {
    VNGenerateImageFeaturePrintRequest *request = [VNGenerateImageFeaturePrintRequest new];
    request.revision = VNGenerateImageFeaturePrintRequestRevision2;
    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
    if (![handler performRequests:@[request] error:nil]) return NO;
    VNFeaturePrintObservation *value = request.results.firstObject;
    NSData *data = value.data;
    if (value.elementType != VNElementTypeFloat || value.elementCount != 768 || data.length != 768*sizeof(float)) return NO;
    const float *p = data.bytes;
    float peak = 0;
    for (int i=0; i<768; i++) peak = fmaxf(peak, fabsf(p[i]));
    if (!(peak > 0) || !isfinite(peak)) return NO;
    for (int i=0; i<768; i++) out[i] = 128 + lroundf(127*p[i]/peak);
    return YES;
}

int32_t lm_tags(const uint8_t *pixels, size_t n, uint64_t w, uint64_t h, uint8_t *out, size_t cap, uint8_t *prints, size_t room) {
    @autoreleasepool {
        if (!w || !h || w > 2048 || h > 2048 || n != w*h*4) return -1;
        CGColorSpaceRef cs = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGDataProviderRef p = CGDataProviderCreateWithData(NULL, pixels, n, NULL);
        CGImageRef im = p && cs ? CGImageCreate(w,h,8,32,4*w,cs,(CGBitmapInfo)kCGImageAlphaNoneSkipLast,p,NULL,false,kCGRenderingIntentDefault) : NULL;
        if (p) CGDataProviderRelease(p);
        if (cs) CGColorSpaceRelease(cs);
        if (!im) return -1;
        VNClassifyImageRequest *classify = [VNClassifyImageRequest new];
        VNDetectFaceRectanglesRequest *faces = [VNDetectFaceRectanglesRequest new];
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:im options:@{}];
        BOOL ok = [handler performRequests:@[classify, faces] error:nil];
        if (ok && room) {
            ok = room == 1 + 9*768 && descriptor(im, prints+1);
            if (ok) {
                // Stable numbering for multi-person photos, left to right.
                NSArray *ordered = [faces.results sortedArrayUsingComparator:^NSComparisonResult(
                    VNFaceObservation *a, VNFaceObservation *b) {
                    return [@(CGRectGetMidX(a.boundingBox)) compare:@(CGRectGetMidX(b.boundingBox))];
                }];
                for (VNFaceObservation *face in ordered) {
                    if (prints[0] == 8) break;
                    CGRect f = face.boundingBox;
                    CGRect box = CGRectMake(f.origin.x*w, (1-CGRectGetMaxY(f))*h, f.size.width*w, f.size.height*h);
                    if (MIN(box.size.width,box.size.height) < 24) continue;
                    CGImageRef crop = CGImageCreateWithImageInRect(im,CGRectIntegral(box));
                    if (!crop) continue;
                    if (descriptor(crop, prints+1+768*(1+prints[0]))) prints[0]++;
                    CGImageRelease(crop);
                }
            }
        }
        CGImageRelease(im);
        if (!ok) return -1;
        NSMutableArray *tags = [NSMutableArray array];
        for (VNClassificationObservation *entry in classify.results) {
            if (entry.confidence < .25 || tags.count >= 12) continue;
            [tags addObject:[entry.identifier stringByReplacingOccurrencesOfString:@"_" withString:@" "]];
        }
        if (faces.results.count) [tags addObject:@"people"];
        return emit(@{@"tags": tags, @"faces": @(faces.results.count)}, out, cap);
    }
}
