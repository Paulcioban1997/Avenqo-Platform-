"use client";

import { useEffect, useRef, useState } from "react";
import { getAuthHeaders } from "@/lib/api-headers";

type Mandate = { company_id: string; company_name: string; mandate_id: string; starts_at: string; expires_at: string; state: "pending" | "accepted" | "revoked" | "scheduled" | "expired" };
type Period = { id: string; starts_on: string; ends_on: string; closed: boolean; currency: string };
type Page<T> = { items: T[]; offset: number; limit: number; has_more: boolean };
type OwnerMandate = Omit<Mandate, "company_name"> & { accountant_id: string };
type MovementReport = { period_id: string; currency: string; minor_unit: number; closed: boolean; basis: string; historical_completeness_verified: boolean; statutory_statement: boolean; revenue_minor: string; expenses_minor: string; net_income_minor: string; asset_movement_minor: string; liability_movement_minor: string; equity_movement_excluding_income_minor: string; accounting_equation_balanced: boolean };
type Request = <T>(path: string, body: unknown | undefined, signal: AbortSignal) => Promise<T>;

async function authorizedRequest<T>(path: string, body: unknown | undefined, signal: AbortSignal): Promise<T> {
  const response = await fetch("/api/v1/finance-cpa/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: new Headers({ ...Object.fromEntries(new Headers(getAuthHeaders())), ...(body === undefined ? {} : { "Content-Type": "application/json" }) }),
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
    cache: "no-store",
  });
  if (!response.ok) throw new Error("cpa_access_unavailable");
  return await response.json() as T;
}

