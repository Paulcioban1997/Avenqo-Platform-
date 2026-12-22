import { cookies } from "next/headers";
import type { Metadata } from "next";
import { globalV3Text } from "./global-v3-copy";
import { DEFAULT_LOCALE, resolveLocaleCode } from "./locales";
import { LOCALE_STORAGE_KEY } from "./locale-persistence";

export async function localizedPageMetadata(
  frenchTitle: string,
  englishTitle: string,
  extra: Omit<Metadata, "title"> = {},
): Promise<Metadata> {
  const jar = await cookies();
  const raw = jar.get(LOCALE_STORAGE_KEY)?.value;
  const locale = resolveLocaleCode(raw ? decodeURIComponent(raw) : DEFAULT_LOCALE);
  return {
    ...extra,
    title: globalV3Text(locale, frenchTitle, englishTitle),
  };
}
