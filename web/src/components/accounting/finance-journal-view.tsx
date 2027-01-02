"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useLocale } from "@/lib/i18n/locale-context";
import { useOptionalSession } from "@/lib/session-context";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch } from "@/lib/api-request";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { getAccountingUiCopy } from "@/lib/i18n/accounting-ui-copy";
import { FINANCE_JOURNAL_COPY } from "@/lib/i18n/finance-journal-copy";
import { FINANCE_CASH_COPY } from "@/lib/i18n/finance-cash-copy";
import { formatJournalMinor } from "@/lib/finance-journal-money";
import type { LocaleCode } from "@/lib/i18n/types";

type Period = {id:string; start:string; end:string; currency:string; minor_unit:number; closed:boolean};
type BalanceRow = {account_id:string; code:string; name:string; kind:string; debit_minor:string; credit_minor:string; net_debit_minor:string};
type Balance = {period_id:string; currency:string; minor_unit:number; rows:BalanceRow[]; debit_minor:string; credit_minor:string; balanced:boolean};
type Ledger = {period_id:string; account_id:string; currency:string; minor_unit:number; total_lines:number; offset:number; limit:number; rows:{entry_id:string; position:number; date:string; description:string; debit_minor:string; credit_minor:string; running_net_debit_minor:string}[]};
type Result<T> = {data:T|null; error:boolean; loading:boolean};
const empty = {data:null,error:false,loading:false};
const inputClass = "rounded-lg border border-slate-200 bg-white px-3 py-2 dark:border-white/15 dark:bg-slate-900";
const panelClass = "rounded-xl border border-slate-200 bg-white p-4 dark:border-white/10 dark:bg-[#0B132B]";
const cellClass = "border-b border-slate-200 px-3 py-3 text-start dark:border-white/10";
const moneyClass = cellClass+" whitespace-nowrap text-end tabular-nums";

function useJournalRequest<T>(path: string|null, retry: number): Result<T> {
  const [state, setState] = useState<Result<T>&{path:string|null;retry:number}>({...empty,path:null,retry:-1});
  useEffect(() => {
    if (!path) return;
    const abort = new AbortController();
    setState({path,retry,data:null,error:false,loading:true});
    void fetch("/api/v1/accounting/journal"+path, {headers:getAuthHeaders(),credentials:"same-origin",cache:"no-store",signal:abort.signal})
      .then(async response => {if (!response.ok) throw new Error("journal_request_failed"); return await response.json() as T;})
      .then(data => {if(!abort.signal.aborted) setState({path,retry,data,error:false,loading:false});})
      .catch(() => {if(!abort.signal.aborted) setState({path,retry,data:null,error:true,loading:false});});
    return () => abort.abort();
  },[path,retry]);
  return !path ? empty : state.path===path&&state.retry===retry ? state : {...empty,loading:true};
}

export function FinanceJournalLink() {
  const {locale} = useLocale();
  const session = useOptionalSession();
  const permissions = session?.identity?.user?.permissions ?? [];
  if (session?.loading || !session?.identity?.company?.id || !permissions.includes("accounting:read")) return null;
  return <Link className="inline-flex rounded-lg border border-blue-500/40 px-4 py-2 text-sm font-semibold text-blue-600 dark:text-blue-300" href="/accounting/journal">{FINANCE_JOURNAL_COPY[locale][0]}</Link>;
}

export function FinanceJournalView() {
  const session = useOptionalSession();
  const {locale} = useLocale();
  const user = session?.identity?.user;
  const company = session?.identity?.company?.id;
  if (session?.loading || !company || !user?.id) return null;
  if (!user.permissions?.includes("accounting:read")) {
    return <p role="alert">{getAppTranslations(locale).common.errorTitle}</p>;
  }
  return <AuthorizedJournalWorkspace key={company+":"+user.id+":"+String(session?.sourceRevision??0)} locale={locale}/>;
}

