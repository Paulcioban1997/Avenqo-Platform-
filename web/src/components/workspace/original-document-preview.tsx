"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Minimize2,
  RotateCw,
  Search,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { apiFetch } from "@/lib/api-request";

type Original = { bytes: ArrayBuffer; type: "pdf" | "image" | "text" | "office"; url?: string };
type PdfTask = import("pdfjs-dist").PDFDocumentLoadingTask;
type PdfLoad = {
  endpoint: string;
  refs: Set<symbol>;
  task: PdfTask | null;
  ready: Promise<import("pdfjs-dist").PDFDocumentProxy | null>;
};

// The list thumbnail and the inspection dialog both preview one file. The first
// caller parses it; the second reuses that pdf.js task. A full preview registers
// as a listener before the thumbnail releases, so opening the dialog does not
// destroy the task and parse the same bytes again.
const pdfLoads = new Map<string, PdfLoad>();
const pdfListeners = new Map<string, number>();

function pdfCacheKey(endpoint: string, bytes: ArrayBuffer): string {
  const view = new Uint8Array(bytes, 0, Math.min(bytes.byteLength, 48));
  let hash = bytes.byteLength >>> 0;
  for (let i = 0; i < view.length; i += 1) hash = Math.imul(hash, 33) + view[i];
  return `${endpoint}:${hash >>> 0}`;
}

function releaseIdleLoads(endpoint: string) {
  for (const [key, entry] of pdfLoads) {
    if (entry.endpoint === endpoint && entry.refs.size === 0) {
      pdfLoads.delete(key);
      void entry.task?.destroy();
    }
  }
}

function listenForPdf(endpoint: string): () => void {
  pdfListeners.set(endpoint, (pdfListeners.get(endpoint) ?? 0) + 1);
  return () => {
    const next = (pdfListeners.get(endpoint) ?? 1) - 1;
    if (next <= 0) pdfListeners.delete(endpoint);
    else pdfListeners.set(endpoint, next);
    if (next <= 0) releaseIdleLoads(endpoint);
  };
}

function releasePdf(key: string, owner: symbol) {
  const entry = pdfLoads.get(key);
  if (!entry?.refs.delete(owner)) return;
  if (entry.refs.size > 0 || pdfListeners.has(entry.endpoint)) return;
  pdfLoads.delete(key);
  void entry.task?.destroy();
}

function sharePdf(key: string, endpoint: string, bytes: ArrayBuffer, owner: symbol): PdfLoad {
  const existing = pdfLoads.get(key);
  if (existing) {
    existing.refs.add(owner);
    return existing;
  }
  const entry: PdfLoad = {
    endpoint,
    refs: new Set([owner]),
    task: null,
    ready: Promise.resolve(null),
  };
  entry.ready = (async () => {
    const pdfjs = await import("pdfjs-dist");
    const stillNeeded = entry.refs.size > 0 || pdfListeners.has(endpoint);
    if (!stillNeeded) return null;
    pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
    const task = pdfjs.getDocument({ data: bytes.slice(0), isEvalSupported: false });
    entry.task = task;
    if (entry.refs.size === 0 && !pdfListeners.has(endpoint)) {
      pdfLoads.delete(key);
      void task.destroy();
      return null;
    }
    return task.promise;
  })();
  pdfLoads.set(key, entry);
  return entry;
}

// Only passive formats are rendered. Never execute uploaded HTML/SVG/macros or
// send private documents to a public Office/Google preview service.
export function originalType(filename: string): Original["type"] | null {
  const ext = filename.split(".").pop()?.toLowerCase();
  if (ext === "pdf") return "pdf";
  if (["png", "jpg", "jpeg"].includes(ext || "")) return "image";
  if (["txt", "md", "csv", "tsv", "json"].includes(ext || "")) return "text";
  if (["docx", "xlsx", "xlsm", "xls", "tiff", "tif", "webp"].includes(ext || "")) return "office";
  return null;
}

function isRasterViaPreview(filename: string): boolean {
  const ext = filename.split(".").pop()?.toLowerCase();
  return ["tiff", "tif", "webp"].includes(ext || "");
}

