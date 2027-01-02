import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FinanceCPAPortal, FinanceCPAMandateManager, exactMinorLabel, mandateExpiryLabel, periodDateLabel } from "../src/components/accounting/finance-cpa-portal";
vi.mock("@/lib/api-headers",()=>({getAuthHeaders:()=>({})}));
afterEach(cleanup);
const active={company_id:"a",company_name:"Tenant A",mandate_id:"ma",starts_at:"2026-01-01T00:00:00Z",expires_at:"2027-12-31T00:00:00Z",state:"accepted"};
const pending={...active,company_id:"b",company_name:"Tenant B",mandate_id:"mb",state:"pending"};
const expired={...active,company_id:"c",company_name:"Tenant C",mandate_id:"mc",state:"expired"};
const period={id:"p1",starts_on:"2026-01-01",ends_on:"2026-12-31",closed:true,currency:"EUR"};
const page=(items:unknown[])=>({items,offset:0,limit:25,has_more:false});
const report={period_id:"p1",basis:"posted_period_movements",statutory_statement:false,closed:true,historical_completeness_verified:false,currency:"EUR",minor_unit:2,revenue_minor:"12345",expenses_minor:"10000",net_income_minor:"2345",asset_movement_minor:"2345",liability_movement_minor:"0",equity_movement_excluding_income_minor:"0",accounting_equation_balanced:true};
describe("CPA portal read-only contract",()=>{
  it.each([
    ["ro-RO","Portal profesional pentru contabili","Consultă perioadele","Acceptă mandatul","Expirat"],
    ["tr-TR","Profesyonel muhasebeci portalı","Dönemleri görüntüle","Yetkiyi kabul et","Süresi doldu"],
  ])("localizes the recipient portal for %s",async(locale,heading,periods,accept,expiredLabel)=>{
    const fn=vi.fn(async()=>page([active,pending,expired]));
    render(<FinanceCPAPortal locale={locale} sessionScope="s1" request={fn as never}/>);
    await screen.findByText("Tenant A");
    expect(screen.getByRole("heading",{name:heading})).toBeTruthy();
    expect(screen.getByRole("button",{name:periods})).toBeTruthy();
    expect(screen.getByRole("button",{name:accept})).toBeTruthy();
    expect(screen.getByText(`${expiredLabel} · ${mandateExpiryLabel(expired.expires_at,locale,"UTC")}`)).toBeTruthy();
    expect(screen.queryByText("View periods")).toBeNull();
  });
  it("formats exact minor units without floating-point conversion",()=>{
    expect(exactMinorLabel("900719925474099301","USD",2,"en-US")).toContain("9,007,199,254,740,993.01");
    expect(exactMinorLabel("-1","EUR",2,"en-US")).toContain("-EUR");
    expect(exactMinorLabel("3.1","EUR",2,"en-US")).toBe("—");
  });
  it("shows explicit time zone, seasonal offset and date-only journal boundaries",()=>{
    expect(mandateExpiryLabel("2027-01-15T16:00:00Z","en-US","America/Toronto")).toMatch(/11:00 AM.*EST/);
    expect(mandateExpiryLabel("2027-07-15T16:00:00Z","en-US","America/Toronto")).toMatch(/12:00 PM.*EDT/);
    expect(mandateExpiryLabel("2027-01-15T16:00:00Z","en-US","Pacific/Auckland")).toMatch(/Jan 16.*GMT\+13/);
    expect(mandateExpiryLabel("2027-01-15T16:00:00Z","en-US","invalid/zone")).toContain("UTC");
    expect(mandateExpiryLabel("2027-01-15T16:00:00","en-US","UTC")).toBe("-");
    expect(periodDateLabel("2027-01-15","en-US")).toBe("Jan 15, 2027");
    expect(periodDateLabel("2027-02-30","en-US")).toBe("-");
  });
  it("only requests periods for accepted mandates, shows actual period movements, and clears on denial",async()=>{
    const fn=vi.fn(async(path:string)=>{
      if(path.startsWith("my-mandates"))return page([active,pending,expired]);
      if(path.startsWith("periods"))return page([period]);
      if(path==="reports/financial-movements")return report;
      throw Error("unexpected");
    });
    render(<FinanceCPAPortal locale="en-US" sessionScope="s1" request={fn as never}/>);
    expect(await screen.findByText("Tenant A")).toBeTruthy();
    expect(screen.getAllByRole("button",{name:"View periods"})).toHaveLength(1);
    expect(screen.getAllByRole("button",{name:"Accept mandate"})).toHaveLength(1);
    fireEvent.click(screen.getByRole("button",{name:"View periods"}));
    const select=await screen.findByRole("combobox");
    fireEvent.change(select,{target:{value:"p1"}});
    fireEvent.click(screen.getByRole("button",{name:"View movements"}));
    expect(await screen.findByText("Net income")).toBeTruthy();
    expect(fn).toHaveBeenCalledWith("reports/financial-movements",{company_id:"a",mandate_id:"ma",period_id:"p1"},expect.any(AbortSignal));
    fn.mockRejectedValueOnce(new Error("revoked"));
    fireEvent.click(screen.getByRole("button",{name:"View movements"}));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryByText("Net income")).toBeNull();
  });
  it("does not expose a report after switching authenticated session",async()=>{
    const fn=vi.fn(async()=>page([active]));
    const {rerender}=render(<FinanceCPAPortal locale="en-US" sessionScope="s1" request={fn as never}/>);
    expect(await screen.findByText("Tenant A")).toBeTruthy();
    fn.mockResolvedValueOnce(page([]));
    rerender(<FinanceCPAPortal locale="en-US" sessionScope="s2" request={fn as never}/>);
    await waitFor(()=>expect(screen.queryByText("Tenant A")).toBeNull());
  });
});

