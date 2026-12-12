"""Compare both measured assignments of every unequal two-program pair."""
import itertools,json,statistics
from build_model import EVIDENCE,save,sha
from run_cluster import BENCH,cost
from summarize import csvfile
def main():
    tag="Big-Little-p0-shared";out=EVIDENCE/"runs"/tag;model=json.loads((EVIDENCE/"models"/(tag+".json")).read_text())
    rec={};raw={}
    for a,b in itertools.product(BENCH,repeat=2):
        path=out/("pair-"+a+"-"+b+".json");v=json.loads(path.read_text());assert v["pass"] and v["exe_sha256"]==model["exe_sha256"]
        assert [(x["core"],x["name"]) for x in v["measurement"]["jobs"]]==[(0,a),(1,b)]
        rec[a,b]=v["measurement"]["cycles"];raw[a,b]=sha(path)
    rows=[];choice=0
    for a,b in itertools.combinations(BENCH,2):
        pred=[max(cost("Big",a),cost("Little",b)),max(cost("Big",b),cost("Little",a))]
        actual=[rec[a,b],rec[b,a]];pi=0 if pred[0]<=pred[1] else 1;mi=0 if actual[0]<=actual[1] else 1
        correct=actual[pi]==min(actual);choice+=int(correct)
        rows.append({"a":a,"b":b,"pred_A_big":pred[0],"pred_B_big":pred[1],"measured_A_big":actual[0],"measured_B_big":actual[1],
                     "predicted_big_job":[a,b][pi],"measured_best_big_job":[a,b][mi],"prediction_picks_best":correct,"worse_over_better":max(actual)/min(actual),
                     "evidence_A_big":raw[a,b],"evidence_B_big":raw[b,a]})
    csvfile(EVIDENCE/"tables"/"ordered-pair-comparisons.csv",list(rows[0]),rows)
    result={"topology":tag,"ordered_measurements":len(rec),"distinct_unequal_pairs":len(rows),"solo_cost_model_selects_best":choice,
            "largest_assignment_ratio":max(r["worse_over_better"] for r in rows),"median_assignment_ratio":statistics.median(r["worse_over_better"] for r in rows),
            "equal_pair_cycles":{w:rec[w,w] for w in BENCH}}
    save(EVIDENCE/"tables"/"pair-summary.json",result);print(result)
if __name__=="__main__":main()
