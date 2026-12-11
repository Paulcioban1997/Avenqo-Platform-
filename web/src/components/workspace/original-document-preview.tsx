"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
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
  if (["docx", "xlsx", "xlsm", "xls"].includes(ext || "")) return "office";
  return null;
}

export function OriginalDocumentPreview({ endpoint, filename, fr, compact = false, suspended = false }: {
  endpoint: string; filename: string; fr: boolean; compact?: boolean; suspended?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const pdfOwner = useRef(Symbol("pdf-preview"));
  const canvas = useRef<HTMLCanvasElement>(null);
  const [visible, setVisible] = useState(!compact);
  const [original, setOriginal] = useState<Original | null>(null);
  const [error, setError] = useState(false);
  const [page, setPage] = useState(1);
  const [count, setCount] = useState(0);
  const [pdf, setPdf] = useState<import("pdfjs-dist").PDFDocumentProxy | null>(null);
  const [zoom, setZoom] = useState(100);
  const [rendering, setRendering] = useState(true);
  const type = originalType(filename);

  useLayoutEffect(() => {
    if (compact || suspended) return;
    return listenForPdf(endpoint);
  }, [compact, suspended, endpoint]);

  useEffect(() => {
    if (!compact || !host.current || typeof IntersectionObserver === "undefined") { setVisible(true); return; }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) { setVisible(true); observer.disconnect(); }
    }, { rootMargin: "150px" });
    observer.observe(host.current);
    return () => observer.disconnect();
  }, [compact]);

  useEffect(() => {
    if (!visible || !type) return;
    const controller = new AbortController();
    let url: string | undefined;
    queueMicrotask(() => {
      if (controller.signal.aborted) return;
      setOriginal(null); setError(false); setPage(1); setCount(0);
    });
    void (async () => {
      try {
        const response = await apiFetch(type === "office" ? endpoint.replace(/\/original$/, "/preview") : endpoint, { signal: controller.signal });
        const bytes = await response.arrayBuffer();
        if (controller.signal.aborted) return;
        if (type === "image" || type === "pdf") {
          const mime = type === "pdf" ? "application/pdf" : filename.toLowerCase().endsWith(".png") ? "image/png" : "image/jpeg";
          url = URL.createObjectURL(new Blob([bytes], { type: mime }));
        }
        setOriginal({ bytes, type, url });
      } catch { if (!controller.signal.aborted) setError(true); }
    })();
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [endpoint, filename, type, visible]);

  useEffect(() => {
    if (suspended || !original || original.type !== "pdf") return;
    let cancelled = false;
    const key = pdfCacheKey(endpoint, original.bytes);
    const entry = sharePdf(key, endpoint, original.bytes, pdfOwner.current);
    queueMicrotask(() => { if (!cancelled) setPdf(null); });
    void (async () => {
      try {
        const loaded = await entry.ready;
        if (cancelled || !loaded) return;
        setCount(loaded.numPages);
        setPdf(loaded);
      } catch { if (!cancelled) { setError(true); setRendering(false); } }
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
    queueMicrotask(() => { if (!cancelled) setRendering(true); });
    void (async () => {
      try {
        const documentPage = await pdf.getPage(Math.min(page, pdf.numPages));
        if (cancelled || !canvas.current) return;
        const natural = documentPage.getViewport({ scale: 1 });
        const width = compact ? 240 : Math.max(280, (host.current?.clientWidth || 800) - 32);
        const cssScale = width / natural.width * (zoom / 100);
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        const viewport = documentPage.getViewport({ scale: cssScale * ratio });
        const context = canvas.current.getContext("2d");
        if (!context) throw new Error("canvas unavailable");
        canvas.current.width = Math.floor(viewport.width);
        canvas.current.height = Math.floor(viewport.height);
        canvas.current.style.width = `${viewport.width / ratio}px`;
        canvas.current.style.height = `${viewport.height / ratio}px`;
        render = documentPage.render({ canvasContext: context, viewport });
        await render.promise;
        if (!cancelled) setRendering(false);
      } catch { if (!cancelled) { setError(true); setRendering(false); } }
    })();
    return () => { cancelled = true; render?.cancel(); };
  }, [pdf, page, zoom, compact]);

  const unavailable = !type || error;
  return <div ref={host} className={compact ? "h-44 overflow-hidden rounded-xl bg-slate-100 dark:bg-slate-800" : "min-w-0 space-y-3"}>
    {!compact && !unavailable && <div className="flex flex-wrap items-center gap-3 text-sm">
      {type === "pdf" && <>
        <button type="button" aria-label={fr ? "Page précédente" : "Previous page"} disabled={page <= 1} onClick={() => setPage(p => p - 1)}>←</button>
        <span>{fr ? "Page" : "Page"} {page} / {count || "…"}</span>
        <button type="button" aria-label={fr ? "Page suivante" : "Next page"} disabled={page >= count} onClick={() => setPage(p => p + 1)}>→</button>
      </>}
      <button type="button" aria-label={fr ? "Réduire le zoom" : "Zoom out"} disabled={zoom <= 50} onClick={() => setZoom(z => z - 25)}>−</button>
      <output aria-label="Zoom">{zoom}%</output>
      <button type="button" aria-label={fr ? "Agrandir le zoom" : "Zoom in"} disabled={zoom >= 250} onClick={() => setZoom(z => z + 25)}>+</button>
      <button type="button" onClick={() => setZoom(100)}>{fr ? "Ajuster" : "Fit"}</button>
      {original?.type === "pdf" && original.url && <a href={original.url} target="_blank" rel="noopener noreferrer">{fr ? "Ouvrir / Imprimer le PDF" : "Open / Print PDF"}</a>}
    </div>}
    {!compact && type === "office" && <p className="text-xs text-slate-500 dark:text-slate-400">{fr ? "Aperçu adapté du fichier original : la pagination, les polices, les objets et les formats de cellules peuvent différer. Les formules ne sont pas exécutées. Le téléchargement conserve le fichier intact." : "Adapted preview of the original file: pagination, fonts, objects and cell formats may differ. Formulas are not executed. Download preserves the unchanged file."}</p>}
    {unavailable ? <p className="p-5 text-sm text-slate-600 dark:text-slate-300">{!type
      ? (fr ? "Ce format nécessite son application d’origine. Téléchargez l’original pour conserver sa mise en page." : "This format requires its original application. Download the original to preserve its layout.")
      : (fr ? "Aperçu original indisponible. Vous pouvez réessayer en rouvrant le document." : "Original preview unavailable. Reopen the document to retry.")}</p>
      : <div className={compact ? "pointer-events-none" : "max-h-[70vh] overflow-auto rounded-xl bg-slate-200 p-4 dark:bg-slate-800"}>
        {(!original || (type === "pdf" && rendering)) && <p role="status" className="p-3 text-sm">{fr ? "Chargement de l’original…" : "Loading original…"}</p>}
        {original?.type === "pdf" && <canvas ref={canvas} role="img" aria-label={`${filename} — ${fr ? "page" : "page"} ${page}`} className="mx-auto block bg-white shadow" />}
        {original?.type === "image" && /* eslint-disable-next-line @next/next/no-img-element */
          <img src={original.url} alt={filename} onError={() => setError(true)} className="mx-auto block" style={{ width: `${compact ? 100 : zoom}%`, maxWidth: "none" }} />}
        {original?.type === "text" && <pre className="whitespace-pre bg-white p-4 text-slate-900" style={{ fontSize: `${(compact ? 9 : 13) * zoom / 100}px` }}>{new TextDecoder().decode(original.bytes)}</pre>}
        {original?.type === "office" && <iframe title={filename} sandbox="" referrerPolicy="no-referrer" srcDoc={new TextDecoder().decode(original.bytes)}
          className="border-0 bg-white" style={{ width: compact ? "960px" : `${10000 / zoom}%`, height: compact ? "704px" : "65vh", transform: `scale(${compact ? 0.25 : zoom / 100})`, transformOrigin: "top left" }} />}
      </div>}
  </div>;
}
