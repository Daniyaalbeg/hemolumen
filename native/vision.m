// Only upright RGBA buffers cross this boundary. No network, photo identifiers
// or paths are passed to Vision. Each task owns its own requests.
#import <Vision/Vision.h>
#import <CoreImage/CoreImage.h>

static CGImageRef visionImage(const uint8_t *bytes, size_t n, size_t w, size_t h) {
    if (!w || !h || w>32768 || h>32768 || n!=w*h*4) return NULL;
    CGColorSpaceRef cs=CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGDataProviderRef p=CGDataProviderCreateWithData(NULL,bytes,n,NULL);
    CGImageRef im=p&&cs ? CGImageCreate(w,h,8,32,4*w,cs,(CGBitmapInfo)kCGImageAlphaNoneSkipLast,p,NULL,false,kCGRenderingIntentDefault) : NULL;
    if(p) CGDataProviderRelease(p);
    if(cs) CGColorSpaceRelease(cs);
    return im;
}

// Ratio of minor to major eye-axis extents. Find the widest pair of
// landmarks first, so the measurement is invariant to camera roll.
static double aperture(VNFaceLandmarkRegion2D *eye, CGSize size) {
    if(eye.pointCount<6) return -1;
    const CGPoint *p=[eye pointsInImageOfSize:size];
    if (!p) return -1;
    double best=0, dx=0, dy=0;
    for(NSUInteger i=0;i<eye.pointCount;i++) for(NSUInteger j=0;j<i;j++){
        double x=p[i].x-p[j].x,y=p[i].y-p[j].y;
        if (x*x+y*y>best){best=x*x+y*y;dx=x;dy=y;}
    }
    if(best<64) return -1;
    double lo=INFINITY,hi=-INFINITY;
    for(NSUInteger i=0;i<eye.pointCount;i++){
        double q=dx*p[i].y-dy*p[i].x;
        lo=fmin(lo,q); hi=fmax(hi,q);
    }
    return (hi-lo)/best;
}

static inline float lum(const uint8_t *p) { return (p[0]*54+p[1]*183+p[2]*19)/256.f; }

// Normalise high-frequency energy by local gradient strength. A plain
// background should neither win nor drag down a sharply focused face.
static float sharp(const uint8_t *p, int w, int h, CGRect box) {
    int x0=MAX(1,(int)(box.origin.x*w)), x1=MIN(w-1,(int)(CGRectGetMaxX(box)*w));
    int y0=MAX(1,(int)(box.origin.y*h)), y1=MIN(h-1,(int)(CGRectGetMaxY(box)*h));
    double high=0,edge=0,count=0;
    for(int y=y0;y<y1;y++) for(int x=x0;x<x1;x++){
        const uint8_t *a=p+4*(y*w+x);
        double c=lum(a), l=lum(a-4),r=lum(a+4),t=lum(a-w*4),b=lum(a+w*4);
        double grad=(r-l)*(r-l)+(b-t)*(b-t);
        double lap=(4*c-l-r-t-b);
        if(grad>64){high+=fmin(lap*lap,30000);edge+=grad;count++;}
    }
    if(count<5) return 0;
    double ratio=sqrt(high/(edge+count*100));
    return fmin(100,115*ratio)*fmin(1,sqrt(edge/count)/30);
}

