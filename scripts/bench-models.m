// Measure the exact host bridge, including pixel copies but excluding RAW
// development. No user library or camera files are needed. See docs/ml.md.
#import <Foundation/Foundation.h>

extern int32_t lm_reference(const uint8_t *, size_t, uint8_t *, size_t);
extern int32_t lm_labels(int32_t, const uint8_t *, size_t, uint8_t *, size_t);
extern int32_t lm_generate(const uint8_t *, size_t, const uint8_t *, size_t, uint8_t *, size_t);

static uint8_t source[512*512*4], large[800*800*4], mask[800*800], output[800*800*4];

static int compare(const void *a, const void *b) {
    double x = *(const double *)a, y = *(const double *)b;
    return (x > y) - (x < y);
}

int main(int argc, const char **argv) {
    @autoreleasepool {
        const char *file = argc > 1 ? argv[1] : "tests/photos/approved/2414.ARW.jpg";
        if (!lm_reference((const uint8_t *)file,strlen(file),source,sizeof(source))) return 1;
        for (int y=0; y<800; y++) for (int x=0; x<800; x++) {
            memcpy(large+4*(y*800+x),source+4*((y*512/800)*512+x*512/800),4);
            mask[y*800+x] = (abs(x-400)<80 && abs(y-400)<80) ? 255 : 0;
        }
        const char *names[] = {"Landscape","FaceParsing","LaMa"};
        printf("Core ML %s\n",getenv("HEMOLUMEN_ML_CPU") ? "CPU" : "default scheduling");
        for (int k=0; k<3; k++) {
            double ms[6];
            for (int i=0; i<6; i++) {
                @autoreleasepool {
                    double t = NSProcessInfo.processInfo.systemUptime;
                    int ok = k == 2 ? lm_generate(large,sizeof(large),mask,sizeof(mask),output,sizeof(output))
                                     : lm_labels(k,source,sizeof(source),output,k ? 512*512 : 256*256);
                    if (!ok) { fprintf(stderr,"Could not run %s\n",names[k]); return 2; }
                    ms[i] = (NSProcessInfo.processInfo.systemUptime-t)*1000;
                }
            }
            qsort(ms+1,5,sizeof(double),compare);
            printf("%s first %.1f ms, warm median %.1f ms\n",names[k],ms[0],ms[3]);
        }
    }
    return 0;
}
