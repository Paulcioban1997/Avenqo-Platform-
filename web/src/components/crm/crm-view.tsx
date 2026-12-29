"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import Image from "next/image";
import {
  Calendar as CalendarIcon,
  Users,
  Plus,
  Zap,
  TrendingUp,
  Settings,
  RefreshCw,
  Clock,
  Building,
  CalendarCheck,
  ChevronRight,
  LayoutDashboard,
  Megaphone,
  BarChart3,
  Bot,
  Sparkles,
  AlertTriangle,
} from "lucide-react";
import type { AppTranslations } from "@/lib/i18n/app-dictionary";
import { useLocale } from "@/lib/i18n/locale-context";
import { getAppTranslations } from "@/lib/i18n/app-dictionary";
import { localizeModuleName } from "@/lib/i18n/status-labels";
import { getAuthHeaders } from "@/lib/api-headers";
import { apiFetch, ApiRequestError } from "@/lib/api-request";
import { RequestFailure } from "@/components/ui/request-failure";
import { CRMKpiCards, type CRMKpis } from "./crm-kpi-cards";
import { CRMCalendarView } from "./crm-calendar-view";
import { CRMClientsView } from "./crm-clients-view";
import { CRMPipelinesView } from "./crm-pipelines-view";
import { CRMAutomationsView } from "./crm-automations-view";
import { CRMCalendarConnectionCard } from "./crm-calendar-connection-card";
import { BusinessHoursSettings } from "./business-hours-settings";
import { CRMServicesSettings } from "./crm-services-settings";
import { finiteMetric, validDate } from "./crm-format";
import { CRMCampaignsView } from "./crm-campaigns-view";
import { CRMReportsView } from "./crm-reports-view";
import { HorizontalScroller } from "@/components/shell/horizontal-scroller";
import { CRMCopilotPanel } from "./crm-copilot-panel";
import { AppointmentDetailsDrawer, type AppointmentItem } from "./appointment-details-drawer";
import { NewAppointmentModal } from "./new-appointment-modal";
import { CRMSetupWizard } from "./crm-setup-wizard";

export type CRMSubTab =
  | "overview"
  | "clients"
  | "appointments"
  | "pipelines"
  | "automations"
  | "campaigns"
  | "reports"
  | "connections";

interface CRMViewProps {
  t?: AppTranslations;
  activeSubTab?: CRMSubTab;
}