// Journal aggregates are decimal integer strings. Never coerce through IEEE 754.
export function exactMinorLabel(minor: string, currency: string, exponent: number, locale: string): string {
  if (!/^-?\d+$/.test(minor) || !/^[A-Z]{3}$/.test(currency) || !Number.isInteger(exponent) || exponent < 0 || exponent > 4) return "—";
  const amount = BigInt(minor);
  // Keep exact arithmetic while respecting the application's ES2017 TS target.
  const zero = BigInt(0);
  const magnitude = amount < zero ? -amount : amount;
  const divisor = BigInt(10) ** BigInt(exponent);
  const whole = magnitude / divisor;
  const fraction = magnitude % divisor;
  const formatter = new Intl.NumberFormat(locale, { style: "currency", currency, currencyDisplay: "code", minimumFractionDigits: exponent, maximumFractionDigits: exponent });
  const signedWhole = amount < zero && whole === zero ? -0 : amount < zero ? -whole : whole;
  const digits = new Intl.NumberFormat(locale, { useGrouping: false, minimumIntegerDigits: Math.max(1, exponent) });
  return formatter.formatToParts(signedWhole).map(part => part.type === "fraction" ? digits.format(fraction) : part.value).join("");
}
/** An authorization expires at an exact instant, not at browser-local midnight. */
export function mandateExpiryLabel(instant: string, locale: string, timeZone: string): string {
  const date = new Date(instant);
  if (!Number.isFinite(date.getTime()) || !/(?:Z|[+-]\d\d:\d\d)$/i.test(instant)) return "-";
  const options: Intl.DateTimeFormatOptions = { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZoneName: "short", timeZone };
  try { return new Intl.DateTimeFormat(locale, options).format(date); }
  catch { return new Intl.DateTimeFormat(locale, {...options,timeZone:"UTC"}).format(date); }
}
/** Journal period boundaries are calendar dates, independent of time zone. */
export function periodDateLabel(value: string, locale: string): string {
  if (!/^\d{4}-\d\d-\d\d$/.test(value)) return "-";
  const date = new Date(value+"T00:00:00Z");
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0,10)!==value) return "-";
  return new Intl.DateTimeFormat(locale,{year:"numeric",month:"short",day:"numeric",timeZone:"UTC"}).format(date);
}
const labels = {
  fr: { heading:"Portail professionnel CPA", description:"Mandats explicites en lecture seule. Aucun changement de session d’entreprise.", loading:"Chargement…", error:"Accès indisponible ou révoqué. Actualisez les mandats.", empty:"Aucun mandat disponible.", refresh:"Actualiser", accept:"Accepter le mandat", periods:"Consulter les périodes", select:"Choisir une période", report:"Consulter les mouvements", more:"Page suivante", previous:"Page précédente", scope:"Mouvements comptabilisés de la période ; ni bilan bancaire ni états financiers réglementaires certifiés.", rev:"Revenus", exp:"Charges", net:"Résultat", asset:"Mouvement actif", liability:"Mouvement passif", equity:"Mouvement capitaux propres", pending:"En attente", accepted:"Actif", revoked:"Révoqué", expired:"Expiré", scheduled:"Planifié", open:"Ouverte", closed:"Clôturée", balanced:"Écriture équilibrée", unbalanced:"Écart comptable à vérifier" },
  en: { heading:"Professional CPA portal", description:"Explicit read-only mandates. No company session switch.", loading:"Loading…", error:"Access unavailable or revoked. Refresh mandates.", empty:"No mandates available.", refresh:"Refresh", accept:"Accept mandate", periods:"View periods", select:"Select a period", report:"View movements", more:"Next page", previous:"Previous page", scope:"Posted period movements; not a bank balance or certified statutory statements.", rev:"Revenue", exp:"Expenses", net:"Net income", asset:"Asset movement", liability:"Liability movement", equity:"Equity movement", pending:"Pending", accepted:"Active", revoked:"Revoked", expired:"Expired", scheduled:"Scheduled", open:"Open", closed:"Closed", balanced:"Balanced accounting equation", unbalanced:"Accounting discrepancy to review" },
  ro: { heading:"Portal profesional pentru contabili", description:"Mandate explicite, numai pentru citire. Sesiunea companiei nu se schimbă.", loading:"Se încarcă.", error:"Acces indisponibil sau revocat. Actualizați mandatele.", empty:"Nu există mandate disponibile.", refresh:"Actualizează", accept:"Acceptă mandatul", periods:"Consultă perioadele", select:"Selectează o perioadă", report:"Consultă mișcările contabile", more:"Pagina următoare", previous:"Pagina anterioară", scope:"Mișcări contabilizate în perioadă; nu reprezintă sold bancar sau situații financiare statutare certificate.", rev:"Venituri", exp:"Cheltuieli", net:"Rezultat net", asset:"Mișcarea activelor", liability:"Mișcarea datoriilor", equity:"Mișcarea capitalurilor proprii", pending:"În așteptare", accepted:"Activ", revoked:"Revocat", expired:"Expirat", scheduled:"Programat", open:"Deschisă", closed:"Închisă", balanced:"Ecuație contabilă echilibrată", unbalanced:"Diferență contabilă de verificat" },
  tr: { heading:"Profesyonel muhasebeci portalı", description:"Açıkça verilen salt okunur yetkiler. Şirket oturumu değişmez.", loading:"Yükleniyor.", error:"Erişim kullanılamıyor veya iptal edilmiş. Yetkileri yenileyin.", empty:"Kullanılabilir yetki yok.", refresh:"Yenile", accept:"Yetkiyi kabul et", periods:"Dönemleri görüntüle", select:"Bir dönem seçin", report:"Muhasebe hareketlerini görüntüle", more:"Sonraki sayfa", previous:"Önceki sayfa", scope:"Dönemde muhasebeleştirilen hareketler; banka bakiyesi veya onaylı yasal mali tablolar değildir.", rev:"Gelirler", exp:"Giderler", net:"Net sonuç", asset:"Varlık hareketi", liability:"Yükümlülük hareketi", equity:"Özkaynak hareketi", pending:"Beklemede", accepted:"Etkin", revoked:"İptal edildi", expired:"Süresi doldu", scheduled:"Planlandı", open:"Açık", closed:"Kapalı", balanced:"Muhasebe denklemi dengeli", unbalanced:"İncelenecek muhasebe farkı" },
};
function cpaLanguage(locale: string): keyof typeof labels {
  const base=locale.toLowerCase().split(/[-_]/)[0];
  return base === "fr" || base === "ro" || base === "tr" ? base : "en";
}
export function FinanceCPAPortal({ locale, timeZone = "UTC", sessionScope, request = authorizedRequest }: { locale: string; timeZone?: string; sessionScope: string; request?: Request }) {
  // The parent must supply the authenticated identity/session scope, not a company selected in this portal.
  return <ScopedPortal key={sessionScope} locale={locale} timeZone={timeZone} request={request} />;
}
function ScopedPortal({ locale, timeZone, request }: { locale: string; timeZone: string; request: Request }) {
  const t = labels[cpaLanguage(locale)];
  const [mandates, setMandates] = useState<Page<Mandate> | null>(null);
  const [selected, setSelected] = useState<Mandate | null>(null);
  const [periods, setPeriods] = useState<Page<Period> | null>(null);
  const [period, setPeriod] = useState("");
  const [report, setReport] = useState<MovementReport | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);
  const active = useRef<AbortController | null>(null);
  function clearReport() { setReport(null); setPeriod(""); setPeriods(null); }
  async function run<T>(path: string, body: unknown | undefined, done: (value:T)=>void) {
    active.current?.abort();
    const controller = new AbortController();
    active.current=controller;
    setError(false); setLoading(true);
    try {
      const data=await request<T>(path,body,controller.signal);
      if (!controller.signal.aborted && active.current===controller) done(data);
    } catch {
      if (!controller.signal.aborted && active.current===controller) {
        setError(true); setSelected(null); setMandates(null); clearReport();
      }
    } finally {
      if (active.current===controller && !controller.signal.aborted) setLoading(false);
    }
  }
  function refresh(offset=0) {
    setSelected(null); clearReport(); setMandates(null);
    return run<Page<Mandate>>("my-mandates?offset="+offset+"&limit=25",undefined,setMandates);
  }
  useEffect(()=>{ void refresh(); return ()=>active.current?.abort(); }, [request]);
  const ref = (row:Mandate) => ({company_id:row.company_id,mandate_id:row.mandate_id});
  function viewPeriods(row:Mandate, offset=0) {
    if (row.state !== "accepted") return;
    setSelected(row); clearReport();
    void run<Page<Period>>("periods?offset="+offset+"&limit=25",ref(row),setPeriods);
  }
  function accept(row:Mandate) {
    if (row.state !== "pending") return;
    setSelected(null); clearReport();
    void run("accept",ref(row),()=>{void refresh(mandates?.offset??0);});
  }
  function viewReport() {
    if (!selected || selected.state!=="accepted" || !periods?.items.some(x=>x.id===period)) return;
    setReport(null);
    const expected=period;
    void run<MovementReport>("reports/financial-movements",{...ref(selected),period_id:period},value=>{
      if (value.period_id!==expected || value.basis!=="posted_period_movements" || value.statutory_statement!==false) {
        setError(true); return;
      }
      setReport(value);
    });
  }
  const button="rounded-lg border border-slate-500/30 px-3 py-2 text-sm font-medium disabled:opacity-50";
  return <section className="space-y-4" aria-busy={loading}>
    <header className="flex flex-wrap items-center justify-between gap-2">
      <div><h1 className="text-xl font-bold">{t.heading}</h1><p className="text-sm text-slate-500">{t.description}</p></div>
      <button className={button} onClick={()=>void refresh()}>{t.refresh}</button>
    </header>
    {error && <p role="alert" className="text-rose-600">{t.error}</p>}
    {loading && <p role="status">{t.loading}</p>}
    {mandates && !mandates.items.length && <p>{t.empty}</p>}
    {mandates && <div className="grid gap-2">
      {mandates.items.map(row=><div key={row.mandate_id} className="rounded-xl border border-slate-500/30 p-3 flex flex-wrap items-center justify-between gap-3">
        <div><strong>{row.company_name}</strong><p className="text-sm">{t[row.state]} · {mandateExpiryLabel(row.expires_at,locale,timeZone)}</p></div>
        {row.state==="pending" && <button className={button} disabled={loading} onClick={()=>accept(row)}>{t.accept}</button>}
        {row.state==="accepted" && <button className={button} onClick={()=>viewPeriods(row)}>{t.periods}</button>}
      </div>)}
      <div className="flex gap-2">{mandates.offset>0 && <button className={button} onClick={()=>void refresh(Math.max(0,mandates.offset-25))}>{t.previous}</button>}{mandates.has_more && <button className={button} onClick={()=>void refresh(mandates.offset+25)}>{t.more}</button>}</div>
    </div>}
    {selected && periods && <div className="rounded-xl border border-slate-500/30 p-4 space-y-3">
      <h2 className="font-semibold">{selected.company_name}</h2>
      <label className="block">{t.select}<select className="block w-full rounded border bg-transparent p-2" value={period} onChange={e=>{active.current?.abort();setLoading(false);setReport(null);setPeriod(e.target.value);}}>
        <option value="">{t.select}</option>{periods.items.map(row=><option key={row.id} value={row.id}>{periodDateLabel(row.starts_on,locale)} – {periodDateLabel(row.ends_on,locale)} · {row.currency} · {row.closed?t.closed:t.open}</option>)}
      </select></label>
      <div className="flex flex-wrap gap-2">
        {periods.offset>0 && <button className={button} onClick={()=>viewPeriods(selected,Math.max(0,periods.offset-25))}>{t.previous}</button>}
        {periods.has_more && <button className={button} onClick={()=>viewPeriods(selected,periods.offset+25)}>{t.more}</button>}
        <button className={button} disabled={!period || loading} onClick={viewReport}>{t.report}</button>
      </div>
      {report && <div aria-live="polite"><p className="text-xs text-slate-500">{t.scope}</p><dl className="grid grid-cols-2 lg:grid-cols-3 gap-2 mt-3">
        {([ [t.rev,report.revenue_minor],[t.exp,report.expenses_minor],[t.net,report.net_income_minor],[t.asset,report.asset_movement_minor],[t.liability,report.liability_movement_minor],[t.equity,report.equity_movement_excluding_income_minor] ] as const).map(([name,amount])=><div className="rounded-lg border border-slate-500/30 p-3" key={name}><dt className="text-xs">{name}</dt><dd className="font-semibold tabular-nums">{exactMinorLabel(amount,report.currency,report.minor_unit,locale)}</dd></div>)}
      </dl><p className={report.accounting_equation_balanced?"text-emerald-600":"text-rose-600"}>{report.accounting_equation_balanced?t.balanced:t.unbalanced}</p></div>}
    </div>}
  </section>;
}