describe("CPA owner mandate manager contract",()=>{
  const accountantId="e4caf150-9505-49a4-89bf-a1952009f213";
  const ownerRow={...pending,accountant_id:accountantId};
  it.each([
    ["ro-RO","Mandatele contabile ale companiei","Creează mandatul","Revocă","Confirmă revocarea"],
    ["tr-TR","Şirketin muhasebe yetkileri","Yetki oluştur","Yetkiyi iptal et","İptali onayla"],
  ])("localizes the owner mandate controls for %s",async(locale,heading,issue,revoke,confirm)=>{
    const fn=vi.fn(async()=>page([ownerRow]));
    render(<FinanceCPAMandateManager locale={locale} sessionScope="owner-1" request={fn as never}/>);
    await screen.findByText(accountantId);
    expect(screen.getByRole("heading",{name:heading})).toBeTruthy();
    expect(screen.getByRole("button",{name:issue})).toBeTruthy();
    fireEvent.click(screen.getByRole("button",{name:revoke}));
    expect(screen.getByRole("button",{name:confirm})).toBeTruthy();
    expect(screen.queryByText("Confirm revocation")).toBeNull();
  });
  it("validates account identity, retries an ambiguous issue with the same key, and requires explicit revoke confirmation",async()=>{
    let issued=false, revoked=false, first=true;
    const bodies: unknown[]=[];
    const fn=vi.fn(async(path:string,body:unknown)=>{
      if(path.startsWith("mandates?"))return page(issued?[{...ownerRow,state:revoked?"revoked":"pending"}]:[]);
      if(path==="mandates") {
        bodies.push(body);
        if(first){first=false;throw Error("ambiguous response");}
        issued=true;return ownerRow;
      }
      if(path===`mandates/${ownerRow.mandate_id}/revoke`){revoked=true;return ownerRow;}
      throw Error("unexpected");
    });
    render(<FinanceCPAMandateManager locale="en-US" sessionScope="owner-1" request={fn as never}/>);
    await screen.findByText("No mandates created.");
    const emailInput=screen.getByRole("textbox",{name:"Accountant account ID"});
    fireEvent.change(emailInput,{target:{value:"invalid"}});
    fireEvent.click(screen.getByRole("button",{name:"Create mandate"}));
    expect(await screen.findByRole("alert")).toBeTruthy();expect(bodies).toHaveLength(0);
    fireEvent.change(emailInput,{target:{value:accountantId}});
    fireEvent.click(screen.getByRole("button",{name:"Create mandate"}));
    await screen.findByText("Operation unavailable. Retry or refresh.");
    fireEvent.click(screen.getByRole("button",{name:"Create mandate"}));
    await screen.findByText(accountantId);
    expect(bodies).toHaveLength(2);expect(bodies[0]).toEqual(bodies[1]);
    expect(bodies[0]).toEqual({accountant_id:accountantId,duration_days:30,request_key:expect.any(String)});
    fireEvent.click(screen.getByRole("button",{name:"Revoke"}));
    expect(revoked).toBe(false);
    fireEvent.click(screen.getByRole("button",{name:"Confirm revocation"}));
    await screen.findByText("Mandate revoked.");
    await waitFor(()=>expect(screen.queryByRole("button",{name:"Revoke"})).toBeNull());
    expect(revoked).toBe(true);
  });
  it("clears mandate rows when the authenticated owner/session changes",async()=>{
    const fn=vi.fn(async()=>page([ownerRow]));
    const {rerender}=render(<FinanceCPAMandateManager locale="en-US" sessionScope="owner-1" request={fn as never}/>);
    await screen.findByText(accountantId);
    fn.mockResolvedValueOnce(page([]));
    rerender(<FinanceCPAMandateManager locale="en-US" sessionScope="owner-2" request={fn as never}/>);
    await screen.findByText("No mandates created.");
    expect(screen.queryByText(accountantId)).toBeNull();
  });
});
