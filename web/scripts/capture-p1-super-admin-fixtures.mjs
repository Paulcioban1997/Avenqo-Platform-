/**
 * Local fixture screenshots for P1 Super Admin stats + sidebar.
 * Uses synthetic HTML, not Sandbox tenant data.
 */
import { chromium, devices } from "playwright";
import { mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createServer } from "node:http";

const outDir = process.argv[2]
  || "/cursor/stores/bc-ef3fe936-b0bf-4faa-a8eb-90779b6037a4/media/p1/super-admin";
mkdirSync(outDir, { recursive: true });

const html = `<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>AVENQO Super Admin — fixture locale</title>
<style>
  :root { color-scheme: light; --bg:#f4f7fb; --panel:#fff; --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --blue:#2563eb; --cyan:#0891b2; }
  * { box-sizing: border-box; }
  body { margin:0; font: 14px/1.45 "Segoe UI", system-ui, sans-serif; background:var(--bg); color:var(--ink); }
  .shell { display:flex; min-height:100vh; }
  aside { width:272px; border-right:1px solid var(--line); background:#091525; color:#e2e8f0; padding:20px 12px; }
  aside.collapsed { width:84px; }
  aside .brand { display:flex; gap:12px; align-items:center; padding:0 8px 16px; }
  aside .mark { width:44px; height:44px; border-radius:16px; background:linear-gradient(135deg,#22d3ee,#2563eb); }
  aside nav button { width:100%; display:flex; gap:12px; align-items:center; min-height:44px; border:0; border-radius:12px; background:transparent; color:#cbd5e1; padding:10px 12px; text-align:left; margin-bottom:4px; }
  aside nav button[aria-current="page"] { background:rgba(34,211,238,.12); color:#a5f3fc; }
  aside.collapsed .label, aside.collapsed .group { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
  .group { font-size:11px; letter-spacing:.16em; text-transform:uppercase; color:#94a3b8; padding:12px 12px 4px; }
  main { flex:1; padding:20px; }
  .top { display:flex; justify-content:space-between; gap:12px; align-items:center; margin-bottom:16px; }
  .badge { border:1px solid #86efac; background:#ecfdf5; color:#166534; border-radius:999px; padding:6px 10px; font-size:12px; font-weight:700; }
  .hero { background:radial-gradient(ellipse at top right,#1e3a8a,#0b1c34); color:#fff; border-radius:24px; padding:28px; margin-bottom:16px; }
  .filters { display:flex; flex-wrap:wrap; gap:8px; background:var(--panel); border:1px solid var(--line); border-radius:16px; padding:12px; margin-bottom:16px; }
  .filters button { min-height:44px; border-radius:12px; border:1px solid var(--line); background:#fff; padding:0 12px; font-weight:600; font-size:12px; }
  .filters button[aria-pressed="true"] { background:var(--blue); color:#fff; border-color:var(--blue); }
  .metrics { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; margin-bottom:16px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:16px; padding:16px; }
  .card h3 { margin:0; font-size:12px; color:var(--muted); font-weight:600; }
  .card p { margin:10px 0 0; font-size:24px; font-weight:800; }
  .card small { color:var(--muted); }
  .grid { display:grid; grid-template-columns:1.7fr .8fr; gap:12px; }
  .empty { border:1px dashed var(--line); border-radius:16px; padding:28px; text-align:center; color:var(--muted); }
  .note { font-size:11px; color:var(--muted); margin-top:8px; }
  .mobile-only { display:none; }
  .drawer { display:none; }
  @media (max-width: 900px) {
    .metrics { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .grid { grid-template-columns:1fr; }
    aside { width:84px; }
    aside .label, aside .group { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
  }
  @media (max-width: 520px) {
    aside { display:none; }
    .mobile-only { display:inline-flex; min-height:44px; border-radius:12px; border:1px solid var(--line); background:#fff; padding:0 12px; align-items:center; font-weight:700; }
    .drawer.open { display:block; position:fixed; inset:0; z-index:20; background:rgba(15,23,42,.55); }
    .drawer-panel { width:min(20rem,88vw); height:100%; background:#091525; color:#fff; padding:20px 12px; }
    .drawer-panel button { width:100%; min-height:44px; border:0; border-radius:12px; background:transparent; color:#e2e8f0; text-align:left; padding:10px 12px; }
  }
</style>
</head>
<body>
<div class="shell">
  <aside id="sidebar" aria-label="Barre latérale Super Admin" data-collapsed="false">
    <div class="brand"><div class="mark" aria-hidden="true"></div><div class="label"><strong>AVENQO</strong><div>Super Admin</div></div></div>
    <nav aria-label="Navigation plateforme">
      <div class="group">Owner Console</div>
      <button type="button" aria-label="Global Mission Control" aria-current="page"><span aria-hidden="true">◎</span><span class="label">Global Mission Control</span></button>
      <button type="button" aria-label="PMC Command"><span aria-hidden="true">$</span><span class="label">PMC Command</span></button>
      <div class="group">Platform Admin</div>
      <button type="button" aria-label="Platform Management"><span aria-hidden="true">▣</span><span class="label">Platform Management</span></button>
      <button type="button" aria-label="Abonnements"><span aria-hidden="true">▭</span><span class="label">Abonnements</span></button>
      <button type="button" aria-label="Crédits IA"><span aria-hidden="true">✦</span><span class="label">Crédits IA</span></button>
      <button type="button" aria-label="Facturation et paiements"><span aria-hidden="true">☰</span><span class="label">Facturation et paiements</span></button>
    </nav>
    <button id="toggle" type="button" aria-expanded="true" aria-label="Replier la navigation" style="margin-top:24px;width:100%;min-height:44px;border-radius:12px;border:1px solid #334155;background:transparent;color:#cbd5e1;">Replier</button>
  </aside>
  <main>
    <div class="top">
      <button class="mobile-only" id="openMenu" type="button" aria-label="Ouvrir le menu">Menu</button>
      <div><strong>AVENQO · Super Admin</strong><div class="note">Fixture locale — pas de données Sandbox</div></div>
      <div class="badge" data-testid="platform-sync-state" data-sync-state="synced">Synchronisé</div>
    </div>
    <section class="hero">
      <div class="note" style="color:#a5f3fc;">Centre de commandement</div>
      <h1 style="margin:8px 0 0;font-size:28px;">Global Mission Control</h1>
      <p style="color:#bfdbfe;max-width:42rem;">Performance SaaS. Les encaissements commerciaux Live restent séparés des paiements test/démo.</p>
    </section>
    <section class="filters" aria-label="Filtre de cohorte">
      <button type="button" aria-pressed="true">Toutes les entreprises</button>
      <button type="button" aria-pressed="false">Clients commerciaux</button>
      <button type="button" aria-pressed="false">Entreprises de test</button>
      <button type="button" aria-pressed="false">Comptes démo</button>
      <p class="note" style="width:100%;">Les encaissements commerciaux Live restent séparés des paiements test/démo. Aucune transaction fictive n’est créée.</p>
    </section>
    <section class="metrics">
      <article class="card"><h3>Entreprises enregistrées</h3><p>2</p><small>2 dans le filtre</small></article>
      <article class="card"><h3>Entreprises commerciales</h3><p>1</p><small>1 à vérifier</small></article>
      <article class="card"><h3>Abonnements payants actifs</h3><p>1</p><small>0 essais actifs séparés</small></article>
      <article class="card"><h3>Encaissements commerciaux</h3><p>Zéro vérifié</p><small>Ce mois</small></article>
      <article class="card"><h3>Allocation IA incluse utilisée</h3><p>Indisponible</p><small>Période 2026-12</small></article>
    </section>
    <section class="grid">
      <article class="card">
        <h2 style="margin:0 0 8px;font-size:16px;">Encaissements vérifiés par période</h2>
        <div class="empty"><strong>Zéro vérifié pour cette période</strong><div class="note">Cohorte commerciale connectée. Paiements test exclus du revenu.</div></div>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:12px;">
          <div class="card"><h3>MRR</h3><p style="font-size:14px;">Indisponible</p></div>
          <div class="card"><h3>ARR</h3><p style="font-size:14px;">Indisponible</p></div>
          <div class="card"><h3>Coûts d’infrastructure</h3><p style="font-size:14px;">Indisponible</p></div>
        </div>
      </article>
      <article class="card">
        <h2 style="margin:0 0 8px;font-size:16px;">Répartition des plans</h2>
        <p>professional · 1</p>
        <p class="note">Plan facturation prioritaire, sinon forfait entreprise</p>
      </article>
    </section>
  </main>
</div>
<div class="drawer" id="drawer" role="dialog" aria-modal="true" aria-label="Menu Super Admin">
  <div class="drawer-panel">
    <strong>AVENQO</strong>
    <p class="note" style="color:#94a3b8;">Toutes les sections admin, libellés complets</p>
    <button type="button">Global Mission Control</button>
    <button type="button">PMC Command</button>
    <button type="button">Platform Management</button>
    <button type="button">Abonnements</button>
    <button type="button">Crédits IA</button>
    <button type="button">Facturation et paiements</button>
    <button type="button">Support</button>
    <button type="button">Incidents</button>
    <button type="button">Infrastructure</button>
    <button type="button">Sécurité</button>
    <button type="button">Rapports</button>
    <button type="button">Paramètres admin</button>
  </div>
</div>
<script>
  const sidebar = document.getElementById('sidebar');
  const toggle = document.getElementById('toggle');
  toggle.addEventListener('click', () => {
    const collapsed = sidebar.dataset.collapsed !== 'true';
    sidebar.dataset.collapsed = collapsed ? 'true' : 'false';
    sidebar.classList.toggle('collapsed', collapsed);
    toggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
    toggle.setAttribute('aria-label', collapsed ? 'Déplier la navigation' : 'Replier la navigation');
  });
  const drawer = document.getElementById('drawer');
  document.getElementById('openMenu').addEventListener('click', () => drawer.classList.add('open'));
</script>
</body>
</html>`;