const ownerLabels = {
  fr: { heading: "Mandats comptables de l'entreprise", description: "Invitez uniquement un compte professionnel AVENQO existant et vérifié. Accès comptable en lecture seule, après acceptation par le destinataire.", id: "Identifiant du compte comptable", duration: "Durée (jours)", issue: "Créer le mandat", empty: "Aucun mandat créé.", revoke: "Révoquer", confirm: "Confirmer la révocation", cancel: "Annuler", invalid: "Identifiant ou durée invalide.", unavailable: "Opération indisponible. Réessayez ou actualisez.", saved: "Mandat créé. Le destinataire peut l'accepter dans son portail.", revoked: "Mandat révoqué.", refresh: "Actualiser" },
  en: { heading: "Company accountant mandates", description: "Invite only an existing verified AVENQO professional account. Read-only accounting access, after recipient acceptance.", id: "Accountant account ID", duration: "Duration (days)", issue: "Create mandate", empty: "No mandates created.", revoke: "Revoke", confirm: "Confirm revocation", cancel: "Cancel", invalid: "Invalid account ID or duration.", unavailable: "Operation unavailable. Retry or refresh.", saved: "Mandate created. The recipient can accept it in their portal.", revoked: "Mandate revoked.", refresh: "Refresh" },
  ro: { heading:"Mandatele contabile ale companiei", description:"Invitați numai un cont profesional AVENQO existent și verificat. Acces contabil numai pentru citire, după acceptarea destinatarului.", id:"Identificatorul contului contabilului", duration:"Durată (zile)", issue:"Creează mandatul", empty:"Nu a fost creat niciun mandat.", revoke:"Revocă", confirm:"Confirmă revocarea", cancel:"Anulează", invalid:"Identificator sau durată nevalidă.", unavailable:"Operațiune indisponibilă. Reîncercați sau actualizați.", saved:"Mandatul a fost creat. Destinatarul îl poate accepta în portalul său.", revoked:"Mandatul a fost revocat.", refresh:"Actualizează" },
  tr: { heading:"Şirketin muhasebe yetkileri", description:"Yalnızca mevcut ve doğrulanmış bir AVENQO profesyonel hesabını davet edin. Alıcının kabulünden sonra salt okunur muhasebe erişimi sağlanır.", id:"Muhasebeci hesap kimliği", duration:"Süre (gün)", issue:"Yetki oluştur", empty:"Henüz yetki oluşturulmadı.", revoke:"Yetkiyi iptal et", confirm:"İptali onayla", cancel:"Vazgeç", invalid:"Geçersiz hesap kimliği veya süre.", unavailable:"İşlem gerçekleştirilemiyor. Tekrar deneyin veya yenileyin.", saved:"Yetki oluşturuldu. Alıcı kendi portalında kabul edebilir.", revoked:"Yetki iptal edildi.", refresh:"Yenile" },
};