int32_t lm_analyse(const uint8_t *px, size_t n, uint64_t w, uint64_t h, int32_t *out, size_t count) {
    @autoreleasepool {
        if(count<10 || w<9 || h<8) return 0;
        CGImageRef im=visionImage(px,n,w,h);
        if(!im) return 0;
        double cells[8][9]={0}, sums[3]={0};
        for(size_t y=0;y<h;y++) for(size_t x=0;x<w;x++){
            const uint8_t *p=px+4*(y*w+x);
            cells[y*8/h][x*9/w]+=lum(p);
            for(int k=0;k<3;k++) sums[k]+=p[k];
        }
        uint64_t hash=0;
        for(int y=0;y<8;y++){
            double last=0;
            for(int x=0;x<9;x++){
                double avg=cells[y][x]/(((x+1)*w+8)/9-(x*w+8)/9);
                if(x && last>avg) hash|=1ull<<(y*8+x-1);
                last=avg;
            }
        }
        for(int k=0;k<3;k++) out[k]=lround(sums[k]/(w*h));
        for(int k=0;k<4;k++) out[3+k]=(hash>>(16*k))&65535;
        float focus=0;
        for(int i=0;i<3;i++) for(int j=0;j<3;j++)
            focus=fmaxf(focus,sharp(px,(int)w,(int)h,CGRectMake(i*.25,j*.25,.5,.5)));
        VNDetectFaceLandmarksRequest *req=[VNDetectFaceLandmarksRequest new];
        VNImageRequestHandler *handler=[[VNImageRequestHandler alloc] initWithCGImage:im options:@{}];
        out[8]=-1; out[9]=0;
        if([handler performRequests:@[req] error:nil]){
            out[8]=(int32_t)req.results.count;
            float area=0;
            for(VNFaceObservation *face in req.results){
                CGRect b=face.boundingBox;
                if(b.size.width*w<55 || face.confidence<0.5) continue;
                double left=aperture(face.landmarks.leftEye,CGSizeMake(w,h));
                double right=aperture(face.landmarks.rightEye,CGSizeMake(w,h));
                if(left>=0 && right>=0 && left<.18 && right<.18) out[9]++;
                if(b.size.width>area){
                    area=b.size.width;
                    b.origin.y=1-CGRectGetMaxY(b);
                    focus=sharp(px,(int)w,(int)h,CGRectInset(b,b.size.width*.1,b.size.height*.12));
                }
            }
        }
        out[7]=lroundf(focus);
        CGImageRelease(im);
        return 1;
    }
}

#import <ImageIO/ImageIO.h>

// Return an upright one-channel alpha plane. Resize only once, when storing
// it in normalized source coordinates, so later crops and rotations are free.
int32_t lm_subject(int32_t people, const uint8_t *px, size_t len, uint64_t w, uint64_t h,
                   uint8_t *out, size_t count) {
    @autoreleasepool {
        size_t side = (size_t)sqrt(count);
        if (!side || side*side != count) return 0;
        CGImageRef image = visionImage(px,len,w,h);
        if (!image) return 0;
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
        CGImageRelease(image);
        CVPixelBufferRef buf = NULL;
        if (people) {
            VNGeneratePersonSegmentationRequest *req = [VNGeneratePersonSegmentationRequest new];
            req.qualityLevel = VNGeneratePersonSegmentationRequestQualityLevelAccurate;
            req.outputPixelFormat = kCVPixelFormatType_OneComponent8;
            if (![handler performRequests:@[req] error:nil]) return 0;
            CVPixelBufferRef mask = req.results.firstObject.pixelBuffer;
            if (!mask) return 0;
            buf = CVPixelBufferRetain(mask);
        } else {
            VNGenerateForegroundInstanceMaskRequest *req = [VNGenerateForegroundInstanceMaskRequest new];
            if (![handler performRequests:@[req] error:nil]) return 0;
            VNInstanceMaskObservation *obs = req.results.firstObject;
            if (!obs.allInstances.count) return 0;
            buf = [obs generateScaledMaskForImageForInstances:obs.allInstances fromRequestHandler:handler error:nil];
        }
        if (!buf) return 0;
        size_t bw = CVPixelBufferGetWidth(buf), bh = CVPixelBufferGetHeight(buf);
        OSType type = CVPixelBufferGetPixelFormatType(buf);
        bool fp = type == kCVPixelFormatType_OneComponent32Float;
        bool ok = bw && bh && (fp || type == kCVPixelFormatType_OneComponent8);
        if (ok && CVPixelBufferLockBaseAddress(buf,kCVPixelBufferLock_ReadOnly) == kCVReturnSuccess) {
            const uint8_t *p = CVPixelBufferGetBaseAddress(buf);
            size_t stride = CVPixelBufferGetBytesPerRow(buf);
            for (size_t y=0; y<side; y++) {
                const uint8_t *row = p + (y*2+1)*bh/(side*2)*stride;
                for (size_t x=0; x<side; x++) {
                    size_t j = (x*2+1)*bw/(side*2);
                    out[y*side+x] = fp ? (uint8_t)lrint(fmax(0,fmin(1,((const float *)row)[j]))*255) : row[j];
                }
            }
            CVPixelBufferUnlockBaseAddress(buf,kCVPixelBufferLock_ReadOnly);
        } else ok = false;
        CVPixelBufferRelease(buf);
        return ok;
    }
}

