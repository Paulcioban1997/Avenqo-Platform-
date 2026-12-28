import { chromium } from "playwright";
import fs from "node:fs/promises";
const root=new URL("../../",import.meta.url);
const locales=JSON.parse(await fs.readFile(new URL("shared/locales/canonical_locales.json",root),"utf8"));
const generated=await fs.readFile(new URL("web/src/lib/i18n/commercial-billing-copy.generated.ts",root),"utf8");
const start="const copy = ";const copy=JSON.parse(generated.slice(generated.indexOf(start)+start.length,generated.indexOf(";\nexport function")));
if(locales.length!==44)throw Error("expected 44 locales");
const url="https://avenqo-sandbox-web.onrender.com/pricing";
const browser=await chromium.launch({headless:true});
const report=[];
await fs.mkdir("master-hosted-evidence",{recursive:true});
const norm=s=>s.replace(/\s+/g," ").trim();
for(const loc of locales){
  const context=await browser.newContext({locale:loc.bcp47,viewport:{width:1280,height:900}});
  const page=await context.newPage();
  const record={locale:loc.code,direction:loc.direction,passed:false};
  try{
    const response=await page.goto(url+"?lang="+encodeURIComponent(loc.code),{waitUntil:"domcontentloaded",timeout:45000});
    if(response.status()!==200)throw Error("HTTP "+response.status());
    await page.waitForFunction(({code,direction})=>document.documentElement.lang===code&&document.documentElement.dir===direction,loc,{timeout:15000});
    const tr=copy[loc.code.split("-")[0]]||copy.en;
    const cards=page.locator(".pricing-grid > article");
    await cards.nth(2).waitFor({state:"visible",timeout:15000});
    if(await cards.count()!==3)throw Error("plan count");
    const monthly=[39.99,89.99,249.99],annual=[399.99,899.99,2499.99];
    const price=n=>new Intl.NumberFormat(loc.code==="fr"?"fr-CA":loc.code,{style:"currency",currency:"CAD",currencyDisplay:"code"}).format(n);
    const titles=[tr.baseTitle,tr.proTitle,tr.enterpriseTitle];
    for(let i=0;i<3;i++){
      const card=cards.nth(i);if(norm(await card.locator("h3").innerText())!==norm(titles[i]))throw Error("title "+i);
      if(!norm(await card.innerText()).includes(norm(price(monthly[i]))))throw Error("monthly price "+i);
    }
    await page.getByRole("button",{name:tr.annual,exact:true}).click();
    for(let i=0;i<3;i++){
      const card=cards.nth(i);await card.getByText(price(annual[i]),{exact:true}).waitFor({state:"visible",timeout:12000});
      const href=await card.getByRole("link").getAttribute("href");
      const dest=new URL(href,url);if(dest.searchParams.get("interval")!=="year")throw Error("annual link "+i);
      if(i<2&&dest.pathname!=="/signup")throw Error("self-serve link "+i);
      if(i===2)record.enterpriseSelfServe=dest.pathname==="/signup";
    }
    record.passed=true;record.monthlyPrices=monthly;record.annualPrices=annual;
    if(["fr","en","ar","zh"].includes(loc.code))await page.screenshot({path:"master-hosted-evidence/"+loc.code+".png",fullPage:true});
  }catch(err){record.error=String(err).slice(0,1200);}
  finally{report.push(record);await context.close();console.log(JSON.stringify(record));}
}
await browser.close();
await fs.writeFile("master-hosted-evidence/report.json",JSON.stringify({url,candidate:"2ef90d961b798e8d3ec717ecc646d72a9a849b60",scope:"Hosted pricing locale direction, three commercial titles, all six display prices, annual links; not full UI translation or checkout",count:report.length,passed:report.filter(x=>x.passed).length,report},null,2));
if(report.some(x=>!x.passed))process.exitCode=1;
