"use client";

import { TRADING_COPY } from "@/lib/i18n/trading-copy";
import {
  TRADING_STREAM_COPY,
  normalizeStreamState,
  streamStateLabel,
  type TradingStreamState,
} from "@/lib/i18n/trading-stream-copy";
import type { LocaleCode } from "@/lib/i18n/types";

export interface PortfolioQuote {
  symbol: string;
  price: number;
  change_percent: number;
  updated_at: number;
  currency: string;
  freshness?: string;
  state?: string;
  source?: string;
  display?: {
    converted: boolean;
    rate: number | null;
    rate_date: string | null;
    source: string | null;
    original_currency: string;
    currency: string;
  };
}

interface TradingPortfolioCardProps {
  symbol: string;
  onSelectSymbol: (symbol: string) => void;
  locale: LocaleCode;
  displayCurrency: string;
  quotes?: PortfolioQuote[];
}

const MAX_OPPORTUNITIES = 5;

const compact = (value: string) => value.replace(/[^A-Za-z0-9]/g, "").toUpperCase();

const STATE_STYLES: Record<TradingStreamState, string> = {
  LIVE: "border-emerald-800/50 bg-emerald-950/80 text-emerald-400",
  DELAYED: "border-amber-800/50 bg-amber-950/80 text-amber-300",
  STALE: "border-orange-800/50 bg-orange-950/80 text-orange-300",
  DEGRADED: "border-orange-800/50 bg-orange-950/80 text-orange-300",
  UNAVAILABLE: "border-slate-700 bg-slate-900 text-slate-400",
};

function quoteState(quote: PortfolioQuote): TradingStreamState {
  return normalizeStreamState(quote.state ?? quote.freshness);
}

function formatTime(value: number, locale: string, empty: string): string {
  if (!Number.isFinite(value) || value <= 0) return empty;
  try {
    return new Date(value).toLocaleTimeString(locale);
  } catch {
    return new Date(value).toLocaleTimeString();
  }
}

export function TradingPortfolioCard({
  symbol,
  onSelectSymbol,
  locale,
  displayCurrency = "CAD",
  quotes = [],
}: TradingPortfolioCardProps) {
  const copy = TRADING_COPY[locale] || TRADING_COPY.fr;
  const stream = TRADING_STREAM_COPY[locale] || TRADING_STREAM_COPY.fr;

  const received = (Array.isArray(quotes) ? quotes : []).filter(
    (quote) =>
      Number.isFinite(quote.price) &&
      quote.price > 0 &&
      Number.isFinite(quote.updated_at) &&
      quote.updated_at > 0 &&
      quoteState(quote) !== "UNAVAILABLE",
  );
  const opportunities = [...received]
    .sort((left, right) => (Number(right.change_percent) || 0) - (Number(left.change_percent) || 0))
    .slice(0, MAX_OPPORTUNITIES);
  const converted = received.find((quote) => quote.display?.converted && typeof quote.display.rate === "number");
  const rateInfo = converted?.display;

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="rounded-2xl border border-slate-800 bg-slate-950/80 p-4 backdrop-blur-xl space-y-3">
        <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
          <div>
            <h3 className="text-sm font-bold text-white flex items-center gap-1.5">
              <span>💼</span> {copy.portfolioTitle}
            </h3>
            <p className="text-[10px] text-slate-400">{copy.portfolioSimulationNotice}</p>
          </div>
          <span className="rounded bg-cyan-950/80 px-2 py-0.5 text-[10px] font-mono font-bold text-cyan-400 border border-cyan-800/60">
            {displayCurrency}
          </span>
        </div>

        <div className="space-y-1" data-testid="portfolio-empty-state">
          <div className="text-xs text-slate-400">{copy.portfolioTotalValue}</div>
          <div className="text-2xl font-extrabold font-mono text-slate-500">—</div>
          <div className="text-xs font-semibold text-slate-300">{stream.portfolioNoPositions}</div>
          <div className="text-[11px] text-slate-500">{stream.portfolioNoPositionsHint}</div>
        </div>

        <div className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-2.5 text-[11px] text-slate-400">
          <div className="flex justify-between gap-2">
            <span>{stream.fxRateLabel}:</span>
            <span className="font-mono text-slate-200" data-testid="portfolio-fx-rate">
              {rateInfo && typeof rateInfo.rate === "number"
                ? `1 ${rateInfo.original_currency} = ${rateInfo.rate.toLocaleString(locale, { maximumFractionDigits: 6 })} ${rateInfo.currency}${
                    rateInfo.source || rateInfo.rate_date
                      ? ` (${[rateInfo.source, rateInfo.rate_date].filter(Boolean).join(", ")})`
                      : ""
                  }`
                : stream.fxRateUnavailable}
            </span>
          </div>
          <div className="flex justify-between gap-2 mt-1">
            <span>{stream.integrityLabel}:</span>
            <span className="text-emerald-400">{stream.integrityValue}</span>
          </div>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-950/80 p-4 backdrop-blur-xl space-y-3">
        <div className="border-b border-slate-800/80 pb-2">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-bold text-white flex items-center gap-1.5">
              <span>🚀</span> {copy.topOpportunities}
            </h3>
            <span className="text-[10px] text-slate-400">{stream.opportunitiesHint}</span>
          </div>
          <p className="text-[10px] text-slate-500">{stream.opportunitiesRanking}</p>
        </div>

        {opportunities.length === 0 ? (
          <div
            data-testid="opportunities-empty-state"
            className="rounded-xl border border-slate-800/60 bg-slate-900/40 p-3 text-xs text-slate-400"
          >
            {stream.opportunitiesEmpty}
          </div>
        ) : (
          <div className="space-y-1.5 max-h-[140px] overflow-y-auto pr-1 scrollbar-thin">
            {opportunities.map((opp) => {
              const state = quoteState(opp);
              const change = Number(opp.change_percent) || 0;
              return (
                <div
                  key={opp.symbol}
                  data-testid="opportunity-row"
                  onClick={() => onSelectSymbol(opp.symbol)}
                  className={`flex items-center justify-between rounded-xl border p-2 cursor-pointer transition ${
                    compact(opp.symbol) === compact(symbol)
                      ? "border-cyan-500/80 bg-cyan-950/30 text-white"
                      : "border-slate-800/60 bg-slate-900/40 hover:bg-slate-900 text-slate-300"
                  }`}
                >
                  <div>
                    <span className="text-xs font-bold text-white">{opp.symbol}</span>
                    <div className="text-[11px] font-mono text-slate-300">
                      {opp.price.toLocaleString(locale, { maximumFractionDigits: 2 })} {opp.currency}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {stream.sourceLabel}: {opp.source ?? "—"} · {stream.lastUpdateLabel}:{" "}
                      {formatTime(opp.updated_at, locale, stream.noTimestamp)}
                    </div>
                  </div>

                  <div className="text-right space-y-1">
                    <span
                      className={`inline-block rounded px-1.5 py-0.5 text-xs font-mono font-bold border ${
                        change >= 0
                          ? "bg-emerald-950/80 text-emerald-400 border-emerald-800/50"
                          : "bg-rose-950/80 text-rose-400 border-rose-800/50"
                      }`}
                    >
                      {change >= 0 ? "+" : ""}
                      {change.toFixed(2)} %
                    </span>
                    <div>
                      <span
                        data-testid="opportunity-state"
                        data-state={state}
                        className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-bold ${STATE_STYLES[state]}`}
                      >
                        {streamStateLabel(stream, state)}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
