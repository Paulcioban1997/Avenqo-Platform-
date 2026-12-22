"use client";

import { useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api-request";
import { getAuthHeaders } from "@/lib/api-headers";
import { useLocale } from "@/lib/i18n/locale-context";
import { getContractsUi } from "@/lib/i18n/contracts-ui-copy";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";
import { useOptionalSession } from "@/lib/session-context";

type Profile = Record<string, string | boolean>;
type Props = { onSaved?: (profile: Profile) => void };

/** The same canonical profile is used by contracts and tax preparations. */
export function CompanyLegalProfileForm(props: Props) {
  const session = useOptionalSession();
  return <LegalProfileEditor key={`${session?.identity?.company.id}:${session?.identity?.user.id}`} {...props} />;
}

function LegalProfileEditor({ onSaved }: Props) {
  const { locale } = useLocale();
  const t = (french: string, english: string) => globalV3Text(locale, french, english);
  const copy = getContractsUi(locale).copy;
  const [profile, setProfile] = useState<Record<string, string | boolean>>({});
  const [loading, setLoading] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await apiFetch("/api/v1/contracts/legal-profile", { headers: getAuthHeaders(), signal: controller.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (!controller.signal.aborted) { setProfile(data || {}); setLoaded(true); }
      } catch (err) {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : copy.validationError);
      } finally { if (!controller.signal.aborted) setLoading(false); }
    })();
    return () => controller.abort();
  }, [copy.validationError, loadAttempt]);
  const retryLoad = () => {
    setLoading(true);
    setLoaded(false);
    setError(null);
    setLoadAttempt(attempt => attempt + 1);
  };

  const fields: Array<[string, string, boolean, string?]> = [
    ["legal_name", copy.legalName, true], ["trade_name", copy.tradeName, false],
    ["country", copy.country, true], ["province_state", copy.province, true],
    ["registration_number", t("Immatriculation / NEQ (Québec)", "Registration / NEQ (Québec)"), false],
    ["business_number", t("Numéro d’entreprise fédéral (Canada) / identifiant national", "Federal business number (Canada) / national identifier"), false],
    ["tax_id_gst", "TPS / TVH / GST / HST", false], ["tax_id_qst", "TVQ / QST", false],
    ["tax_id_other", t("Autre identifiant fiscal / TVA", "Other tax identifier / VAT"), false],
    ["registered_address_street", copy.address, true], ["registered_address_city", copy.city, true],
    ["registered_address_state_province", copy.province, true],
    ["registered_address_postal_code", copy.postalCode, true], ["registered_address_country", copy.country, true],
    ["phone", copy.phone, true, "tel"], ["general_email", copy.professionalEmail, true, "email"],
    ["billing_email", copy.billingEmail, true, "email"],
    ["industry", t("Secteur d’activité", "Industry"), true],
    ["authorized_representative_first_name", copy.firstName, true],
    ["authorized_representative_last_name", copy.lastName, true],
    ["authorized_representative_email", t("Courriel du représentant autorisé", "Authorized representative email"), true, "email"],
    ["authorized_representative_title", copy.jobTitle, true],
  ];
  const change = (key: string, value: string | boolean) => { setSaved(false); setProfile(p => ({ ...p, [key]: value })); };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!loaded || saving) return;
    if (!String(profile.legal_entity_type || "").trim()) { setError(copy.validationError); return; }
    setSaving(true); setError(null); setSaved(false);
    try {
      const response = await apiFetch("/api/v1/contracts/legal-profile", {
        method: "POST", headers: { ...getAuthHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ ...profile, preferred_language: locale }),
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(Array.isArray(data.detail) ? data.detail.map((item: { message?: string; msg?: string }) => item.message || item.msg).join(" ") : typeof data.detail === "string" ? data.detail : copy.validationError);
      }
      const result = await response.json();
      setSaved(true);
      if (result.location_status === "unresolved") {
        setError(t(
          "Le profil est enregistré, mais le centre-ville n’a pas encore pu être vérifié. Aucun marqueur n’a été créé.",
          "The profile was saved, but the city center could not yet be verified. No marker was created.",
        ));
      }
      onSaved?.(profile);
    } catch (err) { setError(err instanceof Error ? err.message : copy.validationError); }
    finally { setSaving(false); }
  };
  if (loading) return <p role="status">{copy.pdfLoading}</p>;
  if (!loaded) return <div className="space-y-3" role="alert">
    <p>{error || copy.validationError}</p>
    <button type="button" onClick={retryLoad} className="rounded-xl bg-blue-600 px-5 py-3 font-semibold text-white">{t("Réessayer", "Retry")}</button>
  </div>;
  return <form onSubmit={save} className="space-y-5 rounded-2xl border border-slate-300 bg-white p-5 text-slate-900 dark:border-white/15 dark:bg-[#0B132B] dark:text-white">
    <h2 className="text-lg font-bold">{t("Identité légale et fiscale", "Legal and tax identity")}</h2>
    <p className="text-sm text-slate-600 dark:text-slate-300">{t("Renseignez les identifiants qui s’appliquent à votre entreprise. Ils alimentent ses documents fiscaux ; un champ absent restera signalé comme manquant.", "Enter the identifiers applicable to your company. They supply its tax documents; missing information remains explicitly marked.")}</p>
    <div className="grid gap-4 sm:grid-cols-2">
      <label className="text-sm">{t("Forme juridique", "Legal entity type")} *
        <select required name="legal_entity_type" value={String(profile.legal_entity_type || "")} onChange={e => change("legal_entity_type", e.target.value)} className="mt-1 block w-full rounded-lg border p-2 dark:bg-slate-900">
          <option value="">{t("Choisir", "Choose")}</option>
          <option value="Corporation">{t("Société par actions", "Corporation")}</option>
          <option value="Sole Proprietorship">{t("Entreprise individuelle", "Sole proprietorship")}</option>
          <option value="Partnership">{t("Société de personnes", "Partnership")}</option>
          {profile.legal_entity_type && !["Corporation", "Sole Proprietorship", "Partnership"].includes(String(profile.legal_entity_type)) && <option value={String(profile.legal_entity_type)}>{String(profile.legal_entity_type)}</option>}
        </select>
      </label>
      {fields.map(([key, label, required, type]) => <label key={key} className="text-sm">{label}{required ? " *" : ""}
        <input name={key} type={type || "text"} required={required} value={String(profile[key] ?? "")} onChange={e => change(key, e.target.value)} className="mt-1 block w-full rounded-lg border border-slate-300 bg-transparent p-2 dark:border-white/20" />
      </label>)}
      <label className="text-sm">{copy.legalCapacity} *
        <select required name="authorized_representative_capacity" value={String(profile.authorized_representative_capacity || "")} onChange={e => change("authorized_representative_capacity", e.target.value)} className="mt-1 block w-full rounded-lg border p-2 dark:bg-slate-900">
          <option value="">{t("Choisir", "Choose")}</option>
          {[["Owner", copy.capacityOwner], ["President", copy.capacityPresident], ["CEO", copy.capacityCeo], ["Authorized Director", copy.capacityDirector], ["Authorized Officer", copy.capacityOfficer], ["Authorized Representative", copy.capacityRepresentative]].map(([value,label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
    </div>
    <label className="flex items-start gap-2 text-sm"><input type="checkbox" required checked={profile.authorized_representative_authority_confirmed === true} onChange={e => change("authorized_representative_authority_confirmed", e.target.checked)} />{copy.authorityAttestation}</label>
    {error && <p role="alert" className="text-red-600 dark:text-red-300">{error}</p>}
    {saved && <p role="status" className="text-emerald-700 dark:text-emerald-300">{copy.profileSaved}</p>}
    <button disabled={saving} type="submit" className="rounded-xl bg-blue-600 px-5 py-3 font-semibold text-white disabled:opacity-50">{saving ? copy.saving : copy.saveProfile}</button>
  </form>;
}
