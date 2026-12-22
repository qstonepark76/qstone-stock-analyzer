import unittest
from datetime import date,datetime,timezone

from v33_strategy_eligibility_b import (
    decide,digest,exception_policy,quarantine_ratings,
)
from v33_exception_source_policy import check,admit,is_actual_error
from v33_official_score_contract import aggregate,combine

def row(t,a,b):
    x=aggregate({"x":{"weight":100,"points":a,"value":a,"policy_zero":False}})
    y=aggregate({"y":{"weight":100,"points":b,"value":b,"policy_zero":False}})
    return {"ticker":t,"name":t,"base":x,"leading":y,"combined":combine(x,y)}

def certificates(rows):
    p={}
    for r in rows:
        for f in ("base","leading"):
            for k,z in r[f]["detail"].items():
                if z["points"] is not None:
                    p[r["ticker"],f,k]={
                        "slot_sha256":digest(z),
                        **dict.fromkeys(("formula","origin","timing","hierarchy","peer_dependencies"),True),
                    }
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
        rows[0]["base"]=aggregate({
            "x":{"weight":60,"points":48,"value":48,"policy_zero":False},
            "missing":{"weight":40,"points":None,"policy_zero":False},
        })
        rows[0]["combined"]=combine(rows[0]["base"],rows[0]["leading"])
        missing=[
            {"ticker":"A","family":"base","slot":"missing","reason":"missing_actual_source"},
            {"ticker":"B","family":"leading","slot":"y","reason":"missing_actual_source"},
        ]
        status,rr=decide(rows,certificates(rows),{"base":True,"leading":True},set(),missing)
        self.assertTrue(status["A"]["combined"]["eligible"])
        self.assertTrue(status["B"]["leading"]["eligible"])
        self.assertFalse(status["B"]["leading"]["ranking_ready"])
        self.assertEqual(rr["base"][1]["score"],48)
        self.assertEqual(rr["base"][1]["coverage"],60)
        self.assertEqual(rr["base"][1]["score_basis"],"observed_weighted_points_only")
        self.assertAlmostEqual(rr["combined"][0]["score"],64.8)
        status,rr=decide(
            rows,certificates(rows),{"base":True,"leading":True},set(),
            missing+[{"ticker":"A","family":"base","slot":"x","reason":"formula_difference"}],
        )
        self.assertFalse(status["A"]["base"]["eligible"])
        self.assertTrue(status["A"]["leading"]["eligible"])
        self.assertFalse(status["A"]["combined"]["eligible"])

    def test_missing_proof_never_blocks_and_shared_gate(self):
        rows=[row("A",80,90),row("B",70,75)]
        p=certificates(rows)
        del p["A","base","x"]
        p["B","leading","y"]["peer_dependencies"]=False
        _,ranks=decide(rows,p,{"base":True,"leading":True},set(),[])
        self.assertEqual([x["ticker"] for x in ranks["base"]],["A","B"])
        self.assertEqual([x["ticker"] for x in ranks["leading"]],["A","B"])
        self.assertEqual([x["ticker"] for x in ranks["combined"]],["A","B"])
        _,ranks=decide(rows,certificates(rows),{"base":False,"leading":True},set(),[])
        self.assertEqual(ranks["base"],[])
        self.assertEqual(len(ranks["leading"]),2)

    def test_review_flags_are_waived_but_actual_errors_remain(self):
        rows=[row("A",80,90)]
        rows[0]["base"]["detail"]["x"]["alternative_metric"]="approved proxy"
        issues=[
            {"ticker":"A","family":"base","slot":"x","reason":k}
            for k in (
                "fallback_higher_priority_admission_review",
                "exact_source_time_review",
                "provider_or_source_metadata",
                "formula_difference",
            )
        ]
        keep,accepted=exception_policy(rows,issues)
        self.assertEqual({x["reason"] for x in keep},{"formula_difference"})
        self.assertEqual(len(accepted),3)
        self.assertTrue(all(x["status"]=="waived_by_user_external_data_policy" for x in accepted))
        _,ranks=decide(rows,{},{"base":True,"leading":True},set(),keep)
        self.assertEqual(ranks["base"],[])

    def test_external_data_is_eligible_without_source_verification(self):
        ref="external provider data; source not independently checked"
        z={
            "points":1.0,"weight":2.0,"source_ref":ref,"policy_zero":False,
            "evidence":{"value":2.25,"provider_rating":8.0,"date":"2099-12-31"},
        }
        args=(date(2026,12,2),datetime(2026,12,3,9,tzinfo=timezone.utc),{}, {},[],False)
        self.assertEqual(check("000150","rating",z,*args)[1],[])
        self.assertFalse(is_actual_error("exact_source_time_review"))
        self.assertFalse(is_actual_error("provider_or_source_metadata"))
        self.assertFalse(is_actual_error("fallback_higher_priority_admission_review"))
        self.assertFalse(is_actual_error("source_metadata_unverified"))
        self.assertTrue(is_actual_error("metadata_mismatch"))
        self.assertTrue(is_actual_error("issuer_identity_mismatch"))

    def test_only_objective_data_or_score_errors_are_rejected(self):
        args=(date(2026,12,2),datetime(2026,12,3,9,tzinfo=timezone.utc),{}, {},[],False)
        z={"points":3.0,"weight":2.0,"source_ref":"provider","policy_zero":False,"evidence":{"value":2.25}}
        self.assertIn("score_range",check("000150","rating",z,*args)[1])
        z={"points":1.0,"weight":2.0,"source_ref":"provider","policy_zero":False,"evidence":{"value":"N/A"}}
        self.assertIn("missing_or_nonfinite_actual",check("000150","rating",z,*args)[1])
        z={"points":1.0,"weight":2.0,"source_ref":"provider","policy_zero":False,"evidence":{"value":2.25}}
        self.assertIn("formula_difference",check("000150","rating",z,*args[:4],["formula_difference"],False)[1])

    def test_valid_policy_zero_is_not_treated_as_missing(self):
        args=(date(2026,12,2),datetime(2026,12,3,9,tzinfo=timezone.utc),{}, {},[],False)
        z={"points":0.0,"weight":2.0,"source_ref":"provider","policy_zero":True,"evidence":{"value":-1.0}}
        self.assertEqual(check("000150","upside",z,*args)[1],[])

    def test_optional_policy_receipt_does_not_block(self):
        rows=[row("A",80,90)]
        p=certificates(rows)
        del p["A","base","x"]
        q={("A","base","x"):{
            "slot_sha256":digest(rows[0]["base"]["detail"]["x"]),
            "status":"accepted_external_source_by_default",
        }}
        review=[{"ticker":"A","family":"base","slot":"x","reason":"exact_source_time_review"}]
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),review,q)
        self.assertEqual(len(rr["combined"]),1)
        q["A","base","x"]["slot_sha256"]="tampered"
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),[],q)
        self.assertEqual(len(rr["base"]),1)
        _,rr=decide(rows,{},{"base":True,"leading":True},set(),[])
        self.assertEqual(len(rr["combined"]),1)

    def test_unverified_rating_is_not_quarantined(self):
        t="008930";r=row(t,80,90)
        r["base"]=aggregate({
            "x":{"weight":98,"points":78,"policy_zero":False},
            "rating":{"factor":"outlook","weight":2,"points":2,"policy_zero":False,"source_ref":"external source","evidence":{"value":4}},
        })
        r["combined"]=combine(r["base"],r["leading"])
        key={"ticker":t,"family":"base","slot":"rating"}
        issue={**key,"reason":"exact_source_time_review"}
        exception={**key,"reasons":["exact_source_time_review","provider_or_source_metadata"]}
        rows,remaining,exceptions,removed,_=quarantine_ratings([r],[issue],[exception],{}, {})
        self.assertEqual(removed,[])
        self.assertEqual(rows[0]["base"]["detail"]["rating"]["points"],2)
        self.assertEqual(remaining,[issue])
        self.assertEqual(exceptions,[exception])

    def test_exact_hash_tie_and_objective_local_issue(self):
        rows=[row("A",80,90),row("B",80,90),row("C",70,75)]
        p=certificates(rows)
        p["C","base","x"]["slot_sha256"]="bad"
        issues=[{"ticker":"C","family":"leading","slot":"y","reason":"formula_difference"}]
        _,rr=decide(rows,p,{"base":True,"leading":True},set(),issues)
        self.assertEqual([x["ticker"] for x in rr["base"]],["A","B","C"])
        self.assertEqual([x["ticker"] for x in rr["leading"]],["A","B"])
        self.assertEqual(rr["base"][0]["grade"],rr["base"][1]["grade"])
        self.assertAlmostEqual(rr["base"][0]["top_pct"],100/3)

    def test_actual_bad_data_blocks_even_without_proof_requirement(self):
        rows=[row("A",80,90)]
        rows[0]["base"]["detail"]["x"]["value"]="N/A"
        status,rr=decide(rows,{},{"base":True,"leading":True},set(),[])
        self.assertFalse(status["A"]["base"]["eligible"])
        self.assertEqual(rr["base"],[])
        self.assertEqual(len(rr["leading"]),1)

if __name__=="__main__":
    unittest.main()