const server = createServer((req, res) => {
  res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
  res.end(html);
});

await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const { port } = server.address();
const url = `http://127.0.0.1:${port}/`;
const browser = await chromium.launch();

async function shot(name, options) {
  const context = await browser.newContext(options);
  const page = await context.newPage();
  await page.goto(url, { waitUntil: "networkidle" });
  await page.screenshot({ path: join(outDir, `${name}.png`), fullPage: true });
  await context.close();
}

await shot("desktop-mission-filters-local-fixture", { viewport: { width: 1440, height: 960 } });

{
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  const page = await context.newPage();
  await page.goto(url, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Replier la navigation" }).click();
  await page.screenshot({ path: join(outDir, "desktop-sidebar-collapsed-local-fixture.png"), fullPage: true });
  await context.close();
}

await shot("tablet-mission-local-fixture", { viewport: { width: 768, height: 1024 } });

{
  const context = await browser.newContext({ ...devices["iPhone 13"] });
  const page = await context.newPage();
  await page.goto(url, { waitUntil: "networkidle" });
  await page.screenshot({ path: join(outDir, "mobile-mission-local-fixture.png"), fullPage: true });
  await page.getByRole("button", { name: "Ouvrir le menu" }).click();
  await page.screenshot({ path: join(outDir, "mobile-menu-open-local-fixture.png"), fullPage: true });
  await context.close();
}

await browser.close();
server.close();
console.log(`Wrote fixtures to ${outDir}`);
console.log(fileURLToPath(import.meta.url));
