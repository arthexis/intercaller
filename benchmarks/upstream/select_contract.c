/* Differential test of actual linked stock SELECT and candidate wrapper. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>
int ick_Base=2, ick_Small_digits=16, ick_Large_digits=32, ick_lineno=1;
extern unsigned int __real_ick_iselect(unsigned int,unsigned int);
extern unsigned int __wrap_ick_iselect(unsigned int,unsigned int);
static uint32_t seed=0x76543210u;
static uint32_t next(void) { seed^=seed<<13; seed^=seed>>17; seed^=seed<<5; return seed; }
static unsigned long checks;
static uint32_t oracle(uint32_t v,uint32_t m) {
    uint32_t r=0; unsigned j=0;
    for(unsigned i=0;i<32;++i) if ((m>>i)&1u) r|=((v>>i)&1u)<<j++;
    return r;
}
static void check(uint32_t v,uint32_t m) {
    unsigned a=__real_ick_iselect(v,m), b=__wrap_ick_iselect(v,m);
    if(a!=b || (ick_Base==2 && a!=oracle(v,m))) {
        fprintf(stderr,"base %d value %u mask %u stock %u candidate %u\n",ick_Base,v,m,a,b);
        abort();
    }
    ++checks;
}
int main(void) {
    static const int sizes[]={0,0,16,10,8,6,6,5};
    for(unsigned i=0;i<256;++i) for(unsigned j=0;j<256;++j) check(i,j);
    for(unsigned density=0; density<=32; ++density) {
        for(unsigned sample=0; sample<4096; ++sample) {
            uint32_t mask=0;
            unsigned chosen=0;
            while(chosen<density) {
                uint32_t bit=1u<<(next()%32);
                if(!(mask&bit)) {mask|=bit; ++chosen;}
            }
            check(next(),mask); check(0,mask); check(UINT32_MAX,mask);
        }
    }
    for(unsigned i=0;i<1000000;++i) { uint32_t v=next(),m=next(); check(v,m); }
    for(ick_Base=3;ick_Base<=7;++ick_Base) {
        uint64_t limit=1;
        ick_Small_digits=sizes[ick_Base]; ick_Large_digits=2*ick_Small_digits;
        for(int i=0;i<ick_Large_digits;++i) limit*=ick_Base;
        for(unsigned i=0;i<100000;++i) {
            uint32_t v=next()%limit,m=next()%limit;
            check(v,m); check(v,0); check(v,(uint32_t)(limit-1));
        }
    }
    printf("%lu stock/candidate SELECT comparisons passed (bases 2..7)\n",checks);
    return 0;
}
