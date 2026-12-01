"""Small normal-browser read-only probe of public Naver-linked company pages.
No login, no evasion, no retries after access denial. Diagnose rendered tables.
"""
import asyncio,json,re
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright
HOST="https://navercomp.wisereport.co.kr/v3/company/"
async def main():
    out=Path("audit-naver-render");out.mkdir(exist_ok=True)
    results=[]
    async with async_playwright() as pw:
        browser=await pw.chromium.launch()
        page=await browser.new_page()
        for ticker in ("005930",):
            for kind,path in (("indicators","c1040001.aspx"),("financial","c1030001.aspx"),("overview","c1010001.aspx"),("consensus","c1050001.aspx"),("industry","c1060001.aspx")):
                seen=[];denied=[]
                def observe(r):
                    u=urlsplit(r.url)
                    if u.hostname=="navercomp.wisereport.co.kr":
                        seen.append({"path":u.path,"status":r.status,"type":r.request.resource_type})
                        if r.status in (401,403,429):denied.append(r.status)
                page.on("response",observe)
                item={"ticker":ticker,"kind":kind}
                try:
                    response=await page.goto(HOST+path+"?cmp_cd="+ticker,wait_until="domcontentloaded",timeout=25000)
                    if response and response.status in (401,403,429):denied.append(response.status)
                    if not denied and urlsplit(page.url).hostname=="navercomp.wisereport.co.kr":
                        try:await page.wait_for_load_state("networkidle",timeout=10000)
                        except Exception:pass
                        if not denied:
                            tables=await page.locator("table").evaluate_all("""ts=>ts.slice(0,40).map(t=>({id:t.id,summary:t.getAttribute('summary'),rows:Array.from(t.rows).slice(0,80).map(r=>Array.from(r.cells).map(c=>c.innerText.trim().slice(0,180)))}))""")
                            item["tables"]=tables
                            item["annual_tables"]=sum(any(re.search(r"20\\d{2}[./-]\\d{2}",c) for r in t["rows"] for c in r) for t in tables)
                            item["table_count"]=len(tables)
                    else:item["blocked_or_redirect"]=True
                except Exception as e:item["error"]=type(e).__name__;item["error_detail"]=str(e)[:500]
                finally:page.remove_listener("response",observe)
                item["requests"]=seen[:150];item["denied"]=denied
                results.append(item)
                print("RENDER PROBE",json.dumps({k:v for k,v in item.items() if k!="tables"},ensure_ascii=False),flush=True)
                (out/"results.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
                if denied:await browser.close();return
                await asyncio.sleep(1)
        await browser.close()
if __name__=="__main__":asyncio.run(main())
