#define MULTITHREAD 0
#define OVEROPUSED 1
#include "abcess.h"
#include <assert.h>
#include <stdint.h>
int ick_Base=2, ick_Small_digits=16, ick_Large_digits=32;
unsigned int ick_Max_small=65535u, ick_Max_large=UINT32_MAX;
int ick_lineno=1, ick_wimp_mode=1, ick_instapipe=0;
const char *ick_globalargv0="stash-contract";
static ick_type32 get_a(ick_type32 v) { return v+1; }
static ick_type32 get_b(ick_type32 v) { return v+2; }
static void set_a(ick_type32 v, void(*f)()) {(void)v;(void)f;}
static void set_b(ick_type32 v, void(*f)()) {(void)v;(void)f;}
int main(void) {
    unsigned i, round;
    ick_type16 a=0,b=0;
    ick_type32 wide=0;
    ick_overop ops[2]={{get_a,set_a},{get_b,set_b}};
    ick_overop wideops[1]={{get_b,set_b}};
    ick_stashinit();
    for (round=0; round<3; ++round) {
        for (i=0;i<100;++i) {
            a=i; b=i+100; wide=0xf0000000u+i;
            ops[0].get=get_a; ops[0].set=set_a;
            wideops[0].get=get_b;
            ick_stash(ick_ONESPOT,0,&a,ops);
            ick_stash(ick_TWOSPOT,0,&wide,wideops);
            ick_stash(ick_ONESPOT,1,&b,ops);
        }
        for (i=100;i>0;--i) {
            ops[0].get=get_b; ops[0].set=set_b; a=999;
            ick_retrieve(&a,ick_ONESPOT,0,0,ops);
            assert(a==i-1 && ops[0].get==get_a && ops[0].set==set_a);
            wide=0; wideops[0].get=get_a;
            ick_retrieve(&wide,ick_TWOSPOT,0,0,wideops);
            assert(wide==0xf0000000u+i-1 && wideops[0].get==get_b);
            b=777; ops[1].get=get_a;
            ick_retrieve(&b,ick_ONESPOT,1,1,ops);
            assert(b==777 && ops[1].get==get_a);
        }
        assert(ick_first==NULL);
        a=42; ick_stash(ick_ONESPOT,0,&a,NULL); a=9;
        ick_retrieve(&a,ick_ONESPOT,0,0,ops);
        assert(a==42 && ops[0].get==NULL && ops[0].set==NULL);
    }
    ick_stashinit();
    assert(ick_first==NULL);
    puts("stash contract passed");
    return 0;
}