// Vision uses bottom-left coordinates. Return upright pixel boxes, largest first.
int32_t lm_faces(const uint8_t *px, size_t len, uint64_t w, uint64_t h, int32_t *out, size_t count) {
    @autoreleasepool {
        CGImageRef image = visionImage(px,len,w,h);
        if (!image) return 0;
        VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCGImage:image options:@{}];
        CGImageRelease(image);
        VNDetectFaceRectanglesRequest *req = [VNDetectFaceRectanglesRequest new];
        if (![handler performRequests:@[req] error:nil]) return 0;
        size_t n = 0;
        for (VNFaceObservation *face in req.results) {
            CGRect b = face.boundingBox;
            if (face.confidence < 0.5 || b.size.width*w < 26 || b.size.height*h < 26) continue;
            size_t i = n;
            while (i && out[4*(i-1)+2] < b.size.width*w) {
                if (i < count/4) memcpy(out+4*i,out+4*(i-1),4*sizeof(int32_t));
                i--;
            }
            if (i >= count/4) continue;
            out[4*i] = lround(b.origin.x*w);
            out[4*i+1] = lround((1-CGRectGetMaxY(b))*h);
            out[4*i+2] = lround(b.size.width*w);
            out[4*i+3] = lround(b.size.height*h);
            n = MIN(n+1,count/4);
        }
        return (int32_t)n;
    }
}

// Reference matching uses channel distributions, so a square sampling grid
// needs no letterboxing. ImageIO interprets orientation and embedded profiles.
int32_t lm_reference(const uint8_t *bytes, size_t len, uint8_t *out, size_t count) {
    @autoreleasepool {
        if (!len || count != 512*512*4) return 0;
        NSString *name = [[NSString alloc] initWithBytes:bytes length:len encoding:NSUTF8StringEncoding];
        if (!name) return 0;
        NSURL *url = [NSURL fileURLWithPath:name];
        CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)url,NULL);
        if (!src) return 0;
        NSDictionary *opts = @{(__bridge NSString *)kCGImageSourceCreateThumbnailFromImageAlways:@YES,
                               (__bridge NSString *)kCGImageSourceCreateThumbnailWithTransform:@YES,
                               (__bridge NSString *)kCGImageSourceThumbnailMaxPixelSize:@1024};
        CGImageRef im = CGImageSourceCreateThumbnailAtIndex(src,0,(__bridge CFDictionaryRef)opts);
        CFRelease(src);
        if (!im) return 0;
        CGColorSpaceRef rgb = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
        CGContextRef ctx = CGBitmapContextCreate(out,512,512,8,2048,rgb,(CGBitmapInfo)kCGImageAlphaNoneSkipLast);
        CGColorSpaceRelease(rgb);
        if (ctx) {
            CGContextDrawImage(ctx,CGRectMake(0,0,512,512),im);
            CGContextRelease(ctx);
        }
        CGImageRelease(im);
        return ctx != NULL;
    }
}
