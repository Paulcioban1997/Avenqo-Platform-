"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowRight, Menu, X } from "lucide-react";
import { useState } from "react";
import { useLocale, useTranslations } from "@/lib/i18n/locale-context";
import { publicCommercialCopy } from "@/lib/i18n/public-commercial-copy";
import { RegionLanguageSelector } from "./region-language-selector";

export function Header() {
  const [open, setOpen] = useState(false);
  const t = useTranslations();
  const { locale } = useLocale();
  const copy = publicCommercialCopy(locale);
  const links = [
    [copy.home, "/"],
    [copy.solutions, "/#fonctionnalites"],
    [t.nav.modules, "/#modules"],
    [t.nav.pricing, "/pricing"],
    [copy.about, "/about"],
    [copy.contact, "/contact"],
  ];
  return (
    <header className="site-header">
      <div className="page-shell header-inner">
        <Link href="/" className="header-logo" aria-label="AVENQO">
          <Image src="/brand/avenqo-logo.png" alt="Avenqo" width={1920} height={864} priority />
        </Link>
        <nav className="desktop-nav">
          {links.map(([label, href]) => <Link href={href} key={label}>{label}</Link>)}
        </nav>
        <div className="header-actions">
          <RegionLanguageSelector />
          <Link href="/login">{t.common.login}</Link>
          <Link className="header-cta" href="/signup">{t.common.tryFree} <ArrowRight size={14} /></Link>
        </div>
        <button className="menu-button" onClick={() => setOpen(!open)} aria-label={open ? copy.closeMenu : copy.openMenu}>{open ? <X /> : <Menu />}</button>
      </div>
      {open && (
        <div className="mobile-nav">
          {links.map(([label, href]) => <Link href={href} key={label} onClick={() => setOpen(false)}>{label}</Link>)}
          <RegionLanguageSelector />
          <Link href="/login">{t.common.login}</Link>
          <Link className="header-cta" href="/signup">{t.common.tryFree}</Link>
        </div>
      )}
    </header>
  );
}
