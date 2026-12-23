"use client";

import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Clock, Loader2, MapPin, X } from "lucide-react";
import { apiFetch } from "@/lib/api-request";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export type GeolocationStatus = "geocoded" | "saved" | "pending_geocoding" | "failed";

export interface CompanyLocationState {
  company_name: string;
  street: string | null;
  city: string | null;
  province_state: string | null;
  postal_code: string | null;
  country: string;
  latitude: number | null;
  longitude: number | null;
  timezone: string | null;
  location_precision: string | null;
  geocoding_source: string | null;
  geolocation_status: GeolocationStatus;
}

interface VerifyResponse {
  geolocation_status: GeolocationStatus;
  latitude: number | null;
  longitude: number | null;
  resolved_city: string | null;
  resolved_country: string | null;
  resolved_region: string | null;
  timezone: string | null;
  location_precision: string | null;
  geocoding_source: string | null;
  message: string;
}

interface CompanyLocationModalProps {
  open: boolean;
  locale: string;
  onClose: () => void;
  onSaved: (state: CompanyLocationState) => void;
}

export function CompanyLocationModal({ open, locale, onClose, onSaved }: CompanyLocationModalProps) {
  const t = (fr: string, en: string) => globalV3Text(locale, fr, en);
  const [companyName, setCompanyName] = useState("");
  const [street, setStreet] = useState("");
  const [city, setCity] = useState("");
  const [provinceState, setProvinceState] = useState("");
  const [postalCode, setPostalCode] = useState("");
  const [country, setCountry] = useState("Canada");
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [verifyState, setVerifyState] = useState<VerifyResponse | null>(null);
  const [currentStatus, setCurrentStatus] = useState<GeolocationStatus>("saved");

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setVerifyState(null);
    setLoading(true);
    void apiFetch("/api/v1/global-intelligence/company-location", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error("location_load_failed");
        const data = (await res.json()) as CompanyLocationState;
        setCompanyName(data.company_name || "");
        setStreet(data.street || "");
        setCity(data.city || "");
        setProvinceState(data.province_state || "");
        setPostalCode(data.postal_code || "");
        setCountry(data.country || "Canada");
        setCurrentStatus(data.geolocation_status || "saved");
        if (data.latitude !== null && data.longitude !== null) {
          setVerifyState({
            geolocation_status: "geocoded",
            latitude: data.latitude,
            longitude: data.longitude,
            resolved_city: data.city,
            resolved_country: data.country,
            resolved_region: data.province_state,
            timezone: data.timezone,
            location_precision: data.location_precision,
            geocoding_source: data.geocoding_source,
            message: t("Coordonnées confirmées enregistrées.", "Confirmed coordinates stored."),
          });
        }
      })
      .catch(() => {
        setErrorMsg(t("Impossible de charger la localisation actuelle.", "Unable to load current location."));
      })
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  const handleVerify = async () => {
    if (!city.trim() || !country.trim()) {
      setErrorMsg(t("Veuillez renseigner la ville et le pays.", "Please enter both city and country."));
      return;
    }
    setErrorMsg(null);
    setVerifying(true);
    try {
      const res = await apiFetch("/api/v1/global-intelligence/company-location/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          company_name: companyName.trim() || undefined,
          street: street.trim() || undefined,
          city: city.trim(),
          province_state: provinceState.trim() || undefined,
          postal_code: postalCode.trim() || undefined,
          country: country.trim(),
        }),
      });
      if (!res.ok) throw new Error("verify_failed");
      const data = (await res.json()) as VerifyResponse;
      setVerifyState(data);
      setCurrentStatus(data.geolocation_status);
    } catch {
      setVerifyState({
        geolocation_status: "failed",
        latitude: null,
        longitude: null,
        resolved_city: null,
        resolved_country: null,
        resolved_region: null,
        timezone: null,
        location_precision: null,
        geocoding_source: null,
        message: t("La vérification géographique a échoué.", "Geographic verification failed."),
      });
      setCurrentStatus("failed");
    } finally {
      setVerifying(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!city.trim() || !country.trim()) {
      setErrorMsg(t("Veuillez renseigner la ville et le pays.", "Please enter both city and country."));
      return;
    }
    setErrorMsg(null);
    setSaving(true);
    try {
      const res = await apiFetch("/api/v1/global-intelligence/company-location", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          company_name: companyName.trim() || undefined,
          street: street.trim() || undefined,
          city: city.trim(),
          province_state: provinceState.trim() || undefined,
          postal_code: postalCode.trim() || undefined,
          country: country.trim(),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(String((err as { detail?: string }).detail || "save_failed"));
      }
      const saved = (await res.json()) as CompanyLocationState;
      onSaved(saved);
      onClose();
    } catch (err) {
      setErrorMsg(
        err instanceof Error && err.message !== "save_failed"
          ? err.message
          : t("Échec de l'enregistrement de la localisation.", "Failed to save company location."),
      );
    } finally {
      setSaving(false);
    }
  };

  const statusBadge = () => {
    const st = verifyState?.geolocation_status ?? currentStatus;
    if (st === "geocoded" && verifyState?.latitude !== null && verifyState?.longitude !== null) {
      return {
        cls: "border-emerald-400/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-200",
        icon: <CheckCircle2 size={14} />,
        text: t("Géolocalisé", "Geocoded"),
      };
    }
    if (st === "failed") {
      return {
        cls: "border-rose-400/40 bg-rose-500/15 text-rose-700 dark:text-rose-200",
        icon: <AlertCircle size={14} />,
        text: t("Échec de géolocalisation", "Geolocation failed"),
      };
    }
    if (st === "pending_geocoding") {
      return {
        cls: "border-amber-400/40 bg-amber-500/15 text-amber-700 dark:text-amber-200",
        icon: <Clock size={14} />,
        text: t("Géolocalisation en attente", "Pending geocoding"),
      };
    }
    return {
      cls: "border-cyan-400/40 bg-cyan-500/15 text-cyan-800 dark:text-cyan-200",
      icon: <MapPin size={14} />,
      text: t("Enregistré", "Saved"),
    };
  };

  const badge = statusBadge();

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="company-location-modal-title"
      data-testid="company-location-modal"
    >
      <div className="w-full max-w-lg rounded-3xl border border-cyan-400/25 bg-white p-6 shadow-2xl dark:bg-[#08172c] dark:text-white">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="company-location-modal-title" className="flex items-center gap-2 text-lg font-extrabold">
              <MapPin size={18} className="text-cyan-500" />
              {t("Localisation de l'entreprise", "Company Location")}
            </h2>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-300">
              {t(
                "Synchronisée avec le profil de votre entreprise et la planète 3D. Aucune coordonnée fictive n'est enregistrée.",
                "Synced with your company profile and the 3D globe. No fictional coordinates are saved.",
              )}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={t("Fermer", "Close")}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-white/10 dark:hover:text-white"
          >
            <X size={18} />
          </button>
        </div>

        <div className="mt-4 flex items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-bold ${badge.cls}`} data-testid="location-status-badge">
            {badge.icon}
            {badge.text}
          </span>
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-10 text-sm text-slate-400">
            <Loader2 size={18} className="me-2 animate-spin" />
            {t("Chargement...", "Loading...")}
          </div>
        ) : (
          <form onSubmit={handleSave} className="mt-4 space-y-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700 dark:text-slate-200">
                {t("Nom de l'entreprise", "Company name")}
              </label>
              <input
                type="text"
                value={companyName}
                onChange={(e) => setCompanyName(e.target.value)}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-500 dark:border-white/10 dark:bg-slate-950/60 dark:text-white"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-semibold text-slate-700 dark:text-slate-200">
                {t("Adresse professionnelle", "Business street address")}
              </label>
              <input
                type="text"
                value={street}
                onChange={(e) => setStreet(e.target.value)}
                placeholder={t("ex. 1000 Rue de la Gauchetière O.", "e.g. 1000 Main Street")}
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-500 dark:border-white/10 dark:bg-slate-950/60 dark:text-white"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700 dark:text-slate-200">
                  {t("Ville *", "City *")}
                </label>
                <input
                  type="text"
                  required
                  value={city}
                  onChange={(e) => {
                    setCity(e.target.value);
                    setVerifyState(null);
                  }}
                  placeholder={t("ex. Montréal", "e.g. Montreal")}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-500 dark:border-white/10 dark:bg-slate-950/60 dark:text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700 dark:text-slate-200">
                  {t("Province / État", "Province / State")}
                </label>
                <input
                  type="text"
                  value={provinceState}
                  onChange={(e) => {
                    setProvinceState(e.target.value);
                    setVerifyState(null);
                  }}
                  placeholder={t("ex. Québec", "e.g. Quebec")}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-500 dark:border-white/10 dark:bg-slate-950/60 dark:text-white"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700 dark:text-slate-200">
                  {t("Code postal", "Postal code")}
                </label>
                <input
                  type="text"
                  value={postalCode}
                  onChange={(e) => setPostalCode(e.target.value)}
                  placeholder="H3B 4W5"
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-500 dark:border-white/10 dark:bg-slate-950/60 dark:text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-semibold text-slate-700 dark:text-slate-200">
                  {t("Pays *", "Country *")}
                </label>
                <input
                  type="text"
                  required
                  value={country}
                  onChange={(e) => {
                    setCountry(e.target.value);
                    setVerifyState(null);
                  }}
                  placeholder="Canada"
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-cyan-500 dark:border-white/10 dark:bg-slate-950/60 dark:text-white"
                />
              </div>
            </div>

            {/* Verified preview */}
            {verifyState && (
              <div
                className={`rounded-2xl border p-3 text-xs ${
                  verifyState.geolocation_status === "geocoded" && verifyState.latitude !== null
                    ? "border-emerald-400/35 bg-emerald-500/10 text-emerald-900 dark:text-emerald-100"
                    : "border-rose-400/35 bg-rose-500/10 text-rose-900 dark:text-rose-100"
                }`}
                data-testid="location-verify-preview"
              >
                <p className="font-semibold">{verifyState.message}</p>
                {verifyState.latitude !== null && verifyState.longitude !== null && (
                  <dl className="mt-2 grid grid-cols-2 gap-1.5 text-[11px]">
                    <div>
                      <dt className="opacity-70">{t("Coordonnées", "Coordinates")}</dt>
                      <dd className="font-mono font-semibold">
                        {verifyState.latitude.toFixed(4)}, {verifyState.longitude.toFixed(4)}
                      </dd>
                    </div>
                    <div>
                      <dt className="opacity-70">{t("Fuseau horaire détecté", "Detected timezone")}</dt>
                      <dd className="font-mono font-semibold">{verifyState.timezone || "—"}</dd>
                    </div>
                    <div>
                      <dt className="opacity-70">{t("Lieu vérifié", "Verified place")}</dt>
                      <dd className="font-semibold">
                        {[verifyState.resolved_city, verifyState.resolved_country].filter(Boolean).join(" · ")}
                      </dd>
                    </div>
                    <div>
                      <dt className="opacity-70">{t("Source", "Source")}</dt>
                      <dd className="font-semibold">{verifyState.geocoding_source || "—"}</dd>
                    </div>
                  </dl>
                )}
              </div>
            )}

            {errorMsg && (
              <p role="alert" className="rounded-xl border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-200">
                {errorMsg}
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-3">
              <button
                type="button"
                onClick={() => void handleVerify()}
                disabled={verifying}
                className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-400/40 bg-cyan-500/10 px-3.5 py-2 text-xs font-bold text-cyan-800 hover:bg-cyan-500/20 disabled:opacity-50 dark:text-cyan-100"
              >
                {verifying ? <Loader2 size={14} className="animate-spin" /> : <MapPin size={14} />}
                {t("Vérifier la géolocalisation", "Verify geolocation")}
              </button>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 dark:border-white/10 dark:text-slate-200 dark:hover:bg-white/10"
                >
                  {t("Annuler", "Cancel")}
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00B4D8] px-4 py-2 text-xs font-bold text-white shadow-md hover:opacity-95 disabled:opacity-50"
                >
                  {saving && <Loader2 size={14} className="animate-spin" />}
                  {t("Enregistrer", "Save")}
                </button>
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