export function CRMView({ t: propT, activeSubTab = "overview" }: CRMViewProps) {
  const { locale } = useLocale();
  const t = propT || getAppTranslations(locale);
  const [currentTab, setCurrentTab] = useState<CRMSubTab>(() => {
    if (typeof window !== "undefined") {
      const p = new URLSearchParams(window.location.search).get("tab");
      if (p) return p as CRMSubTab;
    }
    return activeSubTab;
  });

  useEffect(() => {
    if (typeof window !== "undefined") {
      const p = new URLSearchParams(window.location.search).get("tab");
      if (p) setCurrentTab(p as CRMSubTab);
    }
  }, []);
  const [currentDate, setCurrentDate] = useState<Date>(new Date());
  const [kpis, setKpis] = useState<CRMKpis>({});
  const loadRevision = useRef(0);
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [services, setServices] = useState<{ id: string; name: string }[]>([]);
  const [employees, setEmployees] = useState<
    { id: string; first_name: string; last_name: string; color_code?: string | null }[]
  >([]);

  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<ApiRequestError | null>(null);
  const [companyName, setCompanyName] = useState<string>("");
  const [isMobileCopilotOpen, setIsMobileCopilotOpen] = useState(false);
  const [isDesktopCopilotOpen, setIsDesktopCopilotOpen] = useState(false);
  const [actionNotice, setActionNotice] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Drawers and Modals
  const [selectedAppointment, setSelectedAppointment] = useState<AppointmentItem | null>(null);
  const [isDrawerOpen, setIsDrawerOpen] = useState(false);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isWizardOpen, setIsWizardOpen] = useState(false);
  const [isHoursConfigured, setIsHoursConfigured] = useState<boolean>(true);
  const [appointmentToEdit, setAppointmentToEdit] = useState<AppointmentItem | null>(null);

  // Load CRM data from backend
  const loadCRMData = useCallback(async () => {
    const revision = ++loadRevision.current;
    setIsLoading(true);
    setLoadError(null);
    setKpis({});
    setAppointments([]);
    setCompanyName("");
    try {
      const headers = getAuthHeaders();
      const [kpiRes, appRes, srvRes, empRes, sumRes, googleRes, hoursRes] = await Promise.all([
        apiFetch("/api/v1/crm/kpis", { headers }),
        apiFetch("/api/v1/crm/appointments?limit=250", { headers }),
        apiFetch("/api/v1/crm/services", { headers }),
        apiFetch("/api/v1/crm/employees", { headers }),
        apiFetch("/api/v1/crm/summary", { headers }),
        apiFetch("/api/v1/crm/calendar/google/events", { headers }).catch(() => null),
        apiFetch("/api/v1/crm/settings/business-hours", { headers }),
      ]);
      if (revision !== loadRevision.current) return;

      if (kpiRes.ok) {
        const kData = await kpiRes.json();
        if (revision !== loadRevision.current) return;
        setKpis({
          active_clients: finiteMetric(kData?.active_clients),
          appointments_this_month: finiteMetric(kData?.appointments_this_month),
          attendance_rate_percent: finiteMetric(kData?.attendance_rate_percent),
          attendance_tracked_count: finiteMetric(kData?.attendance_tracked_count),
          total_revenue_generated: finiteMetric(kData?.total_revenue_generated),
          currency: typeof kData?.currency === "string" ? kData.currency : undefined,
        });
      }
      if (appRes.ok) {
        const aData = await appRes.json();
        if (revision !== loadRevision.current) return;
        const crmAppointments: AppointmentItem[] = Array.isArray(aData) ? aData.filter((item) => validDate(item?.start_time) && validDate(item?.end_time)) : [];
        const linkedEventIds = new Set(
          crmAppointments.map((appointment) => appointment.external_event_id).filter(Boolean),
        );
        const googleData = googleRes && googleRes.ok ? await googleRes.json() : { events: [] };
        if (revision !== loadRevision.current) return;
        const externalEvents: AppointmentItem[] = (googleData.events || [])
          .filter((event: { external_event_id: string }) => !linkedEventIds.has(event.external_event_id))
          .map((event: { external_event_id: string; title: string; start_time: string; end_time: string; duration_minutes: number; location?: string | null }) => ({
            id: `google:${event.external_event_id}`,
            client_id: "",
            client_name: "Google Calendar",
            title: event.title,
            start_time: event.start_time,
            end_time: event.end_time,
            duration_minutes: event.duration_minutes,
            status: "confirmed" as const,
            price: 0,
            currency: "CAD",
            notes: event.location || null,
            calendar_provider: "google",
            external_event_id: event.external_event_id,
            external_only: true,
          }));
        setAppointments([...crmAppointments, ...externalEvents]);
      }
      if (srvRes.ok) {
        const sData = await srvRes.json();
        if (revision !== loadRevision.current) return;
        setServices(sData || []);
      }
      if (empRes.ok) {
        const eData = await empRes.json();
        if (revision !== loadRevision.current) return;
        setEmployees(eData || []);
      }
      if (sumRes.ok) {
        const sumData = await sumRes.json();
        if (revision !== loadRevision.current) return;
        if (sumData.company_name) {
          setCompanyName(sumData.company_name);
        }
      }
      if (hoursRes && hoursRes.ok) {
        const hData = await hoursRes.json();
        if (revision !== loadRevision.current) return;
        const hoursObj = hData?.hours;
        const hasAnyOpen = hoursObj && typeof hoursObj === "object" && Object.values(hoursObj).some((val) => Array.isArray(val) && val.length > 0);
        setIsHoursConfigured(Boolean(hasAnyOpen));
      }
    } catch (error) {
      if (revision === loadRevision.current) setLoadError(error instanceof ApiRequestError ? error : new ApiRequestError("backend_error"));
    } finally {
      if (revision === loadRevision.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadCRMData();
    const changed = () => { void loadCRMData(); };
    const expired = () => { loadRevision.current++; setKpis({}); setAppointments([]); setCompanyName(""); setLoadError(new ApiRequestError("session_expired")); setIsLoading(false); };
    const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("avenqo-session") : null;
    if (channel) channel.onmessage = changed;
    window.addEventListener("avenqo:sources-changed", changed);
    window.addEventListener("avenqo:session-expired", expired);
    return () => { loadRevision.current++; channel?.close(); window.removeEventListener("avenqo:sources-changed", changed); window.removeEventListener("avenqo:session-expired", expired); };
  }, [loadCRMData]);

  // Listen for global entity select from search palette (Ctrl+K)
  useEffect(() => {
    function handleSelectEntity(e: CustomEvent) {
      const detail = e.detail;
      if (!detail) return;
      if (detail.type === "appointment" && detail.id) {
        const matched = appointments.find((a) => a.id === detail.id);
        if (matched) {
          setSelectedAppointment(matched);
          setIsDrawerOpen(true);
        }
      } else if (detail.type === "client") {
        setCurrentTab("clients");
      } else if (detail.type === "opportunity") {
        setCurrentTab("pipelines");
      }
    }
    window.addEventListener("crm:select-entity" as any, handleSelectEntity);
    return () => window.removeEventListener("crm:select-entity" as any, handleSelectEntity);
  }, [appointments]);

  // Appointment Drawer Actions
  const handleSelectAppointment = (app: AppointmentItem) => {
    setSelectedAppointment(app);
    setIsDrawerOpen(true);
  };

  const handleStatusChange = async (id: string, newStatus: string) => {
    const response = await apiFetch(
      newStatus === "cancelled"
        ? `/api/v1/crm/appointments/${id}/cancel`
        : `/api/v1/crm/appointments/${id}`,
      {
      method: newStatus === "cancelled" ? "POST" : "PUT",
      headers: {
        "Content-Type": "application/json",
        ...getAuthHeaders(),
      },
      body: newStatus === "cancelled" ? undefined : JSON.stringify({ status: newStatus }),
    });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(typeof error?.detail === "string" ? error.detail : t.crm.actions.mutationError);
    }
    // Refresh without full page reload
    await loadCRMData();
    if (selectedAppointment && selectedAppointment.id === id) {
      setSelectedAppointment({
        ...selectedAppointment,
        status: newStatus as any,
      });
    }
    setActionNotice({
      type: "success",
      text: newStatus === "cancelled" ? t.crm.actions.cancelSuccess : t.crm.actions.markCompleted,
    });
  };

  const handleDeleteAppointment = async (id: string) => {
    const response = await apiFetch(`/api/v1/crm/appointments/${id}`, {
      method: "DELETE",
      headers: getAuthHeaders(),
    });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(typeof error?.detail === "string" ? error.detail : t.crm.actions.mutationError);
    }
    await loadCRMData();
    setSelectedAppointment(null);
    setIsDrawerOpen(false);
    setActionNotice({ type: "success", text: t.crm.actions.deleteSuccess });
  };

  const handleRescheduleClick = (appointment: AppointmentItem) => {
    setIsDrawerOpen(false);
    setAppointmentToEdit(appointment);
    setIsModalOpen(true);
  };

  const handleNewAppointmentClick = () => {
    setAppointmentToEdit(null);
    setIsModalOpen(true);
  };

  const formattedCurrentDate = new Date().toLocaleDateString(locale === "fr" ? "fr-CA" : "en-US", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });

  const isFr = locale.startsWith("fr");
  const navTabs = [
    { id: "overview", label: isFr ? "Vue d'ensemble" : (t.crm.tabs.overview || "Overview"), icon: LayoutDashboard },
    { id: "clients", label: isFr ? "Clients" : (t.crm.tabs.clients || "Clients"), icon: Users },
    { id: "pipelines", label: isFr ? "Opportunités" : (t.crm.tabs.pipelines || "Opportunities"), icon: TrendingUp },
    { id: "appointments", label: isFr ? "Rendez-vous" : (t.crm.tabs.appointments || "Appointments"), icon: CalendarIcon },
    { id: "automations", label: isFr ? "Communications et suivi" : "Communications & follow-up", icon: Zap },
  ];

  if (loadError) return <RequestFailure error={loadError} retry={() => { void loadCRMData(); }} />;
  if (isLoading) return <div role="status">{t.crm.calendar.loadingAppointments}</div>;

  return (
    <div className="flex gap-6 items-start animate-in fade-in duration-300">
      {/* LEFT / CENTER: MAIN CRM WORKSPACE */}
      <div className="flex-1 min-w-0 space-y-6">
        {/* CRM HEADER */}
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 bg-white dark:bg-[#0B132B] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="min-w-0 flex items-center gap-3.5">
            <Image
              src="/brand/avenqo-icon.png"
              alt={localizeModuleName("crm", locale)}
              width={42}
              height={42}
              className="rounded-xl object-contain shadow-sm shadow-blue-500/20 shrink-0"
            />
            <div className="min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
                <Building className="w-3.5 h-3.5 text-[#0076FF]" />
                <span className="font-bold text-slate-700 dark:text-slate-200">{companyName || "Avenqo"}</span>
                <span>•</span>
                <span className="capitalize">{formattedCurrentDate}</span>
              </div>
              <h1 className="text-xl font-extrabold text-slate-900 dark:text-white tracking-tight">
                {localizeModuleName("crm", locale)}
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-2.5 w-full sm:w-auto">
            <button
              onClick={() => setIsWizardOpen(true)}
              className="flex items-center gap-2 px-3.5 py-2.5 rounded-xl border border-blue-200 dark:border-blue-900 bg-blue-50/70 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 hover:bg-blue-100 transition text-xs font-semibold"
              title="Configuration des horaires et services"
            >
              <Clock className="w-4 h-4 text-[#0076FF]" />
              <span className="hidden sm:inline">Horaires & Services</span>
            </button>

            <button
              onClick={() => setCurrentTab("connections")}
              className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700 transition"
              title={isFr ? "Connexions calendrier & paramètres CRM" : "Calendar connections & CRM settings"}
              aria-label={isFr ? "Connexions calendrier" : "Calendar connections"}
            >
              <Settings className="w-4 h-4" />
            </button>

            <button
              onClick={() => loadCRMData()}
              className="p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-700 transition"
              title={t.crm.actions.syncNow}
            >
              <RefreshCw className={`w-4 h-4 ${isLoading ? "animate-spin" : ""}`} />
            </button>

            {/* Desktop Collapsible Copilot Toggle */}
            <button
              type="button"
              onClick={() => setIsDesktopCopilotOpen((v) => !v)}
              className="hidden lg:inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl border border-blue-200 dark:border-blue-900 bg-blue-50 dark:bg-blue-950/50 text-[#0076FF] dark:text-[#00D4FF] hover:bg-blue-100 transition text-xs font-semibold"
              title={isFr ? "Afficher ou replier l'assistant IA" : "Toggle AI assistant"}
            >
              <Sparkles className="w-4 h-4" />
              <span>{isDesktopCopilotOpen ? (isFr ? "Replier IA" : "Hide AI") : (isFr ? "Assistant IA" : "AI Assistant")}</span>
            </button>

            {/* Mobile Copilot Trigger */}
            <button
              onClick={() => setIsMobileCopilotOpen(true)}
              className="lg:hidden p-2.5 rounded-xl border border-blue-200 dark:border-blue-900 bg-blue-50 dark:bg-blue-950/50 text-[#0076FF] dark:text-[#00D4FF] hover:bg-blue-100 transition"
              title={t.shell.copilotButton}
            >
              <Sparkles className="w-4 h-4" />
            </button>

            <button
              onClick={handleNewAppointmentClick}
              className="flex-1 sm:flex-initial px-5 py-2.5 text-xs font-bold rounded-xl bg-gradient-to-r from-[#0076FF] to-[#00D4FF] text-white shadow-md hover:shadow-lg hover:opacity-95 transition flex items-center justify-center gap-2"
            >
              <Plus className="w-4 h-4" />
              <span>{t.crm.header.newAppointment}</span>
            </button>
          </div>
        </div>

        {actionNotice && (
          <div
            role="status"
            className={`rounded-xl border px-4 py-3 text-sm ${actionNotice.type === "success" ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-red-200 bg-red-50 text-red-700"}`}
          >
            {actionNotice.text}
          </div>
        )}

        {/* UNCONFIGURED BUSINESS HOURS BANNER */}
        {!isHoursConfigured && (
          <div
            data-testid="crm-business-hours-unconfigured-banner"
            className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 p-4 rounded-2xl bg-amber-500/10 border border-amber-500/30 text-amber-900 dark:text-amber-200 animate-in fade-in duration-200"
          >
            <div className="flex items-center gap-3">
              <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0" />
              <div>
                <p className="text-sm font-bold">Horaires d'ouverture non configurés</p>
                <p className="text-xs text-amber-800/80 dark:text-amber-300/80">
                  Votre entreprise n'a pas encore défini ses plages de disponibilité. L'IA centrale et la prise de rendez-vous automatique sont suspendues tant que les horaires ne sont pas définis.
                </p>
              </div>
            </div>
            <button
              onClick={() => setIsWizardOpen(true)}
              className="px-4 py-2 text-xs font-bold rounded-xl bg-amber-600 hover:bg-amber-700 text-white transition shrink-0 shadow-sm"
            >
              Configurer maintenant
            </button>
          </div>
        )}

        {/* CRM SUB-NAVIGATION TABS (Item 4) */}
        <HorizontalScroller className="border-b border-slate-200 pb-2 dark:border-slate-800">
          <div className="flex w-max items-center gap-1.5">
          {navTabs.map((tab) => {
            const Icon = tab.icon;
            const isActive = currentTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setCurrentTab(tab.id as CRMSubTab)}
                className={`flex items-center gap-2 whitespace-nowrap rounded-xl px-4 py-2 text-xs font-semibold transition ${
                  isActive
                    ? "bg-[#0076FF]/10 text-[#0076FF] dark:text-[#00D4FF] dark:bg-blue-950/50 border border-blue-200/50 dark:border-blue-800/40"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800/60"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{tab.label}</span>
              </button>
            );
          })}
          </div>
        </HorizontalScroller>

        {/* REAL DATA KPI CARDS — shown ONLY on Overview to prevent repetition across tabs */}
        {currentTab === "overview" && <CRMKpiCards kpis={kpis} t={t} isLoading={isLoading} />}

        {/* MAIN VIEW SECTIONS */}
        {currentTab === "overview" && (
          <div className="space-y-4">
            <div className="grid gap-4 lg:grid-cols-2">
              <section className="rounded-2xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-[#0B132B]">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h2 className="text-sm font-bold text-slate-900 dark:text-white">
                    {isFr ? "Prochains rendez-vous" : "Upcoming appointments"}
                  </h2>
                  <button
                    type="button"
                    onClick={() => setCurrentTab("appointments")}
                    className="text-xs font-semibold text-[#0076FF] dark:text-[#00D4FF] hover:underline"
                  >
                    {isFr ? "Ouvrir le calendrier →" : "Open calendar →"}
                  </button>
                </div>
                {(() => {
                  const upcoming = appointments
                    .filter((apt) => apt.start_time && new Date(apt.start_time).getTime() >= Date.now() - 30 * 60_000)
                    .sort((a, b) => new Date(a.start_time).getTime() - new Date(b.start_time).getTime())
                    .slice(0, 6);
                  if (upcoming.length === 0) {
                    return (
                      <p className="text-xs text-slate-500 dark:text-slate-400">
                        {isFr ? "Aucun rendez-vous à venir." : "No upcoming appointments."}
                      </p>
                    );
                  }
                  return (
                    <ul className="divide-y divide-slate-100 dark:divide-slate-800/70">
                      {upcoming.map((apt) => (
                        <li key={apt.id}>
                          <button
                            type="button"
                            onClick={() => handleSelectAppointment(apt)}
                            className="flex w-full items-center justify-between gap-3 py-2.5 text-left text-xs hover:bg-slate-50 dark:hover:bg-slate-800/40 rounded-lg px-2 transition"
                          >
                            <div className="min-w-0">
                              <p className="font-semibold text-slate-900 dark:text-white truncate">
                                {apt.client_name || apt.title || (isFr ? "Rendez-vous" : "Appointment")}
                              </p>
                              <p className="text-slate-500 dark:text-slate-400 truncate">
                                {apt.service_name || ""}
                              </p>
                            </div>
                            <span className="shrink-0 font-mono text-[11px] text-slate-600 dark:text-slate-300">
                              {apt.start_time ? new Date(apt.start_time).toLocaleString(locale, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "—"}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  );
                })()}
              </section>
              <CRMReportsView t={t} />
            </div>
          </div>
        )}

        {currentTab === "appointments" && (
          <CRMCalendarView
            appointments={appointments}
            services={services}
            employees={employees}
            currentDate={currentDate}
            onDateChange={setCurrentDate}
            onSelectAppointment={handleSelectAppointment}
            onNewAppointmentClick={handleNewAppointmentClick}
            isLoading={isLoading}
            t={t}
          />
        )}

        {currentTab === "clients" && <CRMClientsView t={t} />}

        {currentTab === "pipelines" && <CRMPipelinesView t={t} />}

        {currentTab === "automations" && <CRMAutomationsView t={t} />}

        {currentTab === "campaigns" && <CRMCampaignsView t={t} />}

        {currentTab === "reports" && <CRMReportsView t={t} />}

        {currentTab === "connections" && (
          <div className="space-y-6">
            <CRMCalendarConnectionCard t={t} />
            <CRMServicesSettings />
            <BusinessHoursSettings />
          </div>
        )}
      </div>

      {/* RIGHT: COLLAPSIBLE AVENQO COPILOT PANEL — gives calendar full width by default */}
      {isDesktopCopilotOpen && (
        <div className="hidden lg:block shrink-0">
          <CRMCopilotPanel
            t={t}
            userName={companyName}
            onClose={() => setIsDesktopCopilotOpen(false)}
            onAppointmentCreated={() => {
              loadCRMData();
            }}
            onOpenAppointment={() => {
              setCurrentTab("appointments");
              setIsModalOpen(true);
            }}
          />
        </div>
      )}

      {/* MOBILE / TABLET FLOATING COPILOT DRAWER */}
      {isMobileCopilotOpen && (
        <CRMCopilotPanel
          t={t}
          userName={companyName}
          isFloating={true}
          onClose={() => setIsMobileCopilotOpen(false)}
          onAppointmentCreated={() => {
            loadCRMData();
          }}
          onOpenAppointment={() => {
            setCurrentTab("appointments");
            setIsModalOpen(true);
          }}
        />
      )}

      {/* SLIDE-OVER APPOINTMENT DETAILS DRAWER */}
      <AppointmentDetailsDrawer
        appointment={selectedAppointment}
        isOpen={isDrawerOpen}
        onClose={() => setIsDrawerOpen(false)}
        onStatusChange={handleStatusChange}
        onDelete={handleDeleteAppointment}
        onRescheduleClick={handleRescheduleClick}
        t={t}
      />

      {/* NEW / RESCHEDULE APPOINTMENT MODAL */}
      <NewAppointmentModal
        isOpen={isModalOpen}
        onClose={() => {
          setIsModalOpen(false);
          setAppointmentToEdit(null);
        }}
        onSuccess={() => {
          loadCRMData();
        }}
        initialAppointment={appointmentToEdit}
        t={t}
      />

      {/* CRM SETUP WIZARD (BUSINESS HOURS, SERVICES, TIMEZONE) */}
      <CRMSetupWizard
        isOpen={isWizardOpen}
        onClose={() => setIsWizardOpen(false)}
        onComplete={() => {
          setIsWizardOpen(false);
          void loadCRMData();
        }}
        t={t}
      />
    </div>
  );
}
