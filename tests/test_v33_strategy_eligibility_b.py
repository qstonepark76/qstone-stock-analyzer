import unittest
from v33_strategy_eligibility_b import decide,digest,exception_policy
from v33_official_score_contract import aggregate,combine
def row(t,a,b):
    x=aggregate({"x":{"weight":100,"points":a,"policy_zero":False}})
    y=aggregate({"y":{"weight":100,"points":b,"policy_zero":False}})
    return {"ticker":t,"name":t,"base":x,"leading":y,"combined":combine(x,y)}
def certificates(rows):
    p={}
    for r in rows:
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                if z["points"] is not None:p[r["ticker"],f,k]={"slot_sha256":digest(z),**dict.fromkeys(("formula","origin","timing","hierarchy","peer_dependencies"),True)}
    return p
class Admission(unittest.TestCase):
    def test_independent_strategy(self):
        rows=[row("A",80,90),row("B",90,None),row("C",None,95)]
        status,ranks=decide(rows,certificates(rows),{"base":True,"leading":True},set(),[])
        self.assertEqual([x["ticker"] for x in ranks["base"]],["B","A"])
        self.assertEqual([x["ticker"] for x in ranks["leading"]],["C","A"])
        self.assertEqual([x["ticker"] for x in ranks["combined"]],["A"])
    def test_missing_proof_and_shared_gate(self):
        rows=[row("A",80,90),row("B",70,75)];p=certificates(rows)
        del p["A","base","x"];p["B","leading","y"]["peer_dependencies"]=False
        _,ranks=decide(rows,p,{"base":True,"leading":True},set(),[])
        self.assertEqual([x["ticker"] for x in ranks["base"]],["B"])
        self.assertEqual([x["ticker"] for x in ranks["leading"]],["A"])
        self.assertEqual(ranks["combined"],[])
        _,ranks=decide(rows,certificates(rows),{"base":False,"leading":True},set(),[])
        self.assertEqual(ranks["base"],[]);self.assertEqual(len(ranks["leading"]),2)
    def test_exception_policy_keeps_real_errors(self):
        rows=[row("A",80,90)]
        rows[0]["base"]["detail"]["x"]["alternative_metric"]="approved proxy"
        issues=[{"ticker":"A","family":"base","slot":"x","reason":k} for k in ("fallback_higher_priority_admission_review","exact_source_time_review","formula_difference")]
        keep,accepted=exception_policy(rows,issues)
        self.assertEqual(len(accepted),1)
        self.assertEqual(accepted[0]["status"],"accepted_by_user_policy_not_independently_verified")
        self.assertEqual({x["reason"] for x in keep},{"exact_source_time_review","formula_difference"})
        _,ranks=decide(rows,{},{"base":True,"leading":True},set(),keep)
        self.assertEqual(ranks["base"],[])
    def test_exact_hash_tie_and_local_issue(self):
        rows=[row("A",80,90),row("B",80,90),row("C",70,75)]
        p=certificates(rows);p["C","base","x"]["slot_sha256"]="bad"
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),[{"ticker":"C","family":"leading","slot":"y","reason":"source"}])
        self.assertEqual([x["ticker"] for x in rr["base"]],["A","B"])
        self.assertEqual(rr["base"][0]["grade"],rr["base"][1]["grade"])
        self.assertEqual(rr["base"][0]["top_pct"],50)
if __name__=="__main__":unittest.main()
