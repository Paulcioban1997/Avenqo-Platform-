// ISO accounting units, not Stripe settlement units. Never coerce a ledger amount to Number.
export function formatJournalMinor(minor: string, currency: string, locale: string, exponent: number): string {
  if (!/^-?\d+$/.test(minor) || !/^[A-Z]{3}$/.test(currency)) throw new Error("invalid_money");
  if (!Number.isInteger(exponent) || exponent < 0 || exponent > 4) throw new Error("invalid_minor_unit");
  const formatter = new Intl.NumberFormat(locale, {style:"currency", currency, currencyDisplay:"code", minimumFractionDigits:exponent, maximumFractionDigits:exponent});
  const scale = BigInt(10) ** BigInt(exponent);
  const amount = BigInt(minor);
  const negative = amount < BigInt(0);
  const magnitude = negative ? -amount : amount;
  const whole = magnitude / scale;
  const fraction = (magnitude % scale).toString().padStart(exponent, "0");
  const digits = new Intl.NumberFormat(locale, {useGrouping:false});
  const localized = Array.from(fraction, digit => digits.format(Number(digit))).join("");
  const signedWhole = negative ? (whole === BigInt(0) ? -0 : -whole) : whole;
  return formatter.formatToParts(signedWhole).map(part => part.type === "fraction" ? localized : part.value).join("");
}

