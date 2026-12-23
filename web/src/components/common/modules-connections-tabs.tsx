"use client";

import Link from "next/link";
import { Boxes, Plug, FileSpreadsheet } from "lucide-react";
import { useLocale } from "@/lib/i18n/locale-context";
import { globalV3Text } from "@/lib/i18n/global-v3-copy";

export function ModulesConnectionsTabs({ active }: { active: "modules" | "connections" | "files" }) {
  const { locale } = useLocale();
  const tx = (french: string, english: string) => globalV3Text(locale, french, english);

  const tabs = [
    { key: "modules" as const, href: "/workspace/modules", label: tx("Mes modules", "My modules"), icon: Boxes },
    { key: "connections" as const, href: "/connections", label: tx("Connexions", "Connections"), icon: Plug },
    { key: "files" as const, href: "/data", label: tx("Fichiers", "Files"), icon: FileSpreadsheet },
  ];

  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 border-b border-slate-200 pb-2 dark:border-white/10" role="tablist">
      {tabs.map((tab) => {
        const Icon = tab.icon;
        const isActive = active === tab.key;
        return (
          <Link
            key={tab.key}
            href={tab.href}
            role="tab"
            aria-selected={isActive}
            className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition ${
              isActive
                ? "bg-gradient-to-r from-[#0076FF] to-[#00B4D8] text-white shadow-sm"
                : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-white/[0.06]"
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            <span>{tab.label}</span>
          </Link>
        );
      })}
    </div>
  );
}
