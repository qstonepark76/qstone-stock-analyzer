import unittest
from v33_strategy_eligibility_b import decide,digest,exception_policy,quarantine_ratings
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
    def test_missing_data_not_ineligible_and_partial_points_not_rescaled(self):
        rows=[row("A",80,90),row("B",90,None),row("C",None,95)]
        rows[0]["base"]=aggregate({"x":{"weight":60,"points":48,"policy_zero":False},"missing":{"weight":40,"points":None,"policy_zero":False}})
        rows[0]["combined"]=combine(rows[0]["base"],rows[0]["leading"])
        missing=[{"ticker":"A","family":"base","slot":"missing","reason":"missing_actual_source"},{"ticker":"B","family":"leading","slot":"y","reason":"missing_actual_source"}]
        status,rr=decide(rows,certificates(rows),{"base":True,"leading":True},set(),missing)
        self.assertTrue(status["A"]["combined"]["eligible"])
        self.assertTrue(status["B"]["leading"]["eligible"])
        self.assertFalse(status["B"]["leading"]["ranking_ready"])
        self.assertEqual(rr["base"][1]["score"],48)
        self.assertEqual(rr["base"][1]["coverage"],60)
        self.assertEqual(rr["base"][1]["score_basis"],"observed_weighted_points_only")
        self.assertAlmostEqual(rr["combined"][0]["score"],64.8)
        status,rr=decide(rows,certificates(rows),{"base":True,"leading":True},set(),missing+[{"ticker":"A","family":"base","slot":"x","reason":"formula_difference"}])
        self.assertFalse(status["A"]["base"]["eligible"])
        self.assertTrue(status["A"]["leading"]["eligible"])
        self.assertFalse(status["A"]["combined"]["eligible"])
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
    def test_policy_source_acceptance_distinct_from_independent_proof(self):
        rows=[row("A",80,90)];p=certificates(rows)
        del p["A","base","x"]
        q={("A","base","x"):{"slot_sha256":digest(rows[0]["base"]["detail"]["x"]),"status":"policy_accepted_basic_checks_passed_not_independent_certificate"}}
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),[],q)
        self.assertEqual(len(rr["combined"]),1)
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),[{"ticker":"A","family":"base","slot":"x","reason":"exact_source_time_review"}],q)
        self.assertEqual(rr["combined"],[])
        q["A","base","x"]["slot_sha256"]="tampered"
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),[],q)
        self.assertEqual(rr["base"],[])
    def test_basic_source_checks(self):
        from v33_exception_source_policy import check
        from datetime import date,datetime,timezone
        t="000150";ref="https://navercomp.wisereport.co.kr/v3/company/c1010001.aspx?cmp_cd="+t
        z={"points":1.0,"weight":2,"source_ref":ref,"policy_zero":False,"evidence":{"value":2.25,"provider_rating":4.0,"date":"2026-11-30","retrieved_at":"2026-12-03T08:00:00+00:00","source_ref":ref,"basis":"published 1-5 mapped to 0-3"}}
        args=(date(2026,12,2),datetime(2026,12,3,9,tzinfo=timezone.utc),{}, {},[],False)
        self.assertEqual(check(t,"rating",z,*args)[1],[])
        z["evidence"]["provider_rating"]=8
        self.assertIn("rating_unit_mismatch",check(t,"rating",z,*args)[1])
        z["evidence"]["date"]="2026-12-04"
        self.assertIn("invalid_or_future_observation",check(t,"rating",z,*args)[1])
    def test_quarantine_only_unsupported_rating_and_recalculate(self):
        t="008930"
        r=row(t,80,90)
        r["base"]=aggregate({"x":{"weight":98,"points":78,"policy_zero":False},"rating":{"factor":"outlook","weight":2,"points":2,"policy_zero":False,"source_ref":"unconfirmed"}})
        r["combined"]=combine(r["base"],r["leading"])
        p=certificates([r]);del p[t,"base","rating"]
        key={"ticker":t,"family":"base","slot":"rating"}
        issue={**key,"reason":"exact_source_time_review"}
        exception={**key,"reasons":["exact_source_time_review","provider_or_source_metadata"]}
        rows,remaining,exceptions,removed,_=quarantine_ratings([r],[issue],[exception],p,{})
        self.assertEqual(len(removed),1)
        self.assertEqual(removed[0]["points_removed"],2)
        self.assertIsNone(rows[0]["base"]["detail"]["rating"]["points"])
        self.assertEqual(rows[0]["base"]["coverage"],98)
        self.assertEqual(remaining[0]["reason"],"missing_actual_source")
        self.assertEqual(exceptions,[])
        status,rr=decide(rows,p,{"base":True,"leading":True},set(),remaining)
        self.assertTrue(status[t]["combined"]["eligible"])
        self.assertEqual(rr["base"][0]["score"],78)
        self.assertAlmostEqual(rr["combined"][0]["score"],.6*78+.4*90)
    def test_quarantine_preserves_other_errors(self):
        t="008930";r=row(t,80,90)
        r["base"]=aggregate({"x":{"weight":98,"points":78,"policy_zero":False},"rating":{"factor":"outlook","weight":2,"points":2,"policy_zero":False}})
        key={"ticker":t,"family":"base","slot":"rating"}
        issues=[{**key,"reason":"exact_source_time_review"},{**key,"reason":"formula_difference"}]
        exception={**key,"reasons":["exact_source_time_review","provider_or_source_metadata"]}
        rows,keep,ex,removed,_=quarantine_ratings([r],issues,[exception],{}, {})
        self.assertEqual(removed,[])
        self.assertEqual(keep,issues)
        self.assertEqual(ex,[exception])
        self.assertEqual(rows[0]["base"]["detail"]["rating"]["points"],2)
    def test_exact_hash_tie_and_local_issue(self):
        rows=[row("A",80,90),row("B",80,90),row("C",70,75)]
        p=certificates(rows);p["C","base","x"]["slot_sha256"]="bad"
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),[{"ticker":"C","family":"leading","slot":"y","reason":"source"}])
        self.assertEqual([x["ticker"] for x in rr["base"]],["A","B"])
        self.assertEqual(rr["base"][0]["grade"],rr["base"][1]["grade"])
        self.assertEqual(rr["base"][0]["top_pct"],50)
if __name__=="__main__":unittest.main()
