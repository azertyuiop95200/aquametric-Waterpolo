L={}
L[0]="? x x x x x x x x x x x ? x ? x x x x ? x x ? x"
L[1]="B3 x x x ? A11 x x B8 x ? x x ? x x A4 x ? B12 A4 A4 B12 x"
L[2]="x A3 A4 x ? x x x B10 ? A2 x ? ? x A3 A11 ? x ? A3 A3 x A3"
L[3]="x x x x A3 x x A3 x A3 A3 A3 A3 A3 x x x x A3 A3 A3 x x A2"
L[4]="? A11 A3 A3 x x x A11 A3 x A3 x A3 B10 A7 x A3 A3 A3 A3 A3 ? x x"
L[5]="A3 B8 B8 x x A3 A3 B10 A3 A3 B8 x A11 B8 A3 B2 ? B10 x x ? x B10 x"
L[6]="x A7 x x A3 A3 B8 x A7 ? x ? x x ? x B10 A5 x x x x x x"
L[7]="? x x x x B10 B12 B10 B8 A7 A12 x A12 ? B12 A3 ? A7 A12 x x ? A11 x"
L[8]="x x x B8 A3 x x x B10 x x B10 B8 A5 x x B5 x A5 B8 x x A5 A12"
L[9]="B5 B10 ? x ? B8 x A3 x A5 x B2 x x B8 x B8 x x A12 x ? x B8"
import numpy as np
Y=[]
for p in range(10):
    v=L[p].split();assert len(v)==24,(p,len(v));Y+=v
np.save('/tmp/num/Y10_sorted.npy',np.array(Y))