// Use existing active membership and the canonical tenant switch, never a
// query parameter or a client-asserted company id to read another ledger.
function AuthorizedJournalWorkspace({locale}:{locale:LocaleCode}) {
  const session = useOptionalSession();
  const identity = session?.identity;
  const [switching,setSwitching]=useState(false);
  const [switchFailed,setSwitchFailed]=useState(false);
  const labels=getAppTranslations(locale);
  if (!identity) return null;
  const organizations=identity.organizations.filter(org=>org.id!==identity.company.id);
  async function switchTenant(companyId:string) {
    if (switching || !organizations.some(org=>org.id===companyId)) return;
    setSwitchFailed(false);
    setSwitching(true);
    try {
      await apiFetch("/api/v1/auth/switch-tenant", {method:"POST",body:JSON.stringify({company_id:companyId})});
      if (typeof BroadcastChannel!=="undefined") {
        const channel=new BroadcastChannel("avenqo-session");
        channel.postMessage("tenant-changed");
        channel.close();
      }
      window.location.reload();
    } catch {
      // A network failure can follow a successful server-side switch. Do not
      // display previous-tenant data until a fresh identity has been confirmed.
      setSwitchFailed(true);
    }
  }
  return <>
    <div className="px-4 pt-4 md:px-6">
      <div className={panelClass+" flex flex-wrap items-center justify-between gap-3"}>
        <p className="font-semibold">{identity.company.name}</p>
        {organizations.length>0&&<label className="grid gap-1 text-sm">{labels.shell.switchTenant}
          <select className={inputClass} value={identity.company.id} disabled={switching} onChange={e=>void switchTenant(e.target.value)}>
            <option value={identity.company.id}>{identity.company.name}</option>
            {organizations.map(org=><option key={org.id} value={org.id}>{org.name}</option>)}
          </select>
        </label>}
        {switchFailed&&<div role="alert" className="text-sm">{labels.common.errorTitle} <button className={inputClass} onClick={()=>window.location.reload()}>{labels.common.retry}</button></div>}
      </div>
    </div>
    {!switching&&<JournalContent locale={locale}/>}
  </>;
}

