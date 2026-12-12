"""Offline integer assignment of known independent jobs using isolated costs.
The in-silicon work sequencer remains unchanged; expose offline solve time and
the optimizer gap. No observed batch duration is an input to the optimization.
"""
import hashlib,json,math,time
from collections import Counter
from build_model import EVIDENCE,save,sha
def balanced(cores,front,counts):
    from run_cluster import BENCH,cost
    import numpy as np
    from scipy.optimize import milp,Bounds,LinearConstraint
    import scipy
    n=len(cores);k=len(BENCH);f=BENCH.index(front);idx=min(range(n),key=lambda i:cost(cores[i],front))
    isolated=[[cost(c,w) for w in BENCH] for c in cores]
    spec={"profiles":list(cores),"programs":BENCH,"front":front,"counts":list(counts),"isolated":isolated,"restart_estimate":7,
          "method_sha256":sha(__import__("pathlib").Path(__file__)),"scipy":scipy.__version__}
    digest=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()
    fn=EVIDENCE/"offline-assignments"/(digest+".json")
    if fn.is_file():return json.loads(fn.read_text())["lanes"]
    start=time.perf_counter();v=n*k+1;matrix=[];low=[];high=[]
    def add(a,l,h):matrix.append(a);low.append(l);high.append(h)
    for j in range(k):
        a=np.zeros(v);a[j:n*k:k]=1;add(a,counts[j],counts[j])
    service=[]
    for i in range(n):
        a=np.zeros(v);a[i*k:i*k+k]=[x+7 for x in isolated[i]];service.append(a.copy());a[-1]=-1;add(a,-np.inf,0)
    for i in range(1,n):
        if cores[i]==cores[i-1] and i!=idx and i-1!=idx:add(service[i]-service[i-1],-np.inf,0)
    lower=np.zeros(v);lower[idx*k+f]=1;upper=np.array(list(counts)*n+[np.inf]);obj=np.zeros(v);obj[-1]=1
    result=milp(obj,integrality=[1]*(v-1)+[0],bounds=Bounds(lower,upper),constraints=LinearConstraint(matrix,low,high),
                options={"time_limit":20.0,"mip_rel_gap":0.0005})
    if result.x is None:raise RuntimeError(str(result.message))
    quantity=np.rint(result.x[:-1].reshape(n,k)).astype(int)
    assert np.all(quantity>=0) and list(quantity.sum(axis=0))==list(counts) and quantity[idx,f]>=1
    lanes=[]
    for i,row in enumerate(quantity):
        local=list(row)
        if i==idx:local[f]-=1
        ordered=sorted([w for j,w in enumerate(BENCH) for _ in range(local[j])],key=lambda w:(-isolated[i][BENCH.index(w)],w))
        lanes.append(([front] if i==idx else [])+ordered)
    max_predicted=max(sum((isolated[i][j]+7)*int(quantity[i,j]) for j in range(k)) for i in range(n))
    save(fn,{"inputs":spec,"lanes":lanes,"solver_status":int(result.status),"solver_message":result.message,"mip_gap":result.mip_gap,
             "predicted_max_lane_cost":max_predicted,"lower_bound":result.mip_dual_bound,"solve_seconds":time.perf_counter()-start})
    return lanes
