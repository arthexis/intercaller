/* Experimental binary SELECT implementation. No change to the compiler
 * or installed runtime. Non-binary SELECT is delegated to stock. */
#include <stdint.h>
#include <limits.h>

static uint32_t select32(uint32_t value, uint32_t mask) {
    uint32_t out = 0, bit = 1;
    while (mask) {
        uint32_t low = mask & (0u-mask);
        out |= (0u-(uint32_t)((value & low)!=0)) & bit;
        mask &= mask-1;
        bit <<= 1;
    }
    return out;
}

#ifdef SELECT_SELFTEST
#include <stdio.h>
#include <stdlib.h>
static uint32_t reference(uint32_t value, uint32_t mask) {
    uint32_t out=0;
    unsigned j=0;
    for (unsigned i=0;i<32;++i)
        if ((mask>>i)&1u) out |= ((value>>i)&1u)<<j++;
    return out;
}
static uint32_t state=0x52434621u;
static uint32_t next(void) {
    state ^= state<<13; state ^= state>>17; state ^= state<<5;
    return state;
}
static void check(uint32_t value,uint32_t mask) {
    if (reference(value,mask)!=select32(value,mask)) abort();
}
int main(void) {
    for (unsigned i=0;i<256;++i)
        for (unsigned j=0;j<256;++j) check(i,j);
    for (unsigned i=0;i<1000000;++i) {
        uint32_t v=next(),m=next();
        check(v,m);
        check(v,0); check(v,UINT32_MAX);
        check(v,0x55555555u); check(v,0xaaaaaaaau);
    }
    puts("5065536 checks passed");
    return 0;
}
#else
extern int ick_Base;
extern unsigned int __real_ick_iselect(unsigned int,unsigned int);
unsigned int __wrap_ick_iselect(unsigned int value,unsigned int mask) {
#if UINT_MAX == UINT32_MAX
    if (ick_Base==2) return select32(value,mask);
#endif
    return __real_ick_iselect(value,mask);
}
#endif