export function OriginalDocumentPreview({
  endpoint,
  filename,
  fr,
  compact = false,
  suspended = false,
}: {
  endpoint: string;
  filename: string;
  fr: boolean;
  compact?: boolean;
  suspended?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const viewerBox = useRef<HTMLDivElement>(null);
  const pdfOwner = useRef(Symbol("pdf-preview"));
  const canvas = useRef<HTMLCanvasElement>(null);
  const [visible, setVisible] = useState(!compact);
  const [original, setOriginal] = useState<Original | null>(null);
  const [error, setError] = useState(false);
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [pdf, setPdf] = useState<import("pdfjs-dist").PDFDocumentProxy | null>(null);
  const [zoom, setZoom] = useState(100);
  const [rotation, setRotation] = useState(0);
  const [hostWidth, setHostWidth] = useState(720);
  const [fullscreen, setFullscreen] = useState(false);
  const [rendering, setRendering] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchMatches, setSearchMatches] = useState<number[]>([]);
  const [searching, setSearching] = useState(false);
  const type = originalType(filename);
  const rasterPreview = isRasterViaPreview(filename);

  useLayoutEffect(() => {
    if (compact || suspended) return;
    return listenForPdf(endpoint);
  }, [compact, suspended, endpoint]);

  // Measure actual container width so opening a <dialog> never renders at 0px
  useEffect(() => {
    if (compact || !viewerBox.current || typeof ResizeObserver === "undefined") return;
    const el = viewerBox.current;
    const update = () => {
      const w = Math.floor(el.clientWidth);
      if (w > 120) setHostWidth(w);
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [compact, original]);

  useEffect(() => {
    const onFsChange = () => setFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  useEffect(() => {
    if (!compact || !host.current || typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { rootMargin: "150px" },
    );
    observer.observe(host.current);
    return () => observer.disconnect();
  }, [compact]);

  useEffect(() => {
    if (!visible || !type) return;
    const controller = new AbortController();
    let url: string | undefined;
    queueMicrotask(() => {
      if (controller.signal.aborted) return;
      setOriginal(null);
      setError(false);
      setPage(1);
      setCount(0);
      setRotation(0);
      setSearchMatches([]);
    });
    void (async () => {
      try {
        const target = type === "office" ? endpoint.replace(/\/original$/, "/preview") : endpoint;
        const response = await apiFetch(target, { signal: controller.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const bytes = await response.arrayBuffer();
        if (controller.signal.aborted) return;
        if (type === "image" || type === "pdf") {
          const mime =
            type === "pdf"
              ? "application/pdf"
              : filename.toLowerCase().endsWith(".png")
              ? "image/png"
              : "image/jpeg";
          url = URL.createObjectURL(new Blob([bytes], { type: mime }));
        }
        setOriginal({ bytes, type, url });
      } catch {
        if (!controller.signal.aborted) setError(true);
      }
    })();
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [endpoint, filename, type, visible]);

  useEffect(() => {
    if (suspended || !original || original.type !== "pdf") return;
    let cancelled = false;
    const key = pdfCacheKey(endpoint, original.bytes);
    const entry = sharePdf(key, endpoint, original.bytes, pdfOwner.current);
    queueMicrotask(() => {
      if (!cancelled) setPdf(null);
    });
    void (async () => {
      try {
        const loaded = await entry.ready;
        if (cancelled || !loaded) return;
        setCount(loaded.numPages);
        setPdf(loaded);
      } catch {
        if (!cancelled) {
          setError(true);
          setRendering(false);
        }
      }
    })();
    return () => {
      cancelled = true;
      releasePdf(key, pdfOwner.current);
    };
  }, [original, suspended, endpoint]);

  useEffect(() => {
    if (!pdf) return;
    let cancelled = false;
    let render: import("pdfjs-dist").RenderTask | undefined;
    queueMicrotask(() => {
      if (!cancelled) setRendering(true);
    });
    void (async () => {
      try {
        const documentPage = await pdf.getPage(Math.min(page, pdf.numPages));
        if (cancelled || !canvas.current) return;
        const natural = documentPage.getViewport({ scale: 1, rotation });
        const width = compact ? 240 : Math.max(280, hostWidth - 40);
        const cssScale = (width / Math.max(1, natural.width)) * (zoom / 100);
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = documentPage.getViewport({ scale: cssScale * ratio, rotation });
        const context = canvas.current.getContext("2d");
        if (!context) throw new Error("canvas unavailable");
        canvas.current.width = Math.floor(viewport.width);
        canvas.current.height = Math.floor(viewport.height);
        canvas.current.style.width = `${viewport.width / ratio}px`;
        canvas.current.style.height = `${viewport.height / ratio}px`;
        render = documentPage.render({ canvasContext: context, viewport });
        await render.promise;
        if (!cancelled) setRendering(false);
      } catch {
        if (!cancelled) {
          setError(true);
          setRendering(false);
        }
      }
    })();
    return () => {
      cancelled = true;
      render?.cancel();
    };
  }, [pdf, page, zoom, rotation, hostWidth, compact]);

  // Text search across PDF pages or decoded text
  const runSearch = async () => {
    const q = searchQuery.trim().toLowerCase();
    if (!q || !original) {
      setSearchMatches([]);
      return;
    }
    if (pdf && typeof pdf.getPage === "function") {
      setSearching(true);
      try {
        const hits: number[] = [];
        for (let i = 1; i <= pdf.numPages; i += 1) {
          const p = await pdf.getPage(i);
          if (typeof p.getTextContent === "function") {
            const tc = await p.getTextContent();
            const joined = tc.items
              .map((it) => ("str" in it ? String(it.str) : ""))
              .join(" ")
              .toLowerCase();
            if (joined.includes(q)) hits.push(i);
          }
        }
        setSearchMatches(hits);
        if (hits.length > 0) setPage(hits[0]);
      } finally {
        setSearching(false);
      }
    }
  };

  const textDecoded = useMemo(() => {
    if (!original || (original.type !== "text" && original.type !== "office")) return "";
    return new TextDecoder().decode(original.bytes);
  }, [original]);

  const textHitCount = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q || original?.type !== "text") return 0;
    return textDecoded.toLowerCase().split(q).length - 1;
  }, [original?.type, searchQuery, textDecoded]);

  const fitWidth = () => setZoom(100);
  const fitPage = () => setZoom(75);
  const toggleFullscreen = async () => {
    const target = host.current;
    if (!target) return;
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await target.requestFullscreen();
    } catch {
      // Ignore if fullscreen is blocked by browser policy
    }
  };

  const officeScale = zoom / 100;
  const officeBaseWidth = 900;
  const officeBaseHeight = 1080;

  const unavailable = !type || error;
  return (
    <div
      ref={host}
      className={
        compact
          ? "h-44 overflow-hidden rounded-xl bg-slate-100 dark:bg-slate-800"
          : "min-w-0 space-y-3 rounded-2xl bg-slate-950/95 p-3 text-slate-100 border border-cyan-500/20"
      }
    >
      {!compact && !unavailable && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 bg-slate-900/90 px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {type === "pdf" && (
              <div className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-slate-950/70 px-2 py-1">
                <button
                  type="button"
                  aria-label={fr ? "Page précédente" : "Previous page"}
                  disabled={page <= 1}
                  onClick={() => setPage((p) => p - 1)}
                  className="rounded p-0.5 hover:bg-white/10 disabled:opacity-35"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </button>
                <span className="min-w-[54px] text-center font-mono text-[11px] text-cyan-100">
                  {fr ? "Page" : "Page"} {page} / {count || "…"}
                </span>
                <button
                  type="button"
                  aria-label={fr ? "Page suivante" : "Next page"}
                  disabled={page >= count}
                  onClick={() => setPage((p) => p + 1)}
                  className="rounded p-0.5 hover:bg-white/10 disabled:opacity-35"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="flex items-center gap-1.5 rounded-lg border border-white/10 bg-slate-950/70 px-2 py-1">
              <button
                type="button"
                aria-label={fr ? "Réduire le zoom" : "Zoom out"}
                disabled={zoom <= 50}
                onClick={() => setZoom((z) => Math.max(50, z - 25))}
                className="rounded p-0.5 hover:bg-white/10 disabled:opacity-35"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </button>
              <output aria-label="Zoom" className="min-w-[40px] text-center font-mono text-[11px] text-cyan-100">
                {zoom}%
              </output>
              <button
                type="button"
                aria-label={fr ? "Agrandir le zoom" : "Zoom in"}
                disabled={zoom >= 300}
                onClick={() => setZoom((z) => Math.min(300, z + 25))}
                className="rounded p-0.5 hover:bg-white/10 disabled:opacity-35"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </button>
            </div>

            <button
              type="button"
              onClick={fitWidth}
              className="rounded-lg border border-white/10 bg-slate-950/70 px-2.5 py-1 text-[11px] font-medium text-cyan-100 hover:border-cyan-400/50 hover:bg-cyan-500/10"
            >
              {fr ? "Ajuster" : "Fit"}
            </button>
            <button
              type="button"
              onClick={fitPage}
              className="rounded-lg border border-white/10 bg-slate-950/70 px-2.5 py-1 text-[11px] font-medium text-slate-200 hover:border-cyan-400/50 hover:bg-cyan-500/10"
            >
              {fr ? "Ajuster page" : "Fit page"}
            </button>
            <button
              type="button"
              aria-label={fr ? "Pivoter de 90°" : "Rotate 90°"}
              onClick={() => setRotation((r) => (r + 90) % 360)}
              className="rounded-lg border border-white/10 bg-slate-950/70 p-1.5 text-slate-200 hover:border-cyan-400/50 hover:bg-cyan-500/10"
              title={fr ? "Pivoter de 90°" : "Rotate 90°"}
            >
              <RotateCw className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              aria-label={fullscreen ? (fr ? "Quitter plein écran" : "Exit fullscreen") : (fr ? "Plein écran" : "Fullscreen")}
              onClick={() => void toggleFullscreen()}
              className="rounded-lg border border-white/10 bg-slate-950/70 p-1.5 text-slate-200 hover:border-cyan-400/50 hover:bg-cyan-500/10"
              title={fr ? "Plein écran" : "Fullscreen"}
            >
              {fullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {(type === "pdf" || type === "text") && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void runSearch();
                }}
                className="flex items-center gap-1 rounded-lg border border-white/10 bg-slate-950/80 px-2 py-1"
              >
                <Search className="h-3.5 w-3.5 text-slate-400" />
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={fr ? "Rechercher..." : "Search..."}
                  aria-label={fr ? "Rechercher dans le document" : "Search in document"}
                  className="w-28 bg-transparent text-[11px] text-white placeholder:text-slate-500 focus:outline-none sm:w-36"
                />
                {type === "pdf" && searchMatches.length > 0 && (
                  <span className="font-mono text-[10px] text-cyan-300">
                    {searchMatches.length} {fr ? "p." : "p."}
                  </span>
                )}
                {type === "text" && searchQuery.trim() && (
                  <span className="font-mono text-[10px] text-cyan-300">{textHitCount}</span>
                )}
                {searching && <span className="text-[10px] text-slate-400">…</span>}
              </form>
            )}
            {original?.type === "pdf" && original.url && (
              <a
                href={original.url}
                target="_blank"
                rel="noopener noreferrer"
                className="rounded-lg border border-cyan-400/30 bg-cyan-500/15 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/25"
              >
                {fr ? "Ouvrir / Imprimer le PDF" : "Open / Print PDF"}
              </a>
            )}
          </div>
        </div>
      )}

      {!compact && type === "office" && !rasterPreview && (
        <p className="text-xs text-slate-400">
          {fr
            ? "Aperçu adapté du fichier original : la pagination, les polices, les objets et les formats de cellules peuvent différer. Les formules ne sont pas exécutées. Le téléchargement conserve le fichier intact."
            : "Adapted preview of the original file: pagination, fonts, objects and cell formats may differ. Formulas are not executed. Download preserves the unchanged file."}
        </p>
      )}

      {unavailable ? (
        <p className="p-5 text-sm text-slate-300">
          {!type
            ? fr
              ? "Ce format nécessite son application d’origine. Téléchargez l’original pour conserver sa mise en page."
              : "This format requires its original application. Download the original to preserve its layout."
            : fr
            ? "Aperçu original indisponible. Vous pouvez réessayer en rouvrant le document."
            : "Original preview unavailable. Reopen the document to retry."}
        </p>
      ) : (
        <div
          ref={viewerBox}
          className={
            compact
              ? "pointer-events-none"
              : "flex max-h-[68vh] min-h-[420px] gap-3 overflow-auto rounded-xl bg-slate-900/90 p-4"
          }
        >
          {/* PDF multi-page navigator rail */}
          {!compact && original?.type === "pdf" && count > 1 && (
            <nav
              aria-label={fr ? "Pages du document" : "Document pages"}
              className="hidden w-16 shrink-0 flex-col gap-2 border-e border-white/10 pe-2 sm:flex"
            >
              {Array.from({ length: Math.min(count, 40) }, (_, idx) => {
                const pNum = idx + 1;
                const matched = searchMatches.includes(pNum);
                const active = pNum === page;
                return (
                  <button
                    key={pNum}
                    type="button"
                    onClick={() => setPage(pNum)}
                    className={`flex h-16 w-full flex-col items-center justify-center rounded-lg border text-[11px] font-semibold transition ${
                      active
                        ? "border-cyan-400 bg-cyan-500/20 text-cyan-100 shadow-sm shadow-cyan-500/20"
                        : matched
                        ? "border-amber-400/70 bg-amber-500/15 text-amber-100"
                        : "border-white/10 bg-slate-950/70 text-slate-400 hover:border-cyan-400/40 hover:text-white"
                    }`}
                  >
                    <span>{pNum}</span>
                  </button>
                );
              })}
            </nav>
          )}

          <div className="min-w-0 flex-1 overflow-auto">
            {(!original || (type === "pdf" && rendering)) && (
              <p role="status" className="p-3 text-sm text-cyan-100">
                {fr ? "Chargement de l’original…" : "Loading original…"}
              </p>
            )}
            {original?.type === "pdf" && (
              <canvas
                ref={canvas}
                role="img"
                aria-label={`${filename} — ${fr ? "page" : "page"} ${page}`}
                className="mx-auto block bg-white shadow-xl"
              />
            )}
            {original?.type === "image" && (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img
                src={original.url}
                alt={filename}
                onError={() => setError(true)}
                className="mx-auto block bg-white shadow-xl transition-transform"
                style={{
                  width: `${compact ? 100 : zoom}%`,
                  maxWidth: "none",
                  transform: compact || rotation === 0 ? undefined : `rotate(${rotation}deg)`,
                  transformOrigin: "center center",
                }}
              />
            )}
            {original?.type === "text" && (
              <pre
                className="whitespace-pre-wrap rounded-lg bg-white p-4 text-slate-900 shadow-xl"
                style={{
                  fontSize: `${((compact ? 9 : 13) * zoom) / 100}px`,
                  transform: compact || rotation === 0 ? undefined : `rotate(${rotation}deg)`,
                }}
              >
                {textDecoded}
              </pre>
            )}
            {original?.type === "office" && (
              <div
                style={
                  compact
                    ? { width: "240px", height: "176px", overflow: "hidden" }
                    : {
                        width: `${Math.round(officeBaseWidth * officeScale)}px`,
                        height: `${Math.round(officeBaseHeight * officeScale)}px`,
                        margin: "0 auto",
                        position: "relative",
                      }
                }
              >
                <iframe
                  title={filename}
                  sandbox=""
                  referrerPolicy="no-referrer"
                  srcDoc={textDecoded}
                  className="border-0 bg-white shadow-xl"
                  style={
                    compact
                      ? {
                          width: "960px",
                          height: "704px",
                          transform: "scale(0.25)",
                          transformOrigin: "top left",
                        }
                      : {
                          width: `${officeBaseWidth}px`,
                          height: `${officeBaseHeight}px`,
                          transform: `scale(${officeScale}) rotate(${rotation}deg)`,
                          transformOrigin: "top left",
                        }
                  }
                />
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
