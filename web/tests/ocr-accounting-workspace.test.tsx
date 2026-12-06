import { fireEvent, render, screen, waitFor, within, cleanup } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DocumentWorkspace } from "@/components/workspace/document-workspace";
const mocks = vi.hoisted(() => ({
  tenant: "alpha", platform: false,
  getDocument: vi.fn(), destroy: vi.fn(), render: vi.fn(),
}));
vi.mock("@/lib/i18n/locale-context", () => ({ useLocale: () => ({ locale: "fr" }) }));
vi.mock("@/lib/session-context", () => ({ useSession: () => ({ identity: { user: { id: "owner", is_platform_admin: mocks.platform }, company: { id: mocks.tenant } } }) }));
vi.mock("pdfjs-dist", () => ({ GlobalWorkerOptions: {}, getDocument: mocks.getDocument }));
const row = { id: "doc", filename: "invoice.pdf", classification: "invoice", extracted_text: "Total extrait 1379.70 CAD", analysis: { fields: { invoice_number: "INV-55", total: "1379.70" } }, created_at: null };
beforeEach(() => {
  mocks.tenant = "alpha"; mocks.platform = false;
  mocks.render.mockImplementation(() => ({ promise: Promise.resolve(), cancel: vi.fn() }));
  mocks.getDocument.mockImplementation(() => ({ destroy: mocks.destroy, promise: Promise.resolve({ numPages: 2, getPage: async () => ({ getViewport: ({ scale }: { scale: number }) => ({ width: 600 * scale, height: 800 * scale }), render: mocks.render }) }) }));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({} as CanvasRenderingContext2D);
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", { configurable: true, value: function (this: HTMLDialogElement) { this.open = true; } });
  Object.defineProperty(HTMLDialogElement.prototype, "close", { configurable: true, value: function (this: HTMLDialogElement) { this.open = false; } });
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:original"), revokeObjectURL: vi.fn() }));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); vi.clearAllMocks(); });

it("shows original PDF bytes beside readable extraction and preserves accounting review", async () => {
  const request = vi.fn(async (path: RequestInfo | URL) => String(path).endsWith("/original")
    ? new Response("%PDF-1.4 ORIGINAL LAYOUT") : Response.json(String(path).endsWith("/accounting-proposal") ? { id: "invoice" } : [row]));
  vi.stubGlobal("fetch", request);
  render(<DocumentWorkspace kind="ocr" titleFr="OCR" titleEn="OCR" />);
  fireEvent.click(await screen.findByRole("button", { name: "Préparer en comptabilité" }));
  await screen.findByRole("button", { name: /Proposition préparée.*à vérifier/ });
  expect(request.mock.calls.some(([path]) => String(path).endsWith("/accounting-proposal"))).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "invoice.pdf" }));
  const dialog = await screen.findByRole("dialog", { name: "Document original et extraction" });
  expect(dialog).toHaveTextContent("Numéro de facture");
  expect(dialog).toHaveTextContent("INV-55");
  expect(dialog).toHaveTextContent(row.extracted_text);
  const reader = within(dialog);
  await reader.findByRole("link", { name: "Ouvrir / Imprimer le PDF" });
  const parsedDocuments = mocks.getDocument.mock.calls.length;
  await waitFor(() => expect(reader.getByRole("button", { name: "Page suivante" })).toBeEnabled());
  fireEvent.click(reader.getByRole("button", { name: "Page suivante" }));
  expect(await reader.findByRole("img", { name: "invoice.pdf — page 2" })).toBeInTheDocument();
  fireEvent.click(reader.getByRole("button", { name: "Agrandir le zoom" }));
  expect(reader.getByLabelText("Zoom")).toHaveTextContent("125%");
  expect(mocks.getDocument).toHaveBeenCalledTimes(parsedDocuments);
  expect(new TextDecoder().decode(mocks.getDocument.mock.calls[0][0].data)).toBe("%PDF-1.4 ORIGINAL LAYOUT");
  fireEvent.click(reader.getByRole("button", { name: "Fermer" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(mocks.destroy).toHaveBeenCalled();
});

it("does not offer or request a nonexistent Legal original download", async () => {
  const request = vi.fn(async (path: RequestInfo | URL) => {
    void path;
    return Response.json([{ ...row, filename: "contract.docx" }]);
  });
  vi.stubGlobal("fetch", request);
  render(<DocumentWorkspace kind="legal" titleFr="Juridique" titleEn="Legal" />);
  fireEvent.click(await screen.findByRole("button", { name: "contract.docx" }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).queryByRole("button", { name: "Télécharger l’original" })).not.toBeInTheDocument();
  expect(request.mock.calls.every(([url]) => !String(url).endsWith("/original"))).toBe(true);
});

it("closes previews and clears prior tenant documents on company change", async () => {
  vi.stubGlobal("fetch", vi.fn(async (path: RequestInfo | URL) => String(path).endsWith("/original") ? new Response("%PDF-1.4") : Response.json(mocks.tenant === "alpha" ? [row] : [])));
  const view = render(<DocumentWorkspace kind="ocr" titleFr="OCR" titleEn="OCR" />);
  fireEvent.click(await screen.findByRole("button", { name: "invoice.pdf" }));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  mocks.tenant = "beta";
  view.rerender(<DocumentWorkspace kind="ocr" titleFr="OCR" titleEn="OCR" />);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryByText("invoice.pdf")).not.toBeInTheDocument();
  await screen.findByText("Aucun document traité pour le moment.");
});

it("never requests originals for platform identities", () => {
  const fetch = vi.fn(); vi.stubGlobal("fetch", fetch); mocks.platform = true;
  render(<DocumentWorkspace kind="ocr" titleFr="OCR" titleEn="OCR" />);
  expect(fetch).not.toHaveBeenCalled();
});

it("renders Office previews in a sandbox without third-party viewers", async () => {
  const request = vi.fn(async (path: RequestInfo | URL) => String(path).endsWith("/preview") ? new Response("<!doctype html><p>Original cells</p>") : Response.json([{ ...row, filename: "invoice.xlsx" }]));
  vi.stubGlobal("fetch", request);
  render(<DocumentWorkspace kind="ocr" titleFr="OCR" titleEn="OCR" />);
  fireEvent.click(await screen.findByRole("button", { name: "invoice.xlsx" }));
  const dialog = screen.getByRole("dialog");
  const frame = await within(dialog).findByTitle("invoice.xlsx");
  expect(frame).toHaveAttribute("sandbox", "");
  expect(frame).toHaveAttribute("srcdoc", "<!doctype html><p>Original cells</p>");
  expect(dialog).toHaveTextContent("Les formules ne sont pas exécutées");
  expect(request.mock.calls.every(([url]) => String(url).startsWith("/api/v1/ocr/documents"))).toBe(true);
});

it("reports an unavailable original without presenting extracted text as its preview", async () => {
  vi.stubGlobal("fetch", vi.fn(async (path: RequestInfo | URL) => String(path).endsWith("/original") ? Response.json({ detail: "missing" }, { status: 404 }) : Response.json([row])));
  render(<DocumentWorkspace kind="ocr" titleFr="OCR" titleEn="OCR" />);
  fireEvent.click(await screen.findByRole("button", { name: "invoice.pdf" }));
  const dialog = screen.getByRole("dialog");
  await within(dialog).findByText(/Aperçu original indisponible/);
  expect(within(dialog).queryByRole("img")).not.toBeInTheDocument();
  expect(dialog).toHaveTextContent(row.extracted_text);
});
