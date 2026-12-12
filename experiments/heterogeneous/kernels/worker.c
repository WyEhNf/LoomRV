/* Independent output intervals of the project's original RV32IM kernels.
   The input region is cacheable and read-only; output and synchronization
   bypass both private D-caches. No host computes any DUT result. */
typedef unsigned word;
extern int multiply(int,int);
int worker(void) {
    const volatile word *args=(const volatile word *)0x000e0000;
    const int *a=(const int *)0x07000000,*b=(const int *)0x07080000;
    volatile word *out=(volatile word *)0x08000000;
    word op=args[0],n=args[1],lo=args[2],hi=args[3];
    if(op==3){out[0]=0x89abcdef;out[1]=1;return 7;}
    if(op==4){
        word flag;
        do{flag=out[1];}while(flag!=1);
        out[2]=out[flag-1]^0x13579bdf;
        return 13;
    }
    for(word i=lo;i<hi;++i){
        if(op==0)out[i]=(word)multiply(a[i],b[i]);
        else if(op==1)out[i]=(word)a[i]+(word)b[i];
        else if(i==0 || i+1==n)out[i]=0;
        else{
            int x=a[i-1],y=a[i],z=a[i+1];
            int m=x<y?(y<z?y:(z<x?x:z)):(x<z?x:(z<y?y:z));
            out[i]=(word)m;
        }
    }
    return 0;
}
