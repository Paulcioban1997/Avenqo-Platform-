import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FinanceJournalView } from "@/components/accounting/finance-journal-view";

const state=vi.hoisted(()=>({company:"a",role:"viewer",permissions:["accounting:read"],switchTenant:vi.fn()}));
vi.mock("@/lib/i18n/locale-context",()=>({useLocale:()=>({locale:"en"})}));
vi.mock("@/lib/session-context",()=>({useOptionalSession:()=>({loading:false,sourceRevision:0,identity:{
  company:{id:state.company,name:state.company==="a"?"Test A":"Test B"},user:{id:"u",role:state.role,permissions:state.permissions},
  organizations:[{id:"a",name:"Test A"},{id:"b",name:"Test B"}],
}})}));
vi.mock("@/lib/api-headers",()=>({getAuthHeaders:()=>({})}));
vi.mock("@/lib/api-request",()=>({apiFetch:state.switchTenant}));
vi.mock("@/lib/i18n/app-dictionary",()=>({getAppTranslations:()=>({common:{retry:"Retry",errorTitle:"Request failed",insufficientData:"No data"},shell:{switchTenant:"Switch organization"}})}));
vi.mock("@/lib/i18n/accounting-ui-copy",()=>({getAccountingUiCopy:()=>({title:"Accounting",trialBalanceLabel:"Trial balance"})}));

const period={id:"period",start:"2026-01-01",end:"2026-12-31",currency:"CAD",minor_unit:2,closed:false};
const report={period_id:"period",currency:"CAD",minor_unit:2,debit_minor:"12500",credit_minor:"12500",balanced:true,rows:[
  {account_id:"cash",code:"1000",name:"Cash",kind:"asset",debit_minor:"12500",credit_minor:"0",net_debit_minor:"12500"},
]};
beforeEach(()=>{state.company="a";state.role="viewer";state.permissions=["accounting:read"];state.switchTenant.mockReset();});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

it("does not fetch accounting data without accounting:read",()=>{
  state.permissions=[];
  const request=vi.fn();
  vi.stubGlobal("fetch",request);
  render(<FinanceJournalView/>);
  expect(screen.getByRole("alert")).toBeVisible();
  expect(request).not.toHaveBeenCalled();
});

it("loads the selected account ledger from the server and clears it on tenant change",async()=>{
  const request=vi.fn(async(path:string)=>{
    if (path.includes("/ledger")) return Response.json({period_id:"period",account_id:"cash",currency:"CAD",minor_unit:2,total_lines:1,offset:0,limit:100,rows:[{entry_id:"e",position:1,date:"2026-01-02",description:"Private A ledger",debit_minor:"12500",credit_minor:"0",running_net_debit_minor:"12500"}]});
    if (path.includes("trial-balance")) return Response.json(report);
    return Response.json(state.company==="a"?[period]:[]);
  });
  vi.stubGlobal("fetch",request);
  const view=render(<FinanceJournalView/>);
  fireEvent.click(await screen.findByRole("button",{name:"1000 · Cash"}));
  expect(await screen.findByText("Private A ledger")).toBeVisible();
  expect(request.mock.calls.some(call=>call[0].includes("/accounts/cash/ledger?limit=100&offset=0"))).toBe(true);
  state.company="b";
  view.rerender(<FinanceJournalView/>);
  expect(screen.queryByText("Private A ledger")).not.toBeInTheDocument();
  expect(await screen.findByText("No accounting period")).toBeVisible();
});

it("hides all prior ledger data while switching via the existing membership endpoint",async()=>{
  vi.stubGlobal("fetch",vi.fn(async(path:string)=>Response.json(path.includes("trial-balance")?report:[period])));
  state.switchTenant.mockRejectedValueOnce(new Error("network failure"));
  render(<FinanceJournalView/>);
  expect(await screen.findByRole("button",{name:"1000 · Cash"})).toBeVisible();
  fireEvent.change(screen.getByRole("combobox",{name:"Switch organization"}),{target:{value:"b"}});
  await waitFor(()=>expect(state.switchTenant).toHaveBeenCalledWith("/api/v1/auth/switch-tenant",{method:"POST",body:JSON.stringify({company_id:"b"})}));
  expect(screen.queryByRole("button",{name:"1000 · Cash"})).not.toBeInTheDocument();
  expect(await screen.findByRole("alert")).toHaveTextContent("Request failed");
});

it("requests a cash scenario only for an authorized owner and never invents an opening balance",async()=>{
  state.role="owner";
  const request=vi.fn(async(path:string)=>{
    if(path.includes("cash-scenarios")) return Response.json({status:"opening_balance_missing",minor_unit:2,projection:[],
      is_prediction:false,bank_balance_verified:false});
    if(path.includes("trial-balance")) return Response.json(report);
    if(path.includes("/ledger")) return Response.json({period_id:"period",account_id:"cash",currency:"CAD",minor_unit:2,
      total_lines:0,offset:0,limit:100,rows:[]});
    return Response.json([period]);
  });
  vi.stubGlobal("fetch",request);
  render(<FinanceJournalView/>);
  fireEvent.click(await screen.findByRole("button",{name:"1000 · Cash"}));
  expect(await screen.findByText("Cash-flow scenario")).toBeVisible();
  expect(request.mock.calls.some(call=>call[0].includes("cash-scenarios"))).toBe(false);
  fireEvent.click(screen.getByRole("button",{name:"Calculate"}));
  await waitFor(()=>expect(request.mock.calls.some(call=>call[0].includes("/cash-scenarios/cash?currency=CAD&horizon_days=90"))).toBe(true));
  expect(await screen.findByRole("status")).toHaveTextContent("No data");
  expect(screen.queryByText("Estimated closing balance")).not.toBeInTheDocument();
});