function JournalContent({locale}:{locale:LocaleCode}) {
  const session=useOptionalSession();
  const role=session?.identity?.user?.role?.toLowerCase();
  const c=FINANCE_JOURNAL_COPY[locale];
  const t=getAppTranslations(locale).common;
  const ac=getAccountingUiCopy(locale);
  const [retry,setRetry]=useState(0);
  const [periodId,setPeriodId]=useState("");
  const [accountId,setAccountId]=useState("");
  const [offset,setOffset]=useState(0);
  const periods=useJournalRequest<Period[]>("/periods?limit=500",retry);
  const period=periods.data?.find(p=>p.id===periodId)??periods.data?.[0];
  const balance=useJournalRequest<Balance>(period?"/periods/"+encodeURIComponent(period.id)+"/trial-balance":null,retry);
  const account=balance.data?.rows.find(row=>row.account_id===accountId);
  const ledger=useJournalRequest<Ledger>(period&&account?"/periods/"+encodeURIComponent(period.id)+"/accounts/"+encodeURIComponent(account.account_id)+"/ledger?limit=100&offset="+offset:null,retry);
  const date=(day:string)=>new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeZone:"UTC"}).format(new Date(day+"T00:00:00Z"));
  const amount=(minor:string,currency:string,exponent:number)=>formatJournalMinor(minor,currency,locale,exponent);
  const error=periods.error||balance.error||ledger.error;
  return <section className="space-y-5 p-4 md:p-6" aria-busy={periods.loading||balance.loading||ledger.loading}>
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><Link href="/accounting" className="text-sm text-blue-600 dark:text-blue-300">{ac.title}</Link><h1 className="mt-2 text-2xl font-bold">{c[0]}</h1></div>
      <button className={inputClass} onClick={()=>setRetry(n=>n+1)}>{t.retry}</button>
    </header>
    <p className="text-sm text-slate-500 dark:text-slate-400">{c[9]}</p>
    {error&&<p role="alert" className="text-rose-600 dark:text-rose-300">{t.errorTitle}</p>}
    {periods.data?.length===0&&<p className={panelClass}>{c[8]}</p>}
    {period&&<div className={panelClass+" flex flex-wrap items-end gap-4"}>
      <label className="grid gap-1 text-sm">{c[1]}<select className={inputClass} value={period.id} onChange={e=>{setPeriodId(e.target.value);setAccountId("");setOffset(0);}}>
        {periods.data?.map(p=><option key={p.id} value={p.id}>{date(p.start)} – {date(p.end)} · {p.currency}</option>)}
      </select></label>
      <span className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-white/10">{period.closed?c[13]:c[14]}</span>
    </div>}
    {balance.data&&<div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className={panelClass}><p className="text-sm">{c[3]}</p><p className="mt-1 break-all text-xl font-semibold tabular-nums">{amount(balance.data.debit_minor,balance.data.currency,balance.data.minor_unit)}</p></div>
        <div className={panelClass}><p className="text-sm">{c[4]}</p><p className="mt-1 break-all text-xl font-semibold tabular-nums">{amount(balance.data.credit_minor,balance.data.currency,balance.data.minor_unit)}</p></div>
      </div>
      <div className={panelClass+" overflow-x-auto"}>
        <h2 className="mb-3 font-semibold">{ac.trialBalanceLabel}</h2>
        <table className="w-full text-sm"><thead><tr>{[c[2],c[3],c[4],c[5]].map((label,i)=><th key={i} scope="col" className={i?moneyClass:cellClass}>{label}</th>)}</tr></thead><tbody>
          {balance.data.rows.map(row=><tr key={row.account_id}><td className={cellClass}><button className="text-start font-medium text-blue-600 underline dark:text-blue-300" aria-pressed={account?.account_id===row.account_id} onClick={()=>{setAccountId(row.account_id);setOffset(0);}}>{row.code} · {row.name}</button></td>
            {[row.debit_minor,row.credit_minor,row.net_debit_minor].map((value,i)=><td key={i} className={moneyClass}>{amount(value,balance.data!.currency,balance.data!.minor_unit)}</td>)}</tr>)}
        </tbody></table>
        {balance.data.rows.length===0&&<p className="py-3 text-sm">{t.insufficientData}</p>}
      </div>
    </div>}
    {account&&ledger.data&&<div className={panelClass+" overflow-x-auto"}>
      <h2 className="mb-3 font-semibold">{account.code} · {account.name}</h2>
      <table className="w-full text-sm"><thead><tr>{[c[6],c[7],c[3],c[4],c[5]].map((label,i)=><th key={i} scope="col" className={i>=2?moneyClass:cellClass}>{label}</th>)}</tr></thead><tbody>
        {ledger.data.rows.map(row=><tr key={row.entry_id+":"+row.position}><td className={cellClass+" whitespace-nowrap"}>{date(row.date)}</td><td className={cellClass}>{row.description}</td>{[row.debit_minor,row.credit_minor,row.running_net_debit_minor].map((value,i)=><td key={i} className={moneyClass}>{amount(value,ledger.data!.currency,ledger.data!.minor_unit)}</td>)}</tr>)}
      </tbody></table>
      <div className="mt-4 flex items-center justify-end gap-3 text-sm">
        <button className={inputClass+" disabled:opacity-50"} disabled={offset===0} onClick={()=>setOffset(n=>Math.max(0,n-100))}>{c[11]}</button>
        <span className="tabular-nums">{Math.min(offset+1,ledger.data.total_lines)}–{Math.min(offset+100,ledger.data.total_lines)} / {ledger.data.total_lines}</span>
        <button className={inputClass+" disabled:opacity-50"} disabled={offset+100>=ledger.data.total_lines} onClick={()=>setOffset(n=>n+100)}>{c[12]}</button>
      </div>
    </div>}
    {period&&account?.kind==="asset"&&(role==="owner"||role==="admin")&&(
      <CashScenario key={account.account_id+":"+period.currency} locale={locale}
                    account={account} currency={period.currency}/>
    )}
  </section>;
}

type CashScenarioResult = {
  status:"opening_balance_missing"|"partial"|"scheduled_scenario";
  currency?:string;
  minor_unit:number;
  opening_minor?:string;
  ending_minor?:string;
  minimum_minor?:string;
  included_count?:number;
  excluded?:Record<string,number>;
  invoice_exclusions?:Record<string,number>;
  projection:{date:string;inflow_minor:string;outflow_minor:string;projected_balance_minor:string}[];
  bank_balance_verified:false;
  is_prediction:false;
};

