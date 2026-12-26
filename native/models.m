// Core ML owns device scheduling. Blood supplies a single bounded, upright
// RGBA tile and consumes class indices or generated pixels. No file API here
// accepts an image path. Keep only the last network hot between requests.
#import <CoreML/CoreML.h>
#import <CoreVideo/CoreVideo.h>
#import <Foundation/Foundation.h>

static NSURL *modelURL(NSString *name) {
    NSString *override = NSProcessInfo.processInfo.environment[@"HEMOLUMEN_MODELS"];
    NSString *base = override ?: [NSHomeDirectory() stringByAppendingPathComponent:
                                 @"Library/Application Support/Hemolumen/Models/v1"];
    return [[NSURL fileURLWithPath:base isDirectory:YES]
            URLByAppendingPathComponent:[name stringByAppendingString:@".mlmodelc"]];
}

static id<MLFeatureProvider> predict(NSString *name, NSDictionary *input) {
    static NSCache<NSString *, MLModel *> *cache;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        cache = [NSCache new];
        cache.countLimit = 1;
    });
    @synchronized (cache) {
        CFAbsoluteTime start = CFAbsoluteTimeGetCurrent();
        NSError *error = nil;
        // NSCache can evict the last graph under memory pressure. Hold a
        // strong reference for this prediction only, including on a hit.
        MLModel *model = [cache objectForKey:name];
        BOOL cold = model == nil;
        if (cold) {
            [cache removeAllObjects];
            MLModelConfiguration *config = [MLModelConfiguration new];
            // The legacy BiSeNet NN graph fails with .all on M4 Pro.
            config.computeUnits = [name isEqual:@"FaceParsing"] ? MLComputeUnitsCPUAndGPU : MLComputeUnitsAll;
            if (getenv("HEMOLUMEN_ML_CPU")) config.computeUnits = MLComputeUnitsCPUOnly;
            model = [MLModel modelWithContentsOfURL:modelURL(name) configuration:config error:&error];
            if (model) [cache setObject:model forKey:name];
        }
        MLDictionaryFeatureProvider *inputs = model ?
            [[MLDictionaryFeatureProvider alloc] initWithDictionary:input error:&error] : nil;
        id<MLFeatureProvider> result = inputs ? [model predictionFromFeatures:inputs error:&error] : nil;
        if (getenv("HEMOLUMEN_ML_TRACE"))
            fprintf(stderr,"Core ML %s %s %.1f ms %s\n",name.UTF8String,cold?"cold":"warm",
                    1000*(CFAbsoluteTimeGetCurrent()-start),result?"ok":(error.localizedDescription.UTF8String ?: "failed"));
        return result;
    }
}

static MLFeatureValue *imageValue(const uint8_t *src, size_t side, BOOL mono) {
    CVPixelBufferRef buffer = NULL;
    OSType fmt = mono ? kCVPixelFormatType_OneComponent8 : kCVPixelFormatType_32BGRA;
    if (CVPixelBufferCreate(NULL,side,side,fmt,(__bridge CFDictionaryRef)@{
        (__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey:@{}
    }, &buffer) != kCVReturnSuccess) return nil;
    MLFeatureValue *value = nil;
    if (CVPixelBufferLockBaseAddress(buffer,0) == kCVReturnSuccess) {
        uint8_t *base = CVPixelBufferGetBaseAddress(buffer);
        for (size_t y=0; y<side; y++) {
            uint8_t *dst = base + y*CVPixelBufferGetBytesPerRow(buffer);
            if (mono) memcpy(dst,src+y*side,side);
            else for (size_t x=0; x<side; x++) {
                const uint8_t *p=src+4*(y*side+x);
                dst[4*x]=p[2]; dst[4*x+1]=p[1]; dst[4*x+2]=p[0]; dst[4*x+3]=255;
            }
        }
        CVPixelBufferUnlockBaseAddress(buffer,0);
        value = [MLFeatureValue featureValueWithPixelBuffer:buffer];
    }
    CVPixelBufferRelease(buffer);
    return value;
}

int32_t lm_labels(int32_t face, const uint8_t *px, size_t n, uint8_t *labels, size_t count) {
    @autoreleasepool {
        size_t side = face ? 512 : 256;
        if (n != 512*512*4 || count != side*side) return 0;
        MLFeatureValue *image = imageValue(px,512,NO);
        if (!image) return 0;
        id<MLFeatureProvider> result = face ? predict(@"FaceParsing",@{@"input":image}) :
                                             predict(@"Landscape",@{@"image":image});
        MLMultiArray *a = [result featureValueForName:face ? @"argmax_out" : @"labels"].multiArrayValue;
        if (a.count != (NSInteger)count || a.shape.count != 3 ||
            a.shape[1].unsignedLongValue != side || a.shape[2].unsignedLongValue != side ||
            a.dataType != (face ? MLMultiArrayDataTypeFloat32 : MLMultiArrayDataTypeInt32)) return 0;
        __block BOOL ok = NO;
        [a getMutableBytesWithHandler:^(void *bytes, NSInteger size, NSArray<NSNumber *> *strides) {
            size_t row = strides[1].unsignedLongValue, col = strides[2].unsignedLongValue;
            if (size <= 0 || (row+col)*(side-1) >= (size_t)size/4) return;
            for (size_t y=0; y<side; y++) for (size_t x=0; x<side; x++) {
                size_t i = row*y+col*x;
                float v = face ? ((float *)bytes)[i] : (float)((int32_t *)bytes)[i];
                if (!(v >= 0 && v < (face ? 19 : 150))) return;
                labels[y*side+x] = (uint8_t)v;
            }
            ok = YES;
        }];
        return ok;
    }
}

int32_t lm_generate(const uint8_t *px, size_t len, const uint8_t *matte, size_t n, uint8_t *out, size_t count) {
    @autoreleasepool {
        if (n != 800*800 || len != n*4 || count != len) return 0;
        MLFeatureValue *image = imageValue(px,800,NO), *mask = imageValue(matte,800,YES);
        if (!image || !mask) return 0;
        id<MLFeatureProvider> result = predict(@"LaMa",@{@"image":image,@"mask":mask});
        CVPixelBufferRef buffer = [result featureValueForName:@"output"].imageBufferValue;
        if (!buffer || CVPixelBufferGetWidth(buffer)!=800 || CVPixelBufferGetHeight(buffer)!=800 ||
            CVPixelBufferGetPixelFormatType(buffer)!=kCVPixelFormatType_32BGRA ||
            CVPixelBufferLockBaseAddress(buffer,kCVPixelBufferLock_ReadOnly)!=kCVReturnSuccess) return 0;
        const uint8_t *base = CVPixelBufferGetBaseAddress(buffer);
        for (size_t y=0; y<800; y++) for (size_t x=0; x<800; x++) {
            const uint8_t *p = base+y*CVPixelBufferGetBytesPerRow(buffer)+4*x;
            size_t i = 4*(y*800+x);
            out[i]=p[2]; out[i+1]=p[1]; out[i+2]=p[0]; out[i+3]=255;
        }
        CVPixelBufferUnlockBaseAddress(buffer,kCVPixelBufferLock_ReadOnly);
        return 1;
    }
}
