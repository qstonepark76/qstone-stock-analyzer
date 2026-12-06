"""Read-only DESIGN 05 browser smoke and rank parity checks; no UI changes."""
import json,threading
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from playwright.sync_api import sync_playwright,expect

root=Path("design05-review").resolve()
d=json.loads((root/"data/v33-dashboard.json").read_text())
records={r["ticker"]:r for r in d["records"]}
shots=root/"browser-review";shots.mkdir(exist_ok=True)
server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(root)))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{server.server_port}/v33-dashboard.html"
results=[]
try:
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for label,size in (("desktop",{"width":1440,"height":1000}),("mobile",{"width":390,"height":844})):
            page=browser.new_page(viewport=size,device_scale_factor=1,is_mobile=label=="mobile",has_touch=label=="mobile")
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(url,wait_until="networkidle")
            expect(page.locator("#loadState")).to_have_text("평가 엔진 원장 연결")
            expect(page.locator("#count")).to_have_text(str(d["count"])+"개")
            for f,k in (("base","bCov"),("leading","lCov"),("combined","cCov")):
                expect(page.locator("#"+k)).to_have_text(f'{d["actual"][f]:.2f}%')
            for f in ("combined","base","leading","financial","growth","valuation","momentum","foreign_flow","institution_flow"):
                page.locator(f'#tabs button[data-mode="{f}"]').click()
                rr=d["top"][f]
                rows=page.locator("#stocks tr[data-stock]")
                expect(rows).to_have_count(len(rr))
                assert rows.evaluate_all("(rs)=>rs.map(r=>r.dataset.stock)")==[x["ticker"] for x in rr],f
                for i,x in enumerate(rr):
                    row=rows.nth(i);r=records[x["ticker"]]
                    expect(row.locator(".rank-badge")).to_have_text(str(x["rank"]))
                    for j,family in enumerate(("base","leading","combined")):
                        score=r["scores"].get(family)
                        expect(row.locator(".score-number").nth(j)).to_have_text("—" if score is None else f"{score:.2f}")
                    grade_family=f if f in ("base","leading","combined") else "base"
                    expect(row.locator(".grade")).to_have_text(r["grades"][grade_family])
            page.locator('#tabs button[data-mode="combined"]').click()
            first=d["top"]["combined"][0]
            page.locator("#search").fill(first["ticker"])
            expect(page.locator("#stocks tr[data-stock]")).to_have_count(1)
            page.locator("#search").fill("")
            page.locator("#policy").click()
            expect(page.locator("#bCov")).to_have_text(f'{d["policy"]["base"]:.2f}%')
            page.locator("#actual").click()
            expect(page.locator("#bCov")).to_have_text(f'{d["actual"]["base"]:.2f}%')
            page.locator('#tabs button[data-mode="sector"]').click()
            group=next(v for v in d["sectors"].values() if v["top5"])
            page.locator("#sector").select_option(label=group["name"])
            rows=page.locator("#stocks tr[data-stock]")
            expect(rows).to_have_count(len(group["top5"]))
            assert rows.evaluate_all("(rs)=>rs.map(r=>r.dataset.stock)")==[x["ticker"] for x in group["top5"]]
            page.locator("#sector").select_option(value="")
            page.locator('#tabs button[data-mode="combined"]').click()
            page.locator("#theme").click()
            assert page.locator("html").get_attribute("data-theme")=="dark"
            page.screenshot(path=str(shots/(label+"-dark.png")),full_page=False)
            page.locator("#theme").click()
            page.screenshot(path=str(shots/(label+"-light.png")),full_page=False)
            row=page.locator("#stocks tr[data-stock]").first
            with page.expect_response(lambda r:"v33-chart-history.json" in r.url and r.status==200):
                row.click()
            expect(page.locator("#drawer")).to_be_visible()
            expect(page.locator("#detailTitle")).to_contain_text(records[first["ticker"]]["name"])
            expect(page.locator("#detail")).to_contain_text("증권사 투자의견")
            page.screenshot(path=str(shots/(label+"-detail.png")),full_page=False)
            page.locator("#close").click()
            expect(page.locator("#drawer")).not_to_be_visible()
            assert not errors,errors
            results.append({"viewport":label,"rank_parity":True,"coverage_parity":True,"filters":True,"theme":True,"detail":True,"chart_loaded":True,"page_errors":errors})
            page.close()
        browser.close()
finally:
    server.shutdown()
(shots/"summary.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
print("DESIGN05 BROWSER REVIEW PASS",json.dumps(results,ensure_ascii=False),flush=True)