function CashScenario({locale,account,currency}:{locale:LocaleCode;account:BalanceRow;currency:string}) {
  const copy=FINANCE_CASH_COPY[locale];
  const journal=FINANCE_JOURNAL_COPY[locale];
  const common=getAppTranslations(locale).common;
  const [horizon,setHorizon]=useState(90);
  const [requested,setRequested]=useState<number|null>(null);
  const [revision,setRevision]=useState(0);
  const path=requested===null?null:"/cash-scenarios/"+encodeURIComponent(account.account_id)
    +"?currency="+encodeURIComponent(currency)+"&horizon_days="+requested;
  const scenario=useJournalRequest<CashScenarioResult>(path,revision);
  const result=scenario.data;
  const money=(minor:string)=>formatJournalMinor(minor,currency,locale,result!.minor_unit);
  const number=new Intl.NumberFormat(locale);
  const days=new Intl.NumberFormat(locale,{style:"unit",unit:"day",unitDisplay:"long"});
  const excluded=Object.values(result?.excluded??{}).reduce((a,b)=>a+b,0)
    +Object.values(result?.invoice_exclusions??{}).reduce((a,b)=>a+b,0);
  return <section className={panelClass+" space-y-4"} aria-busy={scenario.loading}>
    <div>
      <h2 className="text-lg font-semibold">{copy[0]}</h2>
      <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{copy[1]}</p>
      <p className="mt-2 font-medium">{account.code} · {account.name} · {currency}</p>
    </div>
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm">{copy[2]}
        <select className={inputClass} value={horizon} onChange={e=>{setHorizon(Number(e.target.value));setRequested(null);}}>
          {[30,90,180,365].map(value=><option key={value} value={value}>{days.format(value)}</option>)}
        </select>
      </label>
      <button className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
              disabled={scenario.loading} onClick={()=>{setRequested(horizon);setRevision(n=>n+1);}}>{copy[3]}</button>
    </div>
    {scenario.error&&<p role="alert" className="text-rose-600">{common.errorTitle}</p>}
    {result?.status==="opening_balance_missing"&&<p role="status">{common.insufficientData}</p>}
    {result&&result.status!=="opening_balance_missing"&&result.currency===currency&&Number.isInteger(result.minor_unit)&&result.minor_unit>=0&&result.minor_unit<=4&&
      result.opening_minor!==undefined&&result.ending_minor!==undefined&&result.minimum_minor!==undefined&&<>
      <div className="grid gap-3 sm:grid-cols-3">
        {[result.opening_minor,result.ending_minor,result.minimum_minor].map((value,i)=><div key={i} className="rounded-lg border border-slate-200 p-3 dark:border-white/10">
          <p className="text-sm text-slate-500 dark:text-slate-400">{copy[4+i]}</p>
          <p className="mt-1 break-all text-xl font-semibold tabular-nums">{money(value)}</p>
        </div>)}
      </div>
      <div className="flex flex-wrap gap-4 text-sm">
        <p>{copy[10]}: {number.format(result.included_count??0)}</p>
        <p className={excluded?"font-semibold text-amber-700 dark:text-amber-300":""}>{copy[9]}: {number.format(excluded)}</p>
      </div>
      <div className="max-h-96 overflow-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-white dark:bg-slate-900"><tr>
            {[journal[6],copy[7],copy[8],copy[5]].map((label,i)=><th key={i} scope="col" className={i?moneyClass:cellClass}>{label}</th>)}
          </tr></thead>
          <tbody>{result.projection.map(row=><tr key={row.date}>
            <td className={cellClass+" whitespace-nowrap"}>{new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeZone:"UTC"}).format(new Date(row.date+"T00:00:00Z"))}</td>
            {[row.inflow_minor,row.outflow_minor,row.projected_balance_minor].map((value,i)=><td key={i} className={moneyClass}>{money(value)}</td>)}
          </tr>)}</tbody>
        </table>
      </div>
    </>}
  </section>;
}