/** Parent route must restrict entry to the authenticated company owner. The API independently authorizes each action. */
export function FinanceCPAMandateManager({ locale, timeZone = "UTC", sessionScope, request = authorizedRequest }: { locale: string; timeZone?: string; sessionScope: string; request?: Request }) {
  return <ScopedMandateManager key={sessionScope} locale={locale} timeZone={timeZone} request={request} />;
}

function ScopedMandateManager({ locale, timeZone, request }: { locale: string; timeZone: string; request: Request }) {
  const t = ownerLabels[cpaLanguage(locale)];
  const status = labels[cpaLanguage(locale)];
  const [page, setPage] = useState<Page<OwnerMandate> | null>(null);
  const [account, setAccount] = useState("");
  const [days, setDays] = useState("30");
  const [armed, setArmed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const attempt = useRef<{account: string; days: number; key: string} | null>(null);
  async function run<T>(path: string, body: unknown | undefined, onSuccess: (result:T)=>void) {
    active.current?.abort();
    const controller = new AbortController(); active.current = controller;
    setBusy(true); setError("");
    try {
      const result = await request<T>(path, body, controller.signal);
      if (active.current === controller && !controller.signal.aborted) onSuccess(result);
    } catch {
      if (!controller.signal.aborted && active.current === controller) { setError(t.unavailable); setPage(null); setArmed(null); }
    } finally {
      if (active.current === controller && !controller.signal.aborted) setBusy(false);
    }
  }
  function refresh(offset=0) {
    setPage(null); setArmed(null);
    return run<Page<OwnerMandate>>(`mandates?offset=${offset}&limit=25`,undefined,setPage);
  }
  useEffect(()=>{void refresh();return ()=>active.current?.abort();},[request]);
  function issue() {
    const id = account.trim().toLowerCase();
    const duration = Number(days);
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id) || !Number.isInteger(duration) || duration < 1 || duration > 365) { setError(t.invalid); return; }
    if (!attempt.current || attempt.current.account !== id || attempt.current.days !== duration) attempt.current = {account:id,days:duration,key:crypto.randomUUID()};
    setMessage(""); setArmed(null);
    // A failed or interrupted request may already have succeeded server-side. Retry the same idempotency key.
    void run("mandates",{accountant_id:id,duration_days:duration,request_key:attempt.current.key},()=>{setMessage(t.saved);setAccount("");attempt.current=null;void refresh();});
  }
  function revoke(row: OwnerMandate) {
    if (armed !== row.mandate_id || row.state === "revoked" || row.state === "expired") return;
    setMessage("");setArmed(null);
    void run(`mandates/${encodeURIComponent(row.mandate_id)}/revoke`,{},()=>{setMessage(t.revoked);void refresh(page?.offset??0);});
  }
  const button="rounded-lg border border-slate-500/30 px-3 py-2 text-sm font-medium disabled:opacity-50";
  return <section className="space-y-4" aria-busy={busy}>
    <header className="flex items-center justify-between gap-3"><div><h2 className="text-xl font-bold">{t.heading}</h2><p className="text-sm text-slate-500">{t.description}</p></div><button type="button" className={button} disabled={busy} onClick={()=>void refresh()}>{t.refresh}</button></header>
    {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
    <form className="grid gap-3 rounded-xl border border-slate-500/30 p-4" onSubmit={event=>{event.preventDefault();if(!busy)issue();}}>
      <label>{t.id}<input className="block w-full rounded border bg-transparent p-2" value={account} onChange={event=>{setAccount(event.target.value);setMessage("");}} required disabled={busy}/></label>
      <label>{t.duration}<input className="block w-full rounded border bg-transparent p-2" type="number" min={1} max={365} step={1} value={days} onChange={event=>setDays(event.target.value)} required disabled={busy}/></label>
      <button className={button} disabled={busy} type="submit">{t.issue}</button>
    </form>
    {page && !page.items.length && <p>{t.empty}</p>}
    {page?.items.map(row=><div className="flex flex-wrap gap-3 items-center justify-between rounded-xl border border-slate-500/30 p-4" key={row.mandate_id}>
      <div><p className="break-all font-medium">{row.accountant_id}</p><p className="text-sm">{status[row.state]} · {mandateExpiryLabel(row.expires_at,locale,timeZone)}</p></div>
      {row.state!=="revoked" && row.state!=="expired" && (armed===row.mandate_id ? <div className="flex gap-2"><button type="button" className={button} disabled={busy} onClick={()=>revoke(row)}>{t.confirm}</button><button type="button" className={button} onClick={()=>setArmed(null)}>{t.cancel}</button></div> : <button type="button" className={button} disabled={busy} onClick={()=>setArmed(row.mandate_id)}>{t.revoke}</button>)}
    </div>)}
    {page && <div className="flex gap-2">{page.offset>0 && <button className={button} disabled={busy} onClick={()=>void refresh(Math.max(0,page.offset-25))}>{status.previous}</button>}{page.has_more && <button className={button} disabled={busy} onClick={()=>void refresh(page.offset+25)}>{status.more}</button>}</div>}
  </section>;
}
