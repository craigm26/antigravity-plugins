import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
  type McpUiHostCapabilities,
  type McpUiHostContext,
} from "@modelcontextprotocol/ext-apps";

// ---------------------------------------------------------------------------
// Types & State
// ---------------------------------------------------------------------------

type TabId = "solver" | "atlas" | "runs" | "gates";

interface PresetDef {
  id: string;
  label: string;
  synthetic?: boolean;
  modes?: { wh: number; lh: number; wf: number; lf: number; mu: number };
}

const SOLVER_PRESETS: PresetDef[] = [
  { id: "mgb2", label: "MgB₂" },
  { id: "mg2irh6", label: "Mg₂IrH₆" },
  { id: "li2auh6", label: "Li₂AuH₆" },
  { id: "limgauh6", label: "LiMgAuH₆" },
  { id: "mg2rhh6", label: "Mg₂RhH₆" },
  { id: "ca2irh6", label: "Ca₂IrH₆" },
  { id: "al", label: "Al" },
  {
    id: "demand_293k",
    label: "293 K Demand",
    synthetic: true,
    modes: { wh: 163, lh: 2.0, wf: 40, lf: 0.5, mu: 0.1 },
  },
  {
    id: "two_mode",
    label: "Custom 2-Mode",
    synthetic: true,
    modes: { wh: 140, lh: 1.6, wf: 40, lf: 0.7, mu: 0.1 },
  },
];

const GATE_PRESETS: Record<string, Record<string, number | "">> = {
  h3s: {
    dos: 0.42,
    stress: 2.1,
    phonon: 1.8,
    gap: 0.04,
    hpart: 0.78,
    lam: 2.15,
    wlog: 112,
  },
  srnh: {
    dos: 0.28,
    stress: 41.0,
    phonon: -14.6,
    gap: 0.12,
    hpart: 0.05,
    lam: 0.45,
    wlog: 42,
  },
  mgb2: {
    dos: 0.35,
    stress: 0.4,
    phonon: 0.0,
    gap: 0.03,
    hpart: 0.0,
    lam: 0.78,
    wlog: 58,
  },
  clear: {
    dos: "",
    stress: "",
    phonon: "",
    gap: "",
    hpart: "",
    lam: "",
    wlog: "",
  },
};

const AUTO_DONOR_COLAB_URL =
  "https://colab.research.google.com/github/craigm26/rtlab-runs/blob/main/notebooks/auto-donor.ipynb";
const PORTAL_URL = "https://matterforhumanity.org";
const DROPBOX_URL = "https://submit.craigmerry.com";

const DEFAULT_MISSION =
  "Any discovery from this project will go toward development and licensing dedicated to benefiting humanity through humanitarian and physical-world (environmental) funds. Donors are not paid and the lab takes no payments.";

interface AppState {
  connected: boolean;
  caps: McpUiHostCapabilities;
  activeTab: TabId;
  loadedTabs: Record<TabId, boolean>;
  // Solver state
  solverPreset: string;
  muStar: number;
  wh: number;
  lh: number;
  wf: number;
  lf: number;
  lastSolve: any | null;
  // Atlas state
  atlasQuery: string;
  atlasHasH: boolean;
  atlasInBar: boolean;
  atlasMinLam: number;
  atlasMaxHull: string;
  atlasData: any | null;
  selectedAtlasRow: any | null;
  pbeHullResult: any | null;
  pbeHullLoading: boolean;
  // Runs state
  runsData: any | null;
  selectedTrack: string;
  calcUnits: number;
  calcFloor: number;
  calcMachine: "cpu-highmem" | "cpu";
  // Gates & Ledger state
  gatesResult: any | null;
  ledgerQuery: string;
  ledgerEvidence: string;
  ledgerView: "all" | "active" | "history" | "corrections";
  ledgerData: any | null;
}

const state: AppState = {
  connected: false,
  caps: {},
  activeTab: "solver",
  loadedTabs: { solver: false, atlas: false, runs: false, gates: false },
  solverPreset: "mgb2",
  muStar: 0.1,
  wh: 140,
  lh: 1.6,
  wf: 40,
  lf: 0.7,
  lastSolve: null,
  atlasQuery: "",
  atlasHasH: false,
  atlasInBar: false,
  atlasMinLam: 0,
  atlasMaxHull: "",
  atlasData: null,
  selectedAtlasRow: null,
  pbeHullResult: null,
  pbeHullLoading: false,
  runsData: null,
  selectedTrack: "all",
  calcUnits: 20,
  calcFloor: 10,
  calcMachine: "cpu-highmem",
  gatesResult: null,
  ledgerQuery: "",
  ledgerEvidence: "",
  ledgerView: "all",
  ledgerData: null,
};

// ---------------------------------------------------------------------------
// DOM & Formatting Utilities
// ---------------------------------------------------------------------------

const $ = <T extends HTMLElement = HTMLElement>(id: string): T =>
  document.getElementById(id) as T;

function formatMissionHtml(missionText: string): string {
  return esc(missionText)
    .replace(/humanitarian/gi, (m) => `<strong>${m}</strong>`)
    .replace(/physical-world \(environmental\)/gi, (m) => `<strong>${m}</strong>`);
}

function updateMissionBanners(disclaimer?: unknown, mission?: unknown): void {
  const missionStr =
    typeof mission === "string" && mission.trim() ? mission.trim() : "";
  if (missionStr) {
    const html = formatMissionHtml(missionStr);
    const bannerEl = $("mission-banner-text");
    if (bannerEl) bannerEl.innerHTML = `Public-benefit mission: ${html}`;
    const runsEl = $("runs-mission-text");
    if (runsEl) runsEl.innerHTML = html;
  }
  if (typeof disclaimer === "string" && disclaimer.trim()) {
    let disc = disclaimer.trim();
    for (const m of [missionStr, DEFAULT_MISSION]) {
      if (m && disc.includes(m)) {
        disc = disc.replace(m, "").trim();
      }
    }
    if (disc) {
      $("disclaimer-text").textContent = disc;
    }
  }
}

function esc(v: unknown): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function num(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v);
    if (Number.isFinite(n)) return n;
  }
  return null;
}

function fmt(v: unknown, digits = 2, suffix = ""): string {
  const n = num(v);
  if (n === null) return "—";
  return `${n.toFixed(digits)}${suffix}`;
}

function fmtPct(v: unknown): string {
  const n = num(v);
  if (n === null) return "—";
  const pct = n <= 1.001 ? n * 100 : n;
  return `${pct.toFixed(1)}%`;
}

let toastTimer: ReturnType<typeof setTimeout> | null = null;
function showToast(msg: string): void {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

async function copyText(text: string): Promise<void> {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      showToast("Copied command to clipboard.");
      return;
    }
  } catch {
    // Fallback below
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand("copy");
    showToast("Copied command to clipboard.");
  } catch {
    showToast("Select and copy the command manually.");
  }
  ta.remove();
}

function debounce<T extends (...args: any[]) => void>(fn: T, ms: number): T {
  let t: ReturnType<typeof setTimeout> | null = null;
  return ((...args: any[]) => {
    if (t) clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  }) as T;
}

function extractStructured(result: any): any {
  if (!result) return null;
  if (result.structuredContent && typeof result.structuredContent === "object") {
    return result.structuredContent;
  }
  if (Array.isArray(result.content)) {
    for (const block of result.content) {
      if (block?.type === "text" && typeof block.text === "string") {
        const trimmed = block.text.trim();
        if (trimmed.startsWith("{") || trimmed.startsWith("[")) {
          try {
            return JSON.parse(trimmed);
          } catch {
            // Plain text summary, not JSON
          }
        }
      }
    }
  }
  return result;
}

// ---------------------------------------------------------------------------
// MCP App SDK Setup (Handlers registered BEFORE connect!)
// ---------------------------------------------------------------------------

const app = new App({ name: "RT Lab Workbench", version: "0.1.0" }, {});

function applyContext(ctx?: McpUiHostContext): void {
  if (!ctx) return;
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
}

function syncCapabilities(): void {
  const caps = app.getHostCapabilities() ?? {};
  state.caps = caps;

  const canMessage = Boolean(caps.message);
  const canContext = Boolean(caps.updateModelContext);
  const canOpenLink = Boolean(caps.openLinks);

  document.querySelectorAll<HTMLElement>(".cap-message").forEach((el) => {
    el.classList.toggle("hidden", !canMessage);
  });
  document.querySelectorAll<HTMLElement>(".cap-context").forEach((el) => {
    el.classList.toggle("hidden", !canContext);
  });
  document.querySelectorAll<HTMLElement>(".cap-openlink").forEach((el) => {
    el.classList.toggle("hidden", !canOpenLink);
  });
  const colabBtn = $("btn-open-colab");
  if (colabBtn) {
    colabBtn.classList.toggle("hidden", !canOpenLink);
  }
}

async function safeCallTool(name: string, args: Record<string, unknown> = {}): Promise<any> {
  if (!state.connected) return null;
  const res = await app.callServerTool({ name, arguments: args });
  return extractStructured(res);
}

async function openExternal(url: string): Promise<void> {
  if (!state.caps.openLinks) {
    await copyText(url);
    return;
  }
  try {
    const res = await app.openLink({ url });
    if (res?.isError) {
      showToast("Host declined opening external link.");
    }
  } catch {
    showToast("Could not open external link.");
  }
}

async function attachContext(label: string, text: string): Promise<void> {
  if (!state.caps.updateModelContext) return;
  try {
    await app.updateModelContext({
      content: [
        {
          type: "text",
          text,
          _meta: {
            "com.google.antigravity/ui": { label },
          },
        } as any,
      ],
    });
    showToast(`Attached "${label}" to your next chat message.`);
  } catch (err) {
    showToast(`Failed to attach context: ${err instanceof Error ? err.message : String(err)}`);
  }
}

async function sendPromptToChat(text: string): Promise<void> {
  if (!state.caps.message) return;
  try {
    const res = await app.sendMessage({
      role: "user",
      content: [{ type: "text", text }],
    });
    if (res?.isError) {
      showToast("Host declined sending message to conversation.");
    } else {
      showToast("Sent prompt to Antigravity conversation.");
    }
  } catch (err) {
    showToast(`Could not send message: ${err instanceof Error ? err.message : String(err)}`);
  }
}

// ---------------------------------------------------------------------------
// Tab Navigation
// ---------------------------------------------------------------------------

function switchTab(tab: TabId, triggerLoad = true): void {
  const valid: TabId = (["solver", "atlas", "runs", "gates"] as TabId[]).includes(tab)
    ? tab
    : "solver";
  state.activeTab = valid;

  document.querySelectorAll<HTMLButtonElement>(".tab").forEach((btn) => {
    const on = btn.dataset.tab === valid;
    btn.classList.toggle("active", on);
    btn.setAttribute("aria-selected", String(on));
  });
  document.querySelectorAll<HTMLElement>(".panel").forEach((p) => {
    p.classList.toggle("active", p.id === `panel-${valid}`);
  });

  if (triggerLoad && state.connected && !state.loadedTabs[valid]) {
    void loadTab(valid);
  }
}

async function loadTab(tab: TabId): Promise<void> {
  state.loadedTabs[tab] = true;
  if (tab === "solver") {
    await runSolver();
  } else if (tab === "atlas") {
    await runAtlasQuery();
  } else if (tab === "runs") {
    await loadRunsBoard(true);
  } else if (tab === "gates") {
    await Promise.all([evaluateGatesPreset("h3s"), runLedgerQuery()]);
  }
}

// ---------------------------------------------------------------------------
// TAB 1: ELIASHBERG SOLVER LAB
// ---------------------------------------------------------------------------

function renderPresetChips(): void {
  const wrap = $("solver-presets");
  wrap.innerHTML = SOLVER_PRESETS.map((p) => {
    const active = state.solverPreset === p.id ? " active" : "";
    const synth = p.synthetic ? " chip-synthetic" : "";
    return `<button class="chip${active}${synth}" type="button" data-preset="${esc(p.id)}">${esc(p.label)}</button>`;
  }).join("");
}

function syncSolverSlidersUI(): void {
  ($("sl-mu") as HTMLInputElement).value = state.muStar.toFixed(2);
  $("out-mu").textContent = state.muStar.toFixed(2);
  ($("sl-wh") as HTMLInputElement).value = String(state.wh);
  $("out-wh").textContent = `${state.wh} meV`;
  ($("sl-lh") as HTMLInputElement).value = state.lh.toFixed(2);
  $("out-lh").textContent = state.lh.toFixed(2);
  ($("sl-wf") as HTMLInputElement).value = String(state.wf);
  $("out-wf").textContent = `${state.wf} meV`;
  ($("sl-lf") as HTMLInputElement).value = state.lf.toFixed(2);
  $("out-lf").textContent = state.lf.toFixed(2);

  const isSynth = state.solverPreset === "demand_293k" || state.solverPreset === "two_mode";
  $("two-mode-sliders").classList.toggle("dimmed", !isSynth);
  $("solver-mode-hint").textContent = isSynth
    ? "Synthetic 2-mode Einstein model"
    : "Drag mode sliders to switch to Custom 2-Mode";
}

function updateMeissnerBadge(tcK: number | null, withdrawn: boolean, synthetic: boolean): void {
  const badge = $("meissner-badge");
  const label = $("meissner-label");
  badge.className = "badge";
  if (withdrawn) {
    badge.classList.add("badge-danger");
    label.textContent = "Withdrawn · No Verdict";
    return;
  }
  if (tcK === null) {
    badge.classList.add("badge-neutral");
    label.textContent = "Normal @ 293 K";
    return;
  }
  if (tcK >= 293) {
    badge.classList.add("badge-cobalt");
    label.textContent = synthetic
      ? `${tcK.toFixed(0)} K · Synthetic Target`
      : `${tcK.toFixed(0)} K · Model ≥ 293 K`;
  } else {
    badge.classList.add("badge-amber");
    label.textContent = `${tcK.toFixed(0)} K · Normal @ 293 K`;
  }
}

let solverSeq = 0;
async function runSolver(): Promise<void> {
  const seq = ++solverSeq;
  const isSynth = state.solverPreset === "demand_293k" || state.solverPreset === "two_mode";
  const args: Record<string, unknown> = { mu_star: state.muStar };
  if (isSynth) {
    args.modes = [
      { omega_mev: state.wf, coupling: state.lf },
      { omega_mev: state.wh, coupling: state.lh },
    ];
  } else {
    args.spectrum_id = state.solverPreset;
  }
  try {
    const data = await safeCallTool("rtlab_solve_eliashberg", args);
    if (seq !== solverSeq || !data) return;
    renderSolverResult(data);
  } catch (err) {
    if (seq !== solverSeq) return;
    showToast(`Solver error: ${err instanceof Error ? err.message : String(err)}`);
  }
}

const debouncedRunSolver = debounce(() => void runSolver(), 120);

function normalizeSolve(raw: any) {
  const withdrawn = Boolean(
    raw?.withdrawn ||
      raw?.status === "withdrawn" ||
      raw?.refused ||
      String(raw?.spectrum_id || "").toLowerCase() === "srnh4b6c6"
  );
  const eliashbergTc = num(
    raw?.eliashberg_tc_k ?? raw?.tc_eliashberg_k ?? raw?.tc_k ?? raw?.eliashberg?.tc_k
  );
  const allenDynesTc = num(
    raw?.allen_dynes_tc_k ?? raw?.tc_allen_dynes_k ?? raw?.allen_dynes?.tc_k
  );
  const lambdaVal = num(raw?.lambda ?? raw?.moments?.lambda);
  const wlog = num(raw?.omega_log_mev ?? raw?.wlog_mev ?? raw?.moments?.omega_log_mev);
  const w2 = num(raw?.omega_2_mev ?? raw?.w2_mev ?? raw?.moments?.omega_2_mev);
  const fastShare = num(
    raw?.fast_share_100mev ?? raw?.fast_share ?? raw?.moments?.fast_share_100mev
  );
  const muStar = num(raw?.mu_star) ?? state.muStar;

  // Curve points: support {omega_mev: [], a2f: []} OR {curve: [{omega_mev, a2f}]} OR {spectrum: ...}
  let curve: Array<{ w: number; y: number }> = [];
  const curveObj = raw?.curve ?? raw?.spectrum ?? raw;
  if (Array.isArray(curveObj?.omega_mev) && Array.isArray(curveObj?.a2f)) {
    const n = Math.min(curveObj.omega_mev.length, curveObj.a2f.length);
    for (let i = 0; i < n; i++) {
      const w = num(curveObj.omega_mev[i]);
      const y = num(curveObj.a2f[i]);
      if (w !== null && y !== null) curve.push({ w, y });
    }
  } else if (Array.isArray(raw?.curve_points)) {
    curve = raw.curve_points
      .map((pt: any) => ({
        w: num(pt?.omega_mev ?? pt?.w ?? pt?.[0]) ?? 0,
        y: num(pt?.a2f ?? pt?.y ?? pt?.[1]) ?? 0,
      }))
      .filter((p: any) => Number.isFinite(p.w) && Number.isFinite(p.y));
  } else if (Array.isArray(raw?.curve)) {
    curve = raw.curve
      .map((pt: any) => ({
        w: num(pt?.omega_mev ?? pt?.w ?? pt?.[0]) ?? 0,
        y: num(pt?.a2f ?? pt?.y ?? pt?.[1]) ?? 0,
      }))
      .filter((p: any) => Number.isFinite(p.w) && Number.isFinite(p.y));
  }

  // mu* sensitivity: support array or map
  let muSensitivity: Array<{ mu: number; tc: number }> = [];
  const rawSens = raw?.mu_star_sensitivity ?? raw?.mu_sensitivity ?? raw?.sensitivity;
  if (Array.isArray(rawSens)) {
    for (const item of rawSens) {
      const m = num(item?.mu_star ?? item?.mu);
      const t = num(item?.eliashberg_tc_k ?? item?.tc_k ?? item?.tc);
      if (m !== null && t !== null) muSensitivity.push({ mu: m, tc: t });
    }
  } else if (rawSens && typeof rawSens === "object") {
    for (const [k, v] of Object.entries(rawSens)) {
      const m = num(k);
      const t =
        num(v) ?? num((v as any)?.eliashberg_tc_k ?? (v as any)?.tc_k ?? (v as any)?.tc);
      if (m !== null && t !== null) muSensitivity.push({ mu: m, tc: t });
    }
  }
  muSensitivity.sort((a, b) => a.mu - b.mu);

  // Gap to 293 K
  const gap = raw?.gap_to_293k ?? raw?.gap_293k ?? null;
  const provObj = raw?.provenance && typeof raw.provenance === "object" ? raw.provenance : null;
  const sourceKind = String(provObj?.source_kind ?? raw?.source_kind ?? "");
  const synthetic = Boolean(
    raw?.synthetic ||
      sourceKind === "synthetic_modes" ||
      sourceKind === "synthetic_preset" ||
      sourceKind === "synthetic" ||
      state.solverPreset === "demand_293k" ||
      state.solverPreset === "two_mode"
  );

  const label =
    raw?.label ??
    provObj?.label ??
    raw?.material ??
    raw?.name ??
    SOLVER_PRESETS.find((p) => p.id === (raw?.spectrum_id || state.solverPreset))?.label ??
    (synthetic ? "Synthetic 2-Mode" : state.solverPreset);

  let provBadge = "COMPUTED · DFT";
  if (withdrawn || sourceKind === "withdrawn_record") provBadge = "WITHDRAWN";
  else if (synthetic) provBadge = "SYNTHETIC · 2-MODE";
  else if (typeof raw?.provenance === "string") provBadge = raw.provenance;
  else if (sourceKind === "local_file" || sourceKind === "supplied_arrays")
    provBadge = "SUPPLIED · UNVERIFIED";

  const caveatParts = [provObj?.caveats, provObj?.literature_ref, raw?.note, raw?.caveat].filter(
    (s) => typeof s === "string" && s.trim()
  );

  return {
    raw,
    withdrawn,
    withdrawalReason:
      raw?.withdrawal_reason ?? raw?.reason ?? raw?.message ?? raw?.note ?? "",
    correctionId: raw?.correction_id ?? raw?.correction ?? "",
    eliashbergTc,
    allenDynesTc,
    lambdaVal,
    wlog,
    w2,
    fastShare,
    muStar,
    curve,
    muSensitivity,
    gap,
    synthetic,
    label,
    provenance: provBadge,
    note: caveatParts.join(" · "),
  };
}

function renderSolverResult(raw: any): void {
  const d = normalizeSolve(raw);
  state.lastSolve = d;

  const pill = $("solver-source-pill");
  pill.textContent = d.provenance;
  pill.className = "chip-tag";
  if (d.withdrawn) pill.classList.add("chip-err");
  else if (d.synthetic) pill.classList.add("chip-amber");
  else pill.classList.add("chip-cobalt");

  updateMeissnerBadge(d.eliashbergTc, d.withdrawn, d.synthetic);

  const wdEl = $("solver-withdrawn");
  if (d.withdrawn) {
    wdEl.classList.remove("hidden");
    wdEl.innerHTML = `<strong>Withdrawn spectrum — no T<sub>c</sub>, λ, or H-share verdict issued</strong>${esc(
      d.withdrawalReason ||
        "This calculation failed relaxation/stability checks and was withdrawn in the RT Lab corrections ledger."
    )}${d.correctionId ? ` <span class="mono">(${esc(d.correctionId)})</span>` : ""}`;
  } else {
    wdEl.classList.add("hidden");
  }

  $("kpi-tc").textContent = d.withdrawn ? "Withdrawn" : fmt(d.eliashbergTc, 1, " K");
  const adDelta =
    !d.withdrawn && d.eliashbergTc !== null && d.allenDynesTc !== null
      ? ` (Δ ${(d.eliashbergTc - d.allenDynesTc >= 0 ? "+" : "")}${(
          d.eliashbergTc - d.allenDynesTc
        ).toFixed(1)} K)`
      : "";
  $("kpi-ad").textContent = d.withdrawn
    ? "Verdict refused"
    : `Allen–Dynes: ${fmt(d.allenDynesTc, 1, " K")}${adDelta}`;
  $("kpi-lam").textContent = d.withdrawn ? "—" : fmt(d.lambdaVal, 2);
  $("kpi-w2").textContent = d.w2 !== null ? `ω₂: ${d.w2.toFixed(1)} meV` : "spectral moment";
  $("kpi-wlog").textContent = d.withdrawn ? "—" : fmt(d.wlog, 1, " meV");
  $("kpi-mu-used").textContent = `at μ* = ${d.muStar.toFixed(2)}`;
  $("kpi-fast").textContent = d.withdrawn ? "—" : fmtPct(d.fastShare);
  $("kpi-fast-note").textContent = "of λ at ω ≥ 100 meV";

  $("spectrum-title").textContent = `${d.label} · α²F(ω) Spectrum`;
  $("spectrum-footnote").textContent =
    d.note ||
    (d.synthetic
      ? "Synthetic two-mode Einstein model — illustrates mathematical demand, not a real crystal."
      : "Isotropic linearized Eliashberg calculation on DFT α²F(ω); model output, not an experiment.");

  renderSpectrumSVG(d.curve, d.wlog, d.withdrawn);
  renderGapReadout(d);
  renderMuBar(d.muSensitivity, d.muStar, d.withdrawn);
}

function renderSpectrumSVG(
  curve: Array<{ w: number; y: number }>,
  wlog: number | null,
  withdrawn: boolean
): void {
  const wrap = $("spectrum-svg-wrap");
  if (withdrawn || !curve.length) {
    wrap.innerHTML = `<div style="padding:28px 12px;text-align:center" class="muted-xs">${
      withdrawn
        ? "Spectrum withheld from verdict per RT Lab withdrawal policy."
        : "No spectral curve data returned."
    }</div>`;
    return;
  }

  const W = 560;
  const H = 224;
  const padL = 44;
  const padR = 14;
  const padT = 18;
  const padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const maxW = Math.max(220, Math.ceil((Math.max(...curve.map((c) => c.w)) || 200) / 20) * 20);
  const maxY = Math.max(0.2, ...curve.map((c) => c.y)) * 1.12;

  const X = (w: number) => padL + (w / maxW) * plotW;
  const Y = (y: number) => padT + plotH - (y / maxY) * plotH;

  const x100 = X(Math.min(100, maxW));
  const pts = curve.map((c) => `${X(c.w).toFixed(1)},${Y(c.y).toFixed(1)}`).join(" ");
  const firstX = X(curve[0].w).toFixed(1);
  const lastX = X(curve[curve.length - 1].w).toFixed(1);
  const baseY = (padT + plotH).toFixed(1);
  const areaPts = `${firstX},${baseY} ${pts} ${lastX},${baseY}`;

  // X ticks
  const xStep = maxW <= 160 ? 25 : maxW <= 260 ? 50 : 60;
  let xTicks = "";
  for (let w = 0; w <= maxW; w += xStep) {
    const x = X(w);
    xTicks += `<line x1="${x}" y1="${padT + plotH}" x2="${x}" y2="${padT + plotH + 4}" stroke="var(--line-1)"/>`;
    xTicks += `<text x="${x}" y="${padT + plotH + 16}" text-anchor="middle" fill="var(--ink-3)" font-size="10" font-family="var(--font-mono)">${w}</text>`;
  }

  // Y gridlines
  let yGrid = "";
  for (let i = 0; i <= 3; i++) {
    const val = (maxY * i) / 3;
    const y = Y(val);
    yGrid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--line-2)" stroke-dasharray="${i === 0 ? "" : "2,3"}"/>`;
    yGrid += `<text x="${padL - 6}" y="${y + 3}" text-anchor="end" fill="var(--ink-3)" font-size="9.5" font-family="var(--font-mono)">${val.toFixed(1)}</text>`;
  }

  let wlogMarkup = "";
  if (wlog !== null && wlog >= 0 && wlog <= maxW) {
    const wx = X(wlog);
    const wlogText = `ωlog ${wlog.toFixed(1)} meV`;
    const flipLeft = wx > W - 135;
    const labelAnchor = flipLeft ? "end" : "start";
    const labelDx = flipLeft ? -6 : 6;
    const pillW = wlogText.length * 6.3 + 8;
    const pillX = flipLeft ? wx - pillW - 3 : wx + 3;
    const pillY = padT + 19;
    wlogMarkup = `
      <line x1="${wx.toFixed(1)}" y1="${padT}" x2="${wx.toFixed(1)}" y2="${padT + plotH}" stroke="var(--amber)" stroke-width="1.4" stroke-dasharray="4,3"/>
      <rect x="${pillX.toFixed(1)}" y="${pillY}" width="${pillW.toFixed(1)}" height="15" rx="3" fill="var(--bg-1)" fill-opacity="0.88" stroke="var(--amber-border)" stroke-width="0.8"/>
      <text x="${(wx + labelDx).toFixed(1)}" y="${pillY + 11}" text-anchor="${labelAnchor}" fill="var(--amber-text)" font-size="9.8" font-weight="700" font-family="var(--font-mono)">${wlogText}</text>
    `;
  }

  wrap.innerHTML = `
    <svg id="spectrum-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Eliashberg spectral function alpha squared F of omega">
      ${yGrid}
      <rect x="${x100}" y="${padT}" width="${Math.max(0, W - padR - x100)}" height="${plotH}" fill="var(--cobalt-soft)"/>
      <line x1="${x100}" y1="${padT}" x2="${x100}" y2="${padT + plotH}" stroke="var(--cobalt-border)" stroke-dasharray="3,3"/>
      <text x="${W - padR - 6}" y="${padT + 12}" text-anchor="end" fill="var(--cobalt)" font-size="9.5" font-weight="600">Fast modes ≥ 100 meV</text>
      <polygon points="${areaPts}" fill="var(--cobalt)" fill-opacity="0.18"/>
      <polyline points="${pts}" fill="none" stroke="var(--cobalt)" stroke-width="2" stroke-linejoin="round"/>
      ${wlogMarkup}
      <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="var(--line-1)"/>
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="var(--line-1)"/>
      ${xTicks}
      <text x="${padL + plotW / 2}" y="${H - 4}" text-anchor="middle" fill="var(--ink-2)" font-size="10">Phonon frequency ω (meV)</text>
      <text x="12" y="${padT + plotH / 2}" text-anchor="middle" fill="var(--ink-2)" font-size="10" transform="rotate(-90 12 ${padT + plotH / 2})">α²F(ω)</text>
      <line id="spec-cross" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="var(--ink-2)" stroke-width="1" stroke-dasharray="2,2" visibility="hidden"/>
      <circle id="spec-dot" cx="0" cy="0" r="3.8" fill="var(--cobalt)" stroke="var(--bg-1)" stroke-width="1.5" visibility="hidden"/>
      <rect id="spec-hit" x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="transparent" style="cursor:crosshair"/>
    </svg>
  `;

  const hit = $("spec-hit");
  const cross = $("spec-cross");
  const dot = $("spec-dot");
  const hoverLabel = $("spectrum-hover");
  const svg = $("spectrum-svg");

  hit.addEventListener("pointermove", (ev: PointerEvent) => {
    const rect = svg.getBoundingClientRect();
    const sx = ((ev.clientX - rect.left) / rect.width) * W;
    const wTarget = ((sx - padL) / plotW) * maxW;
    let best = curve[0];
    let bestDist = Infinity;
    for (const pt of curve) {
      const dist = Math.abs(pt.w - wTarget);
      if (dist < bestDist) {
        bestDist = dist;
        best = pt;
      }
    }
    const cx = X(best.w);
    const cy = Y(best.y);
    cross.setAttribute("x1", cx.toFixed(1));
    cross.setAttribute("x2", cx.toFixed(1));
    cross.setAttribute("visibility", "visible");
    dot.setAttribute("cx", cx.toFixed(1));
    dot.setAttribute("cy", cy.toFixed(1));
    dot.setAttribute("visibility", "visible");
    hoverLabel.textContent = `ω = ${best.w.toFixed(1)} meV · α²F = ${best.y.toFixed(3)}`;
  });

  hit.addEventListener("pointerleave", () => {
    cross.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    hoverLabel.textContent = "Hover plot to inspect";
  });
}

function renderGapReadout(d: ReturnType<typeof normalizeSolve>): void {
  const body = $("gap-body");
  const badge = $("gap-badge");
  if (d.withdrawn) {
    badge.className = "chip-tag chip-err";
    badge.textContent = "Withdrawn";
    body.innerHTML = `<div class="muted-xs">No gap calculation for withdrawn spectra.</div>`;
    return;
  }

  const tc = d.eliashbergTc;
  const g = d.gap || {};
  const lamFactor = num(
    g.lambda_factor ?? g.lambda_factor_needed ?? g.factor_lambda ?? g.lambda_multiplier
  );
  const lamNeeded = num(g.lambda_needed ?? g.required_lambda);
  const wlogFactor = num(
    g.omega_factor ?? g.omega_log_factor_needed ?? g.omega_log_factor ?? g.wlog_factor
  );
  const wlogNeeded = num(g.omega_needed_mev ?? g.omega_log_needed_mev ?? g.required_omega_log_mev);
  const deltaK = num(g.deficit_k ?? g.shortfall_k ?? g.delta_k) ?? (tc !== null ? 293 - tc : null);
  const reached = Boolean(g.reached ?? (tc !== null && tc >= 293));

  if (reached && tc !== null) {
    badge.className = "chip-tag chip-cobalt";
    badge.textContent = "Model ≥ 293 K";
    body.innerHTML = `
      <div class="gap-row"><span>Model T<sub>c</sub> vs 293 K</span><strong>+${(tc - 293).toFixed(1)} K</strong></div>
      <div class="muted-xs">${
        d.synthetic
          ? "This is a synthetic 2-mode spectrum showing the extreme λ and ω_H required — no ambient-pressure crystal is known to realize it."
          : "Computed model T_c meets 293 K target; experimental verification & independent replication are still required for any claim."
      }</div>
    `;
    return;
  }

  badge.className = "chip-tag chip-amber";
  badge.textContent = deltaK !== null ? `−${Math.max(0, deltaK).toFixed(0)} K short` : "Below 293 K";

  const rows: string[] = [];
  if (lamFactor !== null || lamNeeded !== null) {
    rows.push(
      `<div class="gap-row"><span>Boost λ (at fixed ω<sub>log</sub>)</span><strong>${
        lamFactor !== null ? `${lamFactor.toFixed(2)}×` : ""
      }${lamNeeded !== null ? ` (to λ ≈ ${lamNeeded.toFixed(2)})` : ""}</strong></div>`
    );
  }
  if (wlogFactor !== null || wlogNeeded !== null) {
    rows.push(
      `<div class="gap-row"><span>Boost ω<sub>log</sub> (at fixed λ)</span><strong>${
        wlogFactor !== null ? `${wlogFactor.toFixed(2)}×` : ""
      }${wlogNeeded !== null ? ` (to ${wlogNeeded.toFixed(0)} meV)` : ""}</strong></div>`
    );
  }
  if (!rows.length && tc !== null) {
    rows.push(
      `<div class="gap-row"><span>Shortfall to 293 K</span><strong>${(293 - tc).toFixed(1)} K</strong></div>`
    );
  }
  if (g.summary || g.note) {
    rows.push(`<div class="muted-xs">${esc(g.summary || g.note)}</div>`);
  }
  body.innerHTML = rows.join("");
}

function renderMuBar(
  items: Array<{ mu: number; tc: number }>,
  activeMu: number,
  withdrawn: boolean
): void {
  const el = $("mu-bar");
  if (withdrawn || !items.length) {
    el.innerHTML = `<div class="muted-xs">${
      withdrawn ? "Withheld." : "Sensitivity sweep unavailable."
    }</div>`;
    return;
  }
  const maxTc = Math.max(1, ...items.map((i) => i.tc));
  el.innerHTML = items
    .map((it) => {
      const pct = Math.max(2, Math.min(100, (it.tc / maxTc) * 100));
      const isAct = Math.abs(it.mu - activeMu) < 0.006 ? " active-mu" : "";
      return `
        <div class="mu-item${isAct}">
          <span class="mono">μ* ${it.mu.toFixed(2)}</span>
          <div class="mu-track"><div class="mu-fill" style="width:${pct.toFixed(1)}%"></div></div>
          <span class="mono" style="text-align:right">${it.tc.toFixed(1)} K</span>
        </div>
      `;
    })
    .join("");
}

// ---------------------------------------------------------------------------
// TAB 2: ALEXANDRIA ATLAS (27,187 SPECTRA)
// ---------------------------------------------------------------------------

let atlasSeq = 0;
async function runAtlasQuery(): Promise<void> {
  const seq = ++atlasSeq;
  const args: Record<string, unknown> = {
    formula_query: state.atlasQuery.trim(),
    has_h: state.atlasHasH ? true : null,
    in_bar_only: state.atlasInBar,
    min_lambda: state.atlasMinLam,
    max_e_above_hull: state.atlasMaxHull ? Number(state.atlasMaxHull) : null,
    sort_by: "lambda",
    limit: 60,
  };
  let data: any = null;
  try {
    data = await safeCallTool("app_atlas_slice", args);
  } catch {
    try {
      data = await safeCallTool("rtlab_query_atlas", args);
    } catch (err) {
      showToast(`Atlas query failed: ${err instanceof Error ? err.message : String(err)}`);
      return;
    }
  }
  if (seq !== atlasSeq || !data) return;
  state.atlasData = data;
  renderAtlas(data);
}

const debouncedAtlasQuery = debounce(() => void runAtlasQuery(), 160);

function normalizeAtlasRow(r: any) {
  return {
    raw: r,
    formula: r?.formula ?? r?.name ?? "—",
    id: r?.alexandria_id ?? r?.id ?? r?.entry_id ?? "",
    hasH: Boolean(r?.has_h ?? r?.has_H ?? String(r?.formula ?? "").includes("H")),
    lam: num(r?.lambda ?? r?.lam),
    lamTable: num(r?.lambda_table),
    wlog: num(r?.wlog_mev ?? r?.wlog_meV ?? r?.omega_log_mev ?? r?.wlog),
    w2: num(r?.w2_mev ?? r?.w2_meV ?? r?.omega_2_mev ?? r?.w2),
    fast: num(r?.fast_share ?? r?.fast_share_100mev),
    tcAd: num(r?.tc_allen_dynes_k),
    hull: num(r?.e_above_hull ?? r?.hull_ev ?? r?.e_hull),
    inBar: Boolean(
      r?.in_bar ??
        r?.in_shaded_bar ??
        ((num(r?.lambda ?? r?.lam) ?? 0) >= 0.5 && (num(r?.fast_share) ?? 0) >= 0.5)
    ),
    passAll: Boolean(r?.pass_bar ?? r?.pass ?? r?.pass_all),
  };
}

function renderAtlas(data: any): void {
  const summary = data?.summary_counts ?? data?.summary ?? {};
  const totalSpectra = num(data?.total_spectra ?? summary.spectra ?? summary.total_spectra) ?? 27187;
  const matched = num(data?.total_matched ?? summary.matched ?? data?.matched) ?? (data?.rows?.length ?? 0);
  const inBarMatched = num(summary.matched_in_bar ?? summary.lam_and_fast_half ?? summary.in_bar) ?? 30;
  const passAll = num(summary.pass_all) ?? 0;
  const warnings: string[] = Array.isArray(data?.warnings) ? data.warnings : [];

  $("atlas-stats").innerHTML = `
    <span>Matched: <strong>${matched.toLocaleString()}</strong> / ${totalSpectra.toLocaleString()}</span>
    <span>In shaded bar: <strong>${inBarMatched}</strong></span>
    <span>Pass all bars: <strong>${passAll}</strong></span>
    ${warnings.length ? `<span style="color:var(--amber-text);flex-basis:100%">${esc(warnings.join(" "))}</span>` : ""}
  `;

  const rows = Array.isArray(data?.rows) ? data.rows.map(normalizeAtlasRow) : [];
  $("atlas-table-count").textContent = `Showing ${rows.length} of ${matched.toLocaleString()}`;

  const grid = data?.density_grid ?? data?.grid ?? null;
  const barDotsRaw =
    data?.in_bar_dots ??
    grid?.in_bar_dots ??
    grid?.bar_dots ??
    data?.bar_dots ??
    rows.filter((r: any) => r.inBar).map((r: any) => r.raw);
  const barDots = Array.isArray(barDotsRaw) ? barDotsRaw.map(normalizeAtlasRow) : [];

  if (!state.selectedAtlasRow && (barDots.length || rows.length)) {
    state.selectedAtlasRow = barDots[0] ?? rows[0];
    state.pbeHullResult = null;
  }

  renderAtlasSVG(grid, barDots, rows);
  renderAtlasTable(rows);
  renderAtlasDetail(state.selectedAtlasRow);
}

function renderAtlasSVG(
  grid: any,
  barDots: ReturnType<typeof normalizeAtlasRow>[],
  rows: ReturnType<typeof normalizeAtlasRow>[]
): void {
  const wrap = $("atlas-svg-wrap");
  const W = 560;
  const H = 274;
  const padL = 44;
  const padR = 14;
  const padT = 16;
  const padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const nx = num(grid?.nx ?? grid?.cols ?? grid?.x_bins) ?? 48;
  const ny = num(grid?.ny ?? grid?.rows ?? grid?.y_bins) ?? 25;
  const xMin = num(grid?.x_min ?? grid?.lambda_min) ?? 0;
  const xMax = num(grid?.max_lambda ?? grid?.x_max ?? grid?.lambda_max) ?? 4.0;
  const yMin = num(grid?.y_min ?? grid?.fast_min) ?? 0;
  const yMax = num(grid?.y_max ?? grid?.fast_max) ?? 1.0;

  const X = (v: number) =>
    padL + (Math.max(0, Math.min(1, (v - xMin) / (xMax - xMin || 1))) * plotW);
  const Y = (v: number) =>
    padT + plotH - (Math.max(0, Math.min(1, (v - yMin) / (yMax - yMin || 1))) * plotH);

  // Extract cells from 2D array or sparse list [[bi, bj, count, "Ex1, Ex2"]]
  const cells: Array<{ ix: number; iy: number; n: number; samples?: string }> = [];
  let maxN = num(grid?.max_cell_count) ?? 1;
  const rawCells = grid?.cells ?? grid?.bins ?? grid?.counts;
  if (Array.isArray(rawCells)) {
    if (Array.isArray(rawCells[0]) && rawCells.length === ny && rawCells[0].length === nx) {
      for (let iy = 0; iy < ny; iy++) {
        for (let ix = 0; ix < nx; ix++) {
          const n = num(rawCells[iy][ix]) ?? 0;
          if (n > 0) {
            cells.push({ ix, iy, n });
            if (n > maxN) maxN = n;
          }
        }
      }
    } else if (Array.isArray(rawCells[0]) && rawCells.length === nx && rawCells[0].length === ny) {
      for (let ix = 0; ix < nx; ix++) {
        for (let iy = 0; iy < ny; iy++) {
          const n = num(rawCells[ix][iy]) ?? 0;
          if (n > 0) {
            cells.push({ ix, iy, n });
            if (n > maxN) maxN = n;
          }
        }
      }
    } else {
      for (const c of rawCells) {
        const ix = num(c?.ix ?? c?.x ?? c?.[0]);
        const iy = num(c?.iy ?? c?.y ?? c?.[1]);
        const n = num(c?.count ?? c?.n ?? c?.[2]) ?? 0;
        const samples = typeof c?.[3] === "string" ? c[3] : typeof c?.samples === "string" ? c.samples : "";
        if (ix !== null && iy !== null && n > 0) {
          cells.push({ ix, iy, n, samples });
          if (n > maxN) maxN = n;
        }
      }
    }
  }

  const cw = plotW / nx;
  const ch = plotH / ny;
  const cellMarkup = cells
    .map((c) => {
      const alpha = 0.12 + 0.68 * (Math.log1p(c.n) / Math.log1p(maxN));
      const rx = padL + c.ix * cw;
      const ry = padT + plotH - (c.iy + 1) * ch;
      const lamLo = xMin + (c.ix / nx) * (xMax - xMin);
      const lamHi = xMin + ((c.ix + 1) / nx) * (xMax - xMin);
      const fsLo = (yMin + (c.iy / ny) * (yMax - yMin)) * 100;
      const fsHi = (yMin + ((c.iy + 1) / ny) * (yMax - yMin)) * 100;
      const sampleTxt = c.samples ? ` · e.g. ${c.samples}` : "";
      return `<rect class="atlas-bin" x="${rx.toFixed(1)}" y="${ry.toFixed(1)}" width="${Math.max(
        1,
        cw - 0.6
      ).toFixed(1)}" height="${Math.max(1, ch - 0.6).toFixed(
        1
      )}" fill="var(--ink-2)" fill-opacity="${alpha.toFixed(2)}" data-info="${
        c.n
      } spectra · λ ${lamLo.toFixed(2)}–${lamHi.toFixed(2)} · fast ${fsLo.toFixed(
        0
      )}–${fsHi.toFixed(0)}%${esc(sampleTxt)}"/>`;
    })
    .join("");

  // Shaded bar (lambda >= 0.5, fast >= 0.50)
  const bx = X(0.5);
  const by = Y(1.0);
  const bw = Math.max(0, X(xMax) - bx);
  const bh = Math.max(0, Y(0.5) - by);

  // Dots to render (30 in-bar dots + matched rows if small subset)
  const dotsToPlot = barDots.length ? barDots : rows.slice(0, 40);
  const selFormula = state.selectedAtlasRow?.formula;
  const selLam = state.selectedAtlasRow?.lam;

  const dotsMarkup = dotsToPlot
    .map((d, idx) => {
      if (d.lam === null || d.fast === null) return "";
      const cx = X(d.lam);
      const cy = Y(d.fast);
      const isSel = selFormula === d.formula && Math.abs((selLam ?? -1) - d.lam) < 1e-4;
      const r = isSel ? 5.6 : 3.8;
      return `<circle class="atlas-dot" data-dot-idx="${idx}" cx="${cx.toFixed(
        1
      )}" cy="${cy.toFixed(1)}" r="${r}" fill="${
        d.inBar ? "var(--cobalt)" : "var(--amber)"
      }" stroke="${isSel ? "var(--ink-1)" : "var(--bg-1)"}" stroke-width="${
        isSel ? 2 : 1.1
      }" style="cursor:pointer"><title>${esc(d.formula)} · λ=${d.lam.toFixed(2)} · fast=${fmtPct(
        d.fast
      )}</title></circle>`;
    })
    .join("");

  // Axes ticks
  let xTicks = "";
  for (let v = 0; v <= xMax + 0.01; v += 0.5) {
    const x = X(v);
    xTicks += `<line x1="${x}" y1="${padT + plotH}" x2="${x}" y2="${padT + plotH + 4}" stroke="var(--line-1)"/>`;
    xTicks += `<text x="${x}" y="${padT + plotH + 15}" text-anchor="middle" fill="var(--ink-3)" font-size="9.5" font-family="var(--font-mono)">${v.toFixed(1)}</text>`;
  }
  let yTicks = "";
  for (let p = 0; p <= 100; p += 25) {
    const y = Y(p / 100);
    yTicks += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--line-2)" stroke-dasharray="${p === 0 ? "" : "2,3"}"/>`;
    yTicks += `<text x="${padL - 6}" y="${y + 3}" text-anchor="end" fill="var(--ink-3)" font-size="9.5" font-family="var(--font-mono)">${p}%</text>`;
  }

  wrap.innerHTML = `
    <svg id="atlas-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Alexandria Atlas scatter and density plot">
      ${yTicks}
      <rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(
    1
  )}" fill="var(--cobalt-soft)" stroke="var(--cobalt-border)" stroke-dasharray="4,3"/>
      <text x="${(bx + 6).toFixed(1)}" y="${(by + 13).toFixed(
    1
  )}" fill="var(--cobalt)" font-size="9.5" font-weight="700">Shaded bar (λ ≥ 0.5, fast ≥ 50%)</text>
      ${cellMarkup}
      <line x1="${padL}" y1="${padT + plotH}" x2="${W - padR}" y2="${padT + plotH}" stroke="var(--line-1)"/>
      <line x1="${padL}" y1="${padT}" x2="${padL}" y2="${padT + plotH}" stroke="var(--line-1)"/>
      ${xTicks}
      ${dotsMarkup}
      <text x="${padL + plotW / 2}" y="${H - 4}" text-anchor="middle" fill="var(--ink-2)" font-size="10">Electron-phonon coupling λ (Alexandria PBEsol)</text>
      <text x="12" y="${padT + plotH / 2}" text-anchor="middle" fill="var(--ink-2)" font-size="10" transform="rotate(-90 12 ${padT + plotH / 2})">Fast-mode share (≥100 meV)</text>
    </svg>
  `;

  const svg = $("atlas-svg");
  const info = $("atlas-hover-info");

  svg.querySelectorAll<SVGRectElement>(".atlas-bin").forEach((rect) => {
    rect.addEventListener("pointerenter", () => {
      info.textContent = rect.dataset.info || "";
    });
    rect.addEventListener("click", () => {
      info.textContent = rect.dataset.info || "";
    });
  });

  svg.querySelectorAll<SVGCircleElement>(".atlas-dot").forEach((dot) => {
    const idx = Number(dot.dataset.dotIdx);
    const entry = dotsToPlot[idx];
    if (!entry) return;
    dot.addEventListener("pointerenter", () => {
      info.textContent = `${entry.formula} · λ=${fmt(entry.lam, 2)} · fast=${fmtPct(entry.fast)}`;
    });
    dot.addEventListener("click", () => {
      state.selectedAtlasRow = entry;
      state.pbeHullResult = null;
      renderAtlas(state.atlasData);
    });
  });
}

function renderAtlasTable(rows: ReturnType<typeof normalizeAtlasRow>[]): void {
  const tbody = $("atlas-tbody");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="muted-xs" style="text-align:center;padding:16px">No matching spectra. Relax filters above.</td></tr>`;
    return;
  }
  const selF = state.selectedAtlasRow?.formula;
  const selL = state.selectedAtlasRow?.lam;

  tbody.innerHTML = rows
    .map((r, idx) => {
      const isSel = selF === r.formula && Math.abs((selL ?? -1) - (r.lam ?? -2)) < 1e-4;
      return `
        <tr data-row-idx="${idx}" class="${isSel ? "selected" : ""}">
          <td><strong>${esc(r.formula)}</strong>${r.hasH ? ' <span class="muted-xs">H</span>' : ""}</td>
          <td class="num">${fmt(r.lam, 2)}</td>
          <td class="num">${fmt(r.wlog, 0, " meV")}</td>
          <td class="num">${fmtPct(r.fast)}</td>
          <td class="num"><span class="bar-dot${r.inBar ? "" : " off"}" title="${
        r.inBar ? "Inside 30-dot shaded bar" : "Outside shaded bar"
      }"></span></td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll<HTMLTableRowElement>("tr[data-row-idx]").forEach((tr) => {
    const idx = Number(tr.dataset.rowIdx);
    const entry = rows[idx];
    if (!entry) return;
    tr.addEventListener("click", () => {
      state.selectedAtlasRow = entry;
      state.pbeHullResult = null;
      renderAtlas(state.atlasData);
    });
  });
}

function renderAtlasDetail(entry: ReturnType<typeof normalizeAtlasRow> | null): void {
  const box = $("atlas-detail");
  if (!entry) {
    box.innerHTML = `<div class="muted-xs">Select any dot or table row to inspect and check PBE convex hull stability.</div>`;
    return;
  }

  const hullHtml = state.pbeHullLoading
    ? `<div class="hull-box muted-xs">Querying Alexandria public OPTIMADE /pbe/v1 API...</div>`
    : state.pbeHullResult
    ? renderPbeHullBox(state.pbeHullResult)
    : "";

  const idInputHtml = !entry.id
    ? `<div class="hull-id-row">
         <input id="pbe-manual-id" type="text" placeholder="Alexandria ID (e.g. agm006188326 for Li2BH6)" />
       </div>`
    : "";

  box.innerHTML = `
    <div class="detail-top">
      <div>
        <span class="detail-formula">${esc(entry.formula)}</span>
        ${entry.id ? `<span class="mono muted-xs" style="margin-left:6px">${esc(entry.id)}</span>` : ""}
      </div>
      <span class="chip-tag ${entry.inBar ? "chip-cobalt" : ""}">${
    entry.inBar ? "Inside 30-dot Bar" : "Outside Bar"
  }</span>
    </div>
    <div class="detail-metrics">
      <div class="dm-cell">Coupling λ<strong>${fmt(entry.lam, 3)}</strong></div>
      <div class="dm-cell">ω<sub>log</sub><strong>${fmt(entry.wlog, 1, " meV")}</strong></div>
      <div class="dm-cell">Fast share<strong>${fmtPct(entry.fast)}</strong></div>
      <div class="dm-cell">ω₂<strong>${fmt(entry.w2, 1, " meV")}</strong></div>
      <div class="dm-cell">Allen–Dynes T<sub>c</sub><strong>${
        entry.tcAd !== null ? `${entry.tcAd.toFixed(1)} K` : "—"
      }</strong></div>
      <div class="dm-cell">Hydrogen<strong>${entry.hasH ? "Yes" : "No"}</strong></div>
    </div>
    ${idInputHtml}
    ${hullHtml}
    <div class="bridge-bar" style="margin-top:2px">
      <button id="btn-check-pbe" class="btn btn-secondary btn-sm" type="button">Check PBE Hull</button>
      <button id="btn-atlas-attach" class="btn btn-ghost btn-sm cap-context" type="button">Attach to Chat</button>
      <button id="btn-atlas-lit" class="btn btn-primary btn-sm cap-message" type="button">Investigate in Literature</button>
    </div>
  `;

  syncCapabilities();

  $("btn-check-pbe").addEventListener("click", async () => {
    const manualEl = document.getElementById("pbe-manual-id") as HTMLInputElement | null;
    const queryId = entry.id || manualEl?.value.trim() || "agm006188326";
    if (!entry.id && manualEl && !manualEl.value.trim()) {
      manualEl.value = queryId;
    }
    state.pbeHullLoading = true;
    state.pbeHullResult = null;
    renderAtlasDetail(entry);
    try {
      const res = await safeCallTool("rtlab_pbe_hull_check", {
        alexandria_ids: [queryId],
      });
      state.pbeHullResult = res;
    } catch (err) {
      state.pbeHullResult = {
        error: err instanceof Error ? err.message : String(err),
      };
    } finally {
      state.pbeHullLoading = false;
      renderAtlasDetail(entry);
    }
  });

  $("btn-atlas-attach")?.addEventListener("click", () => {
    const summary = [
      `# RT Lab Atlas Entry: ${entry.formula}`,
      `- Source: Alexandria PBEsol (computed model output, NOT a measurement)`,
      `- Coupling λ: ${fmt(entry.lam, 3)} | ω_log: ${fmt(entry.wlog, 1, " meV")} | ω_2: ${fmt(
        entry.w2,
        1,
        " meV"
      )}`,
      `- Fast-mode share (≥100 meV): ${fmtPct(entry.fast)} | Contains H: ${
        entry.hasH ? "yes" : "no"
      } | Inside 30-dot bar: ${entry.inBar ? "yes" : "no"}`,
      entry.id ? `- Alexandria ID: ${entry.id}` : "",
      state.pbeHullResult ? `- PBE Hull Check: ${JSON.stringify(state.pbeHullResult)}` : "",
    ]
      .filter(Boolean)
      .join("\n");
    void attachContext(`RT Lab Atlas: ${entry.formula}`, summary);
  });

  $("btn-atlas-lit")?.addEventListener("click", () => {
    const prompt = `Investigate Alexandria PBEsol candidate ${entry.formula}${
      entry.id ? ` (${entry.id})` : ""
    } (λ = ${fmt(entry.lam, 2)}, ω_log = ${fmt(entry.wlog, 0, " meV")}, fast share = ${fmtPct(
      entry.fast
    )}). Combine Scientific Literature, Chemistry bonding analysis, and RT Lab tools (including rtlab_pbe_hull_check and rtlab-skeptic) to check whether this structure is actually stable on the PBE convex hull, dynamically stable at 1 bar, or already studied in published papers.`;
    void sendPromptToChat(prompt);
  });
}

function renderPbeHullBox(res: any): string {
  if (!res) return "";
  if (res.error || res.offline) {
    return `<div class="hull-box" style="border-color:var(--amber-border);color:var(--amber-text)"><strong>PBE Hull Check:</strong> ${esc(
      res.error || res.message || "Offline or Alexandria OPTIMADE API unavailable."
    )}</div>`;
  }
  const items = Array.isArray(res.results) ? res.results : Array.isArray(res) ? res : [res];
  const lines = items.map((it: any) => {
    const id = it.id ?? it.alexandria_id ?? it.query ?? "Entry";
    if (it.error || it.status === "error" || it.status === "offline_error" || it.status === "invalid_id" || it.status === "not_found") {
      return `<div><strong>${esc(id)}:</strong> ${esc(it.error || it.interpretation || it.message || it.status)}</div>`;
    }
    const hullMev = num(it.hull_distance_mev_atom);
    const ehull = num(it.hull_distance_ev_atom ?? it.e_above_hull_pbe ?? it.e_above_hull);
    const trap = Boolean(it.pbesol_trap ?? (hullMev !== null && hullMev > 50) ?? (ehull !== null && ehull > 0.05));
    const decomp = it.decomposition
      ? typeof it.decomposition === "string"
        ? it.decomposition
        : JSON.stringify(it.decomposition)
      : Array.isArray(it.competing_phases)
      ? it.competing_phases.join(", ")
      : "";
    const hullDisp =
      hullMev !== null
        ? `${hullMev.toFixed(1)} meV/atom`
        : ehull !== null
        ? `${ehull.toFixed(3)} eV/atom`
        : "checked";
    return `<div><strong>${esc(id)}${it.formula ? ` (${esc(it.formula)})` : ""}</strong> · PBE E<sub>hull</sub>: <span class="mono">${esc(
      hullDisp
    )}</span>${
      trap ? ' <span class="chip-tag chip-amber">PBEsol trap risk</span>' : it.on_hull ? ' <span class="chip-tag chip-ok">On PBE hull</span>' : ""
    }${it.interpretation ? `<div class="muted-xs">${esc(it.interpretation)}</div>` : ""}${
      decomp ? `<div class="muted-xs">Decomposition: ${esc(decomp)}</div>` : ""
    }</div>`;
  });
  return `<div class="hull-box">${lines.join("")}</div>`;
}

// ---------------------------------------------------------------------------
// TAB 3: RUNS & DONATE COMPUTE
// ---------------------------------------------------------------------------

async function loadRunsBoard(pickRecommended = true): Promise<void> {
  try {
    const data = await safeCallTool("rtlab_runs_board", {
      pick_recommended: pickRecommended,
      monthly_units: state.calcUnits,
      machine: state.calcMachine,
      floor_units: state.calcFloor,
      track: state.selectedTrack,
    });
    if (!data) return;
    state.runsData = data;
    renderRunsBoard(data);
  } catch (err) {
    showToast(`Could not load runs board: ${err instanceof Error ? err.message : String(err)}`);
  }
}

const debouncedRunsBoard = debounce(() => void loadRunsBoard(false), 180);

function getJobTolerance(jobId: string, job: any): string {
  if (job?.tolerance) return String(job.tolerance);
  if (job?.state === "unstable" || (job?.runs || []).some((r: any) => r?.verdict === "unstable")) {
    const tol = num(job?.unstable_agree_within_cm1) ?? 5;
    return `±${tol} cm⁻¹ (unstable)`;
  }
  const aw = num(job?.agree_within);
  if (aw !== null) {
    return `±${aw} λ (${job?.recipe === "mgb2" || jobId.startsWith("mgb2-") ? "MgB₂ grid" : "crystal"})`;
  }
  if (jobId.startsWith("mgb2-grid")) return "±0.002 λ (MgB₂ grid)";
  return "±0.01 λ (crystal)";
}

function renderRunsBoard(data: any): void {
  const jobsRaw = data?.jobs;
  const jobsList: Array<{ id: string; data: any }> = Array.isArray(jobsRaw)
    ? jobsRaw.map((j: any) => ({ id: j.id ?? j.job ?? "job", data: j }))
    : jobsRaw && typeof jobsRaw === "object"
    ? Object.entries(jobsRaw).map(([id, j]) => ({ id, data: j }))
    : [];

  const summary = data?.summary ?? {};
  const confirmedCount =
    num(summary.confirmed ?? data?.confirmed_count) ??
    jobsList.filter((j) => String(j.data?.state || "").toLowerCase() === "confirmed").length;
  const confirmedUnstable = num(summary.confirmed_unstable) ?? 0;
  const totalCount = num(summary.total_jobs ?? data?.total_jobs) ?? jobsList.length;
  const totalDone = confirmedCount + confirmedUnstable;
  const pct = totalCount > 0 ? Math.round((totalDone / totalCount) * 100) : 0;

  $("runs-progress-pill").textContent = `${totalDone} / ${totalCount} confirmed`;
  const totalRuns = num(summary.total_runs);
  $("runs-progress-text").textContent = `${totalCount} recipes${
    totalRuns !== null ? ` · ${totalRuns} donor runs recorded` : ""
  }`;
  $("runs-progress-fill").style.width = `${pct}%`;
  if (data?.note) $("runs-board-note").textContent = String(data.note);
  updateMissionBanners(undefined, data?.mission);

  // Render 5-track humanitarian filter chips
  const tracksArr: any[] = Array.isArray(data?.tracks) ? data.tracks : [];
  const activeTrack = String(data?.selected_track || state.selectedTrack || "all");
  state.selectedTrack = activeTrack;
  const trackChipsEl = $("runs-track-chips");
  if (trackChipsEl && tracksArr.length) {
    const totalAll = tracksArr.reduce((acc, t) => acc + (Number(t?.job_count) || 0), 0);
    const chipsHtml = [
      `<button class="chip${activeTrack === "all" ? " active" : ""}" type="button" data-rtrack="all">All tracks (${totalAll})</button>`,
      ...tracksArr.map((t) => {
        const tid = String(t?.id || "");
        const cnt = Number(t?.job_count) || 0;
        const label = String(t?.short_name || t?.name || tid);
        return `<button class="chip${activeTrack === tid ? " active" : ""}" type="button" data-rtrack="${esc(tid)}">${esc(label)} (${cnt})</button>`;
      }),
    ].join("");
    trackChipsEl.innerHTML = chipsHtml;
    trackChipsEl.querySelectorAll<HTMLButtonElement>("button[data-rtrack]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedTrack = btn.dataset.rtrack || "all";
        void loadRunsBoard(true);
      });
    });
  }
  const trackInfoEl = $("runs-track-info");
  if (trackInfoEl) {
    const selObj = tracksArr.find((t) => t?.id === activeTrack);
    if (selObj) {
      trackInfoEl.classList.remove("hidden");
      trackInfoEl.innerHTML = `<strong>${esc(selObj.name)}:</strong> ${esc(selObj.tagline)}<br><span class="muted-xs">QE computes: ${esc(selObj.what_qe_computes)} · Caveat: ${esc(selObj.honest_caveat)}</span>`;
    } else {
      trackInfoEl.classList.add("hidden");
    }
  }

  const rec = data?.recommended_job;
  const recId = typeof rec === "string" ? rec : rec?.id ?? rec?.job ?? "";
  const recEl = $("runs-recommended");
  if (recId) {
    recEl.classList.remove("hidden");
    const recReason =
      typeof rec === "object" && rec?.reason
        ? rec.reason
        : "Anti-stampede pick: balances open confirmation need and runtime.";
    const recMin =
      typeof rec === "object" && num(rec?.est_minutes_selected) !== null
        ? ` (~${num(rec.est_minutes_selected)}m)`
        : "";
    recEl.innerHTML = `<strong>Recommended next run:</strong> <span class="mono">${esc(
      recId
    )}</span>${esc(recMin)} — ${esc(recReason)}`;
  } else {
    recEl.classList.add("hidden");
  }

  const times = data?.times ?? data?.runtimes ?? {};
  const jobsOrdered = recId
    ? [...jobsList].sort((a, b) => (a.id === recId ? -1 : b.id === recId ? 1 : 0))
    : jobsList;
  const listEl = $("runs-jobs-list");
  listEl.innerHTML = jobsOrdered.length
    ? jobsOrdered
        .map(({ id, data: j }) => {
      const isRec = id === recId;
      const stateStr = String(j?.state ?? "open");
      const isConf = stateStr.toLowerCase().startsWith("confirmed");
      const isUnstable = (j?.runs || []).some((r: any) => r?.verdict === "unstable");
      const badgeCls = isConf ? "chip-ok" : isUnstable ? "chip-amber" : "chip-cobalt";
      const tol = getJobTolerance(id, j);
      const tEntry = j?.times ?? times?.[id];
      const estSel = num(j?.est_minutes_selected ?? j?.est_minutes_cpu_highmem);
      const minsLabel =
        estSel !== null
          ? `~${Math.round(estSel)}m (${state.calcMachine === "cpu" ? "CPU" : "High-RAM"})`
          : Array.isArray(tEntry?.["cpu-highmem"])
          ? `${tEntry["cpu-highmem"][0]}m High-RAM`
          : "";
      const colabUrl =
        j?.colab_url ??
        `https://colab.research.google.com/github/craigm26/rtlab-runs/blob/main/notebooks/${encodeURIComponent(
          id
        )}.ipynb`;

      const runs: any[] = Array.isArray(j?.runs) ? j.runs : [];
      const donorPills = runs
        .map((r) => {
          const donor = r?.donor ?? "Donor";
          const sec = num(r?.total_seconds);
          const dur = sec !== null ? `${Math.round(sec / 60)}m` : "";
          const metric =
            r?.lowest_cm1 !== undefined && r?.lowest_cm1 !== null
              ? `${Number(r.lowest_cm1).toFixed(1)} cm⁻¹`
              : Array.isArray(r?.lambda) && r.lambda.length
              ? `λ=${Number(r.lambda[0]).toFixed(3)}`
              : r?.verdict ?? "";
          return `<span class="donor-pill">${esc(donor)}${dur ? ` · ${dur}` : ""}${
            metric ? ` · <span class="mono">${esc(metric)}</span>` : ""
          }</span>`;
        })
        .join("");

      return `
        <article class="job-card${isRec ? " recommended" : ""}">
          <div class="job-top">
            <div>
              <span class="job-id">${esc(id)}</span>
              ${j?.material ? `<span class="muted-xs" style="margin-left:6px">${esc(j.material)}</span>` : ""}
              ${isRec ? ' <span class="chip-tag chip-cobalt">Recommended</span>' : ""}
            </div>
            <span class="chip-tag ${badgeCls}">${esc(stateStr)}</span>
          </div>
          <p class="job-q">${esc(j?.question ?? "")}</p>
          <div class="job-meta-row">
            <span class="chip-tag">Tol: ${esc(tol)}</span>
            ${minsLabel ? `<span class="chip-tag">${esc(minsLabel)}</span>` : ""}
            ${donorPills || '<span class="muted-xs">No runs submitted yet</span>'}
          </div>
          <div class="action-row" style="margin-top:4px">
            <button class="btn btn-ghost btn-sm cap-openlink job-colab-btn" type="button" data-url="${esc(
              colabUrl
            )}">Open ${esc(id)} in Colab ↗</button>
          </div>
        </article>
      `;
    })
    .join("")
    : `<article class="job-card"><div class="job-top"><span class="job-id">No queued jobs in this track yet</span><span class="chip-tag chip-cobalt">Accepting proposals</span></div><p class="job-q">This humanitarian track uses Quantum ESPRESSO <code>run_property.py</code> (SCF + NSCF + DOS / magnetism / band-gap) and is open for published crystal proposals.</p><div class="action-row" style="margin-top:4px"><button class="btn btn-primary btn-sm cap-message propose-track-btn" type="button">Draft a Published Job Proposal</button><button class="btn btn-ghost btn-sm cap-openlink track-portal-btn" type="button" data-url="${esc(PORTAL_URL)}/tracks/${esc(activeTrack === "all" ? "" : `${activeTrack}/`)}">Open on matterforhumanity.org ↗</button></div></article>`;

  listEl.querySelectorAll<HTMLButtonElement>(".job-colab-btn, .track-portal-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.url) void openExternal(btn.dataset.url);
    });
  });
  listEl.querySelectorAll<HTMLButtonElement>(".propose-track-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      void sendPromptToChat(
        `Help me propose a pre-registered published crystal verification job for the "${state.selectedTrack}" track on Matter for Humanity / rtlab-runs via rtlab_prepare_contribution(kind="propose_job", track="${state.selectedTrack}", ...) using a peer-reviewed DOI or public Materials Project / Alexandria structure.`
      );
    });
  });

  syncCapabilities();
  renderCalculator(data);
}

function renderCalculator(data?: any): void {
  $("out-calc-units").textContent = `${state.calcUnits} u/mo`;
  $("out-calc-floor").textContent = `${state.calcFloor} u`;
  ($("calc-units") as HTMLInputElement).value = String(state.calcUnits);
  ($("calc-floor") as HTMLInputElement).value = String(state.calcFloor);
  $("mach-highmem").classList.toggle("active", state.calcMachine === "cpu-highmem");
  $("mach-cpu").classList.toggle("active", state.calcMachine === "cpu");

  const est = data?.credit_estimate ?? data?.donation_estimate ?? data?.estimate ?? null;
  const estMatchesInputs =
    est &&
    est.machine === state.calcMachine &&
    Math.abs((num(est.monthly_units) ?? -1) - state.calcUnits) < 0.01;
  const rateHr =
    (estMatchesInputs ? num(est.typical_units_per_hour) : null) ??
    (state.calcMachine === "cpu" ? 0.08 : 0.26);
  const avgMins = state.calcMachine === "cpu" ? 38 : 18;
  const unitsPerRun =
    (estMatchesInputs ? num(est.avg_typical_units_per_run) : null) ??
    Math.round(rateHr * ((avgMins + 2) / 60) * 1000) / 1000;
  const effectiveCap = Math.min(state.calcUnits, 60);
  const runsPerMonth =
    (estMatchesInputs ? num(est.typical_runs_per_month) : null) ??
    Math.max(1, Math.floor(effectiveCap / Math.max(0.01, unitsPerRun)));

  $("calc-summary").innerHTML = `
    <div class="dm-cell">Est. runs/mo<strong>~${runsPerMonth}</strong></div>
    <div class="dm-cell">Units / run<strong>~${unitsPerRun.toFixed(2)} u</strong></div>
    <div class="dm-cell">Burn rate<strong>${rateHr.toFixed(2)} u/hr</strong></div>
  `;

  const rec = data?.recommended_job;
  const recId = (typeof rec === "string" ? rec : rec?.id ?? rec?.job) || "mgb2-grid-16";
  const cmds = estMatchesInputs && data?.commands ? data.commands : null;

  const trackFlag = state.selectedTrack && state.selectedTrack !== "all" ? ` --track ${state.selectedTrack}` : "";
  const installLine =
    cmds?.install || "pipx install git+https://github.com/craigm26/rtlab-runs.git";
  const colabCmd = cmds?.setup_monthly
    ? `${installLine}\n${cmds.colab_signin || "pip install google-colab-cli && colab usage"}\n${cmds.setup_monthly}\n${cmds.install_timer || "rtlab-donate timer"}\n# Or run a bounded bulk batch right now:\n${cmds.batch_colab || `rtlab-donate auto${trackFlag} --max-runs 4 --budget-units 0.5 --machine ${state.calcMachine} --floor ${state.calcFloor} --submit`}`
    : `${installLine}\npip install google-colab-cli && colab usage\nrtlab-donate setup --monthly-units ${state.calcUnits} --floor ${state.calcFloor} --machine ${state.calcMachine}${trackFlag}\nrtlab-donate timer\n# Or run a bounded bulk batch right now:\nrtlab-donate auto${trackFlag} --max-runs 4 --budget-units 0.5 --machine ${state.calcMachine} --floor ${state.calcFloor} --submit`;

  const dockerCmd = cmds?.docker_auto
    ? `${cmds.local_linux || `rtlab-donate ${recId} --local --submit`}\n# or directly with Docker:\n${cmds.docker_auto}`
    : `rtlab-donate ${recId} --local --submit\n# or directly with Docker:\ndocker build -t rtlab-runner https://github.com/craigm26/rtlab-runs.git && docker run --rm -v "$PWD/out:/out" rtlab-runner ${recId}`;

  $("cmd-colab").textContent = colabCmd;
  $("cmd-docker").textContent = dockerCmd;
}

// ---------------------------------------------------------------------------
// TAB 4: GATES & LEDGER
// ---------------------------------------------------------------------------

function fillGateInputs(presetKey: string): void {
  const p = GATE_PRESETS[presetKey];
  if (!p) return;
  ($("g-dos") as HTMLInputElement).value = String(p.dos);
  ($("g-stress") as HTMLInputElement).value = String(p.stress);
  ($("g-phonon") as HTMLInputElement).value = String(p.phonon);
  ($("g-gap") as HTMLInputElement).value = String(p.gap);
  ($("g-hpart") as HTMLInputElement).value = String(p.hpart);
  ($("g-lam") as HTMLInputElement).value = String(p.lam);
  ($("g-wlog") as HTMLInputElement).value = String(p.wlog);
}

async function evaluateGatesPreset(presetKey: string): Promise<void> {
  fillGateInputs(presetKey);
  if (presetKey === "clear") {
    $("gates-results").innerHTML = `<div class="muted-xs">Enter values above and click Evaluate 6 Gates.</div>`;
    $("gates-overall-pill").className = "chip-tag";
    $("gates-overall-pill").textContent = "Cleared";
    return;
  }
  await runCheckGates();
}

async function runCheckGates(): Promise<void> {
  const readNum = (id: string): number | null => {
    const raw = ($(id) as HTMLInputElement).value.trim();
    if (!raw) return null;
    const n = Number(raw);
    return Number.isFinite(n) ? n : null;
  };
  const args: Record<string, unknown> = {
    dos_at_fermi_level: readNum("g-dos"),
    abs_final_stress_kbar: readNum("g-stress"),
    lowest_phonon_thz: readNum("g-phonon"),
    lambda_gap_relative: readNum("g-gap"),
    hydrogen_participation: readNum("g-hpart"),
    lambda_val: readNum("g-lam"),
    omega_log_mev: readNum("g-wlog"),
  };
  try {
    const data = await safeCallTool("rtlab_check_gates", args);
    if (!data) return;
    state.gatesResult = data;
    renderGatesResult(data);
  } catch (err) {
    showToast(`Gate check error: ${err instanceof Error ? err.message : String(err)}`);
  }
}

function renderGatesResult(data: any): void {
  const gates: any[] = Array.isArray(data?.gates)
    ? data.gates
    : Array.isArray(data?.results)
    ? data.results
    : [];

  const overall = String(data?.overall_status || "").toLowerCase();
  const allPassed = Boolean(overall === "pass_all" || data?.all_passed || data?.passed);
  const hasFail =
    overall === "fail" ||
    gates.some((g) => String(g?.status || "").toLowerCase() === "fail" || g?.passed === false);
  const pill = $("gates-overall-pill");
  pill.className = "chip-tag";
  if (allPassed && !hasFail && gates.length > 0) {
    pill.classList.add("chip-ok");
    pill.textContent = "All 6 Pass";
  } else if (hasFail) {
    pill.classList.add("chip-err");
    pill.textContent = data?.first_failed_gate ? `Fail: ${data.first_failed_gate}` : "Rejected";
  } else {
    pill.classList.add("chip-amber");
    pill.textContent = "Incomplete";
  }

  const list = $("gates-results");
  list.innerHTML = gates
    .map((g, i) => {
      const statusRaw = String(
        g?.status ?? (g?.passed === true ? "pass" : g?.passed === false ? "fail" : "missing")
      ).toLowerCase();
      const cls = statusRaw === "pass" ? "pass" : statusRaw === "fail" ? "fail" : "missing";
      const tagCls =
        cls === "pass" ? "chip-ok" : cls === "fail" ? "chip-err" : "";
      const threshold =
        g?.rule ??
        g?.threshold_text ??
        (typeof g?.threshold === "object"
          ? `λ ≥ ${g.threshold?.lambda ?? 1.5}, ω_log ≥ ${g.threshold?.omega_log_mev ?? 80} meV`
          : `${g?.operator ?? ""} ${g?.threshold ?? ""} ${g?.unit ?? ""}`.trim());
      const valText =
        g?.value !== undefined && g?.value !== null
          ? typeof g.value === "object"
            ? `λ=${g.value.lambda ?? "—"}, ω_log=${g.value.omega_log_mev ?? "—"}`
            : `${g.value}`
          : "missing";

      return `
        <div class="gate-row ${cls}">
          <div>
            <div class="gate-title">${i}. ${esc(g?.id ?? g?.name ?? "gate")} <span class="mono muted-xs">(${esc(
        threshold
      )})</span></div>
            <div class="gate-desc">${esc(g?.plain ?? g?.detail ?? g?.message ?? "")} · Input: <span class="mono">${esc(
        valText
      )}</span></div>
          </div>
          <span class="chip-tag ${tagCls}">${esc(statusRaw.toUpperCase())}</span>
        </div>
      `;
    })
    .join("");

  if (data?.disclaimer || data?.passing_means) {
    list.innerHTML += `<div class="muted-xs footnote">${esc(
      data.disclaimer || data.passing_means
    )}</div>`;
  }
}

let ledgerSeq = 0;
async function runLedgerQuery(): Promise<void> {
  const seq = ++ledgerSeq;
  const q = state.ledgerQuery.trim();
  try {
    let data: any;
    if (state.ledgerView === "history" && !q) {
      // server slices active-first [:60] on empty query; fetch withdrawn + superseded explicitly
      const [wd, sup] = await Promise.all([
        safeCallTool("rtlab_query_ledger", {
          query: "withdrawn",
          evidence: state.ledgerEvidence,
          include_history: true,
        }),
        safeCallTool("rtlab_query_ledger", {
          query: "superseded",
          evidence: state.ledgerEvidence,
          include_history: true,
        }),
      ]);
      const seen = new Set<string>();
      const mergedClaims: any[] = [];
      for (const c of [...(wd?.claims || []), ...(sup?.claims || [])]) {
        const st = String(c?.status || "").toLowerCase();
        if ((st === "withdrawn" || st === "superseded") && !seen.has(c.id)) {
          seen.add(c.id);
          mergedClaims.push(c);
        }
      }
      const seenCorr = new Set<string>();
      const mergedCorrs: any[] = [];
      for (const c of [...(wd?.corrections || []), ...(sup?.corrections || [])]) {
        if (!seenCorr.has(c.id)) {
          seenCorr.add(c.id);
          mergedCorrs.push(c);
        }
      }
      data = {
        ...(wd || sup || {}),
        claims: mergedClaims,
        corrections: mergedCorrs.length ? mergedCorrs : state.ledgerData?.corrections || [],
      };
    } else {
      data = await safeCallTool("rtlab_query_ledger", {
        query: q,
        evidence: state.ledgerEvidence,
        include_history: true,
      });
    }
    if (seq !== ledgerSeq || !data) return;
    state.ledgerData = data;
    renderLedger(data);
  } catch (err) {
    if (seq !== ledgerSeq) return;
    showToast(`Ledger error: ${err instanceof Error ? err.message : String(err)}`);
  }
}

const debouncedLedgerQuery = debounce(() => void runLedgerQuery(), 160);

function renderLedger(data: any): void {
  const claims: any[] = Array.isArray(data?.claims) ? data.claims : [];
  const corrections: any[] = Array.isArray(data?.corrections) ? data.corrections : [];
  const list = $("ledger-list");

  if (state.ledgerView === "corrections") {
    $("ledger-count").textContent = `${corrections.length} corrections`;
    if (!corrections.length) {
      list.innerHTML = `<div class="muted-xs" style="padding:12px">No corrections match this search.</div>`;
      return;
    }
    list.innerHTML = corrections
      .map((c) => {
        const typ = String(c?.type ?? "correction").toLowerCase();
        const isWd = typ === "withdrawal";
        const cls = isWd ? "status-withdrawn" : "status-superseded";
        const tagCls = isWd ? "chip-err" : "chip-amber";
        return `
          <article class="ledger-item ${cls}">
            <div class="ledger-head">
              <span class="ledger-id">${esc(c?.id ?? "correction")}</span>
              <div>
                <span class="muted-xs">${esc(c?.date ?? "")}</span>
                <span class="chip-tag ${tagCls}">${esc(typ)}</span>
              </div>
            </div>
            ${c?.was ? `<div class="muted-xs"><strong>Was:</strong> ${esc(c.was)}</div>` : ""}
            ${c?.now ? `<div style="font-size:12px"><strong>Now:</strong> ${esc(c.now)}</div>` : ""}
            ${c?.why ? `<div class="muted-xs"><strong>Why:</strong> ${esc(c.why)}</div>` : ""}
          </article>
        `;
      })
      .join("");
    return;
  }

  let filtered = claims;
  if (state.ledgerView === "active") {
    filtered = claims.filter((c) => {
      const st = String(c?.status ?? "active").toLowerCase();
      return st === "active";
    });
  } else if (state.ledgerView === "history") {
    filtered = claims.filter((c) => {
      const st = String(c?.status ?? "active").toLowerCase();
      return st === "superseded" || st === "withdrawn";
    });
  }

  $("ledger-count").textContent = `${filtered.length} claims · ${corrections.length} corrections`;

  if (!filtered.length) {
    list.innerHTML = `<div class="muted-xs" style="padding:12px">No ledger entries match this filter.</div>`;
    return;
  }

  list.innerHTML = filtered
    .slice(0, 60)
    .map((c) => {
      const status = String(c?.status ?? "active").toLowerCase();
      const cls =
        status === "withdrawn"
          ? "status-withdrawn"
          : status === "superseded"
          ? "status-superseded"
          : "";
      const tagCls =
        status === "withdrawn"
          ? "chip-err"
          : status === "superseded"
          ? "chip-amber"
          : "chip-ok";
      const evTag =
        c?.evidence && String(c.evidence).toLowerCase() !== status
          ? `<span class="chip-tag">${esc(c.evidence)}</span>`
          : "";
      const numericHead =
        c?.value !== undefined && c?.value !== null
          ? `<strong class="mono">${esc(c.value)}${c?.unit ? ` ${esc(c.unit)}` : ""}</strong> — `
          : "";
      const bodyText = c?.text ?? c?.statement ?? c?.claim ?? "";
      const valHtml = `${numericHead}${esc(bodyText)}`;
      const warn =
        c?.warning
          ? `<div class="ledger-warn">${esc(c.warning)}</div>`
          : status === "withdrawn"
          ? `<div class="ledger-warn">WITHDRAWN — do not cite as active.${
              c?.correction ? ` Correction: ${esc(c.correction)}` : ""
            }</div>`
          : status === "superseded"
          ? `<div class="ledger-warn">SUPERSEDED${
              c?.superseded_by
                ? ` by ${esc(
                    Array.isArray(c.superseded_by) ? c.superseded_by.join(", ") : c.superseded_by
                  )}`
                : ""
            }${c?.correction ? ` (${esc(c.correction)})` : ""}</div>`
          : "";
      const srcStr = c?.source_authors
        ? `${c.source_authors}${c.source_year ? ` (${c.source_year})` : ""}${
            c.source_doi ? ` · DOI ${c.source_doi}` : ""
          }`
        : typeof c?.source === "string"
        ? c.source
        : c?.source?.authors
        ? `${c.source.authors} (${c.source.year ?? ""})${
            c.source.doi ? ` · DOI ${c.source.doi}` : ""
          }`
        : c?.source_key ?? "";

      return `
        <article class="ledger-item ${cls}">
          <div class="ledger-head">
            <span class="ledger-id">${esc(c?.id ?? "claim")}</span>
            <div style="display:flex;gap:4px;align-items:center">
              ${evTag}
              <span class="chip-tag ${tagCls}">${esc(status)}</span>
            </div>
          </div>
          <div class="ledger-val">${valHtml}</div>
          ${warn}
          ${srcStr ? `<div class="muted-xs">${esc(srcStr)}</div>` : ""}
        </article>
      `;
    })
    .join("");
}

// ---------------------------------------------------------------------------
// Inbound Host Tool Notifications
// ---------------------------------------------------------------------------

function handleToolResult(result: any): void {
  const data = extractStructured(result);
  if (!data || typeof data !== "object") return;

  updateMissionBanners(data.disclaimer, data.mission);

  // Detect which tool produced this structuredContent
  if (data.view === "workbench" || "tab" in data || "board_summary" in data || "atlas_summary" in data) {
    // open_rtlab_workbench snapshot
    if (typeof data.material === "string" && data.material.trim()) {
      const m = data.material.trim().toLowerCase();
      state.solverPreset = m;
      renderPresetChips();
      syncSolverSlidersUI();
    }
    const targetTab = (["solver", "atlas", "runs", "gates"].includes(data.tab)
      ? data.tab
      : "solver") as TabId;
    switchTab(targetTab, false);
    if (data.initial_solve) {
      state.loadedTabs.solver = true;
      renderSolverResult(data.initial_solve);
    } else if (targetTab === "solver" && state.connected) {
      state.loadedTabs.solver = true;
      void runSolver();
    } else if (state.connected) {
      void loadTab(targetTab);
    }
    return;
  }

  if (data.view === "solver" || "eliashberg_tc_k" in data || "allen_dynes_tc_k" in data || "refused" in data) {
    state.loadedTabs.solver = true;
    switchTab("solver", false);
    renderSolverResult(data);
    return;
  }

  if (data.view === "atlas" || "density_grid" in data || "total_matched" in data) {
    state.loadedTabs.atlas = true;
    switchTab("atlas", false);
    state.atlasData = data;
    renderAtlas(data);
    return;
  }

  if (data.view === "runs" || ("jobs" in data && ("summary" in data || "recommended_job" in data))) {
    state.loadedTabs.runs = true;
    switchTab("runs", false);
    state.runsData = data;
    renderRunsBoard(data);
    return;
  }

  if (data.view === "gates" || ("gates" in data && ("overall_status" in data || "all_passed" in data))) {
    state.loadedTabs.gates = true;
    switchTab("gates", false);
    state.gatesResult = data;
    renderGatesResult(data);
    return;
  }

  if (data.view === "ledger" || "claims" in data || "corrections" in data) {
    state.loadedTabs.gates = true;
    switchTab("gates", false);
    state.ledgerData = data;
    renderLedger(data);
  }
}

// ---------------------------------------------------------------------------
// Wire UI Events
// ---------------------------------------------------------------------------

function bindEvents(): void {
  // Tabs
  document.querySelectorAll<HTMLButtonElement>(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      switchTab((btn.dataset.tab as TabId) || "solver", true);
    });
  });

  // Solver presets
  renderPresetChips();
  syncSolverSlidersUI();
  $("solver-presets").addEventListener("click", (ev) => {
    const btn = (ev.target as HTMLElement).closest<HTMLButtonElement>("button[data-preset]");
    if (!btn) return;
    const id = btn.dataset.preset!;
    state.solverPreset = id;
    const def = SOLVER_PRESETS.find((p) => p.id === id);
    if (def?.modes) {
      state.wh = def.modes.wh;
      state.lh = def.modes.lh;
      state.wf = def.modes.wf;
      state.lf = def.modes.lf;
      state.muStar = def.modes.mu;
    }
    renderPresetChips();
    syncSolverSlidersUI();
    void runSolver();
  });

  // Solver sliders
  $("sl-mu").addEventListener("input", (e) => {
    state.muStar = Number((e.target as HTMLInputElement).value);
    syncSolverSlidersUI();
    debouncedRunSolver();
  });

  const bind2ModeSlider = (id: string, key: "wh" | "lh" | "wf" | "lf") => {
    $(id).addEventListener("input", (e) => {
      state[key] = Number((e.target as HTMLInputElement).value);
      if (state.solverPreset !== "demand_293k" && state.solverPreset !== "two_mode") {
        state.solverPreset = "two_mode";
        renderPresetChips();
      }
      syncSolverSlidersUI();
      debouncedRunSolver();
    });
  };
  bind2ModeSlider("sl-wh", "wh");
  bind2ModeSlider("sl-lh", "lh");
  bind2ModeSlider("sl-wf", "wf");
  bind2ModeSlider("sl-lf", "lf");

  // Solver Bridge buttons
  $("btn-solver-attach").addEventListener("click", () => {
    const d = state.lastSolve;
    if (!d) return;
    const text = d.withdrawn
      ? `# RT Lab Spectrum: ${d.label} (WITHDRAWN)\nNo T_c or λ verdict. ${d.withdrawalReason}`
      : [
          `# RT Lab Eliashberg Result: ${d.label}`,
          `- Provenance: ${d.provenance} (model calculation, NOT a measurement)`,
          `- Eliashberg T_c: ${fmt(d.eliashbergTc, 1, " K")} | Allen–Dynes T_c: ${fmt(
            d.allenDynesTc,
            1,
            " K"
          )} (at μ* = ${d.muStar.toFixed(2)})`,
          `- Coupling λ: ${fmt(d.lambdaVal, 3)} | ω_log: ${fmt(
            d.wlog,
            1,
            " meV"
          )} | Fast share (≥100 meV): ${fmtPct(d.fastShare)}`,
          d.synthetic
            ? `- 2-Mode params: ω_H=${state.wh} meV (λ_H=${state.lh.toFixed(2)}), ω_F=${
                state.wf
              } meV (λ_F=${state.lf.toFixed(2)})`
            : "",
        ]
          .filter(Boolean)
          .join("\n");
    void attachContext(`RT Lab Spectrum: ${d.label}`, text);
  });

  $("btn-solver-skeptic").addEventListener("click", () => {
    const d = state.lastSolve;
    const name = d?.label ?? state.solverPreset;
    const summary = d && !d.withdrawn
      ? `Eliashberg T_c = ${fmt(d.eliashbergTc, 1, " K")} (Allen–Dynes ${fmt(
          d.allenDynesTc,
          1,
          " K"
        )}), λ = ${fmt(d.lambdaVal, 2)}, ω_log = ${fmt(
          d.wlog,
          1,
          " meV"
        )}, fast share = ${fmtPct(d.fastShare)} at μ* = ${d.muStar.toFixed(2)}`
      : `preset ${name}`;
    const prompt = `Stress-test ${name} (${summary}) using the rtlab-skeptic subagent together with Scientific Literature and Chemistry analysis. Check Gao et al. (2025) ambient-pressure bounds, PBE vs PBEsol hull traps, smearing/k-mesh convergence, anharmonic/ZPE caveats, and the 6 RT Lab criteria_rule rejection gates.`;
    void sendPromptToChat(prompt);
  });

  // Atlas controls
  $("atlas-search").addEventListener("input", (e) => {
    state.atlasQuery = (e.target as HTMLInputElement).value;
    debouncedAtlasQuery();
  });
  $("atlas-toggle-h").addEventListener("click", (e) => {
    state.atlasHasH = !state.atlasHasH;
    (e.currentTarget as HTMLElement).setAttribute("aria-pressed", String(state.atlasHasH));
    void runAtlasQuery();
  });
  $("atlas-toggle-bar").addEventListener("click", (e) => {
    state.atlasInBar = !state.atlasInBar;
    (e.currentTarget as HTMLElement).setAttribute("aria-pressed", String(state.atlasInBar));
    void runAtlasQuery();
  });
  $("atlas-min-lam").addEventListener("input", (e) => {
    state.atlasMinLam = Number((e.target as HTMLInputElement).value);
    $("out-atlas-lam").textContent = state.atlasMinLam.toFixed(2);
    debouncedAtlasQuery();
  });
  $("atlas-max-hull").addEventListener("change", (e) => {
    state.atlasMaxHull = (e.target as HTMLSelectElement).value;
    void runAtlasQuery();
  });
  $("atlas-reset").addEventListener("click", () => {
    state.atlasQuery = "";
    state.atlasHasH = false;
    state.atlasInBar = false;
    state.atlasMinLam = 0;
    state.atlasMaxHull = "";
    ($("atlas-search") as HTMLInputElement).value = "";
    $("atlas-toggle-h").setAttribute("aria-pressed", "false");
    $("atlas-toggle-bar").setAttribute("aria-pressed", "false");
    ($("atlas-min-lam") as HTMLInputElement).value = "0";
    $("out-atlas-lam").textContent = "0.00";
    ($("atlas-max-hull") as HTMLSelectElement).value = "";
    void runAtlasQuery();
  });

  // Runs & Donate controls
  $("btn-pick-job").addEventListener("click", () => {
    void loadRunsBoard(true).then(() => showToast("Selected anti-stampede recommended job."));
  });
  $("btn-open-portal")?.addEventListener("click", () => {
    const url = state.runsData?.portal_url || PORTAL_URL;
    void openExternal(url);
  });
  $("btn-open-colab").addEventListener("click", () => {
    const url =
      state.runsData?.auto_donor_colab_url ||
      state.runsData?.auto_donor_url ||
      AUTO_DONOR_COLAB_URL;
    void openExternal(url);
  });
  $("btn-open-dropbox")?.addEventListener("click", () => {
    const url = state.runsData?.dropbox_url || DROPBOX_URL;
    void openExternal(url);
  });
  $("calc-units").addEventListener("input", (e) => {
    state.calcUnits = Number((e.target as HTMLInputElement).value);
    renderCalculator(state.runsData);
    debouncedRunsBoard();
  });
  $("calc-floor").addEventListener("input", (e) => {
    state.calcFloor = Number((e.target as HTMLInputElement).value);
    renderCalculator(state.runsData);
    debouncedRunsBoard();
  });
  document.querySelectorAll<HTMLButtonElement>(".seg[data-machine]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.calcMachine = btn.dataset.machine === "cpu" ? "cpu" : "cpu-highmem";
      renderCalculator(state.runsData);
      debouncedRunsBoard();
    });
  });
  document.querySelectorAll<HTMLButtonElement>(".btn-copy").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.copy;
      if (targetId) void copyText($(targetId).textContent || "");
    });
  });
  $("btn-runs-agent").addEventListener("click", () => {
    const trackClause = state.selectedTrack && state.selectedTrack !== "all" ? `, track="${state.selectedTrack}"` : "";
    const prompt = `Help me either (1) safely configure Matter for Humanity / RT Lab compute donation via rtlab_prepare_contribution (monthly_units=${state.calcUnits}, floor_units=${state.calcFloor}, machine=${state.calcMachine}${trackClause}, with fail-closed spending guards and my explicit approval before running anything) OR (2) propose a new pre-registered Quantum ESPRESSO verification job for the public board.`;
    void sendPromptToChat(prompt);
  });

  // Gates & Ledger controls
  $("gates-presets").addEventListener("click", (ev) => {
    const btn = (ev.target as HTMLElement).closest<HTMLButtonElement>("button[data-gpreset]");
    if (!btn) return;
    void evaluateGatesPreset(btn.dataset.gpreset!);
  });
  $("gates-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    void runCheckGates();
  });
  $("btn-gates-attach").addEventListener("click", () => {
    if (!state.gatesResult) return;
    const summary = `# RT Lab 6-Gate Criteria Evaluation\n${JSON.stringify(
      state.gatesResult,
      null,
      2
    )}`;
    void attachContext("RT Lab 6-Gate Check", summary);
  });
  $("ledger-search").addEventListener("input", (e) => {
    state.ledgerQuery = (e.target as HTMLInputElement).value;
    debouncedLedgerQuery();
  });
  $("ledger-evidence").addEventListener("change", (e) => {
    state.ledgerEvidence = (e.target as HTMLSelectElement).value;
    void runLedgerQuery();
  });
  document.querySelectorAll<HTMLButtonElement>(".l-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.ledgerView = (btn.dataset.lview as AppState["ledgerView"]) || "all";
      document.querySelectorAll<HTMLButtonElement>(".l-tab").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      void runLedgerQuery();
    });
  });
}

// ---------------------------------------------------------------------------
// Bootstrap — Register MCP App handlers BEFORE app.connect()!
// ---------------------------------------------------------------------------

bindEvents();
renderCalculator();

app.ontoolinput = ({ arguments: args }) => {
  if (args && typeof args === "object") {
    const tab = (args as Record<string, unknown>).tab;
    if (typeof tab === "string" && ["solver", "atlas", "runs", "gates"].includes(tab)) {
      switchTab(tab as TabId, false);
    }
    const mat = (args as Record<string, unknown>).material;
    if (typeof mat === "string" && mat.trim()) {
      state.solverPreset = mat.trim().toLowerCase();
      renderPresetChips();
      syncSolverSlidersUI();
    }
  }
};

app.ontoolresult = (result) => {
  handleToolResult(result);
};

app.ontoolcancelled = () => {
  showToast("Tool call cancelled.");
};

app.onhostcontextchanged = (ctx) => {
  applyContext(ctx);
};

async function init(): Promise<void> {
  try {
    await app.connect();
    state.connected = true;
    applyContext(app.getHostContext());
    syncCapabilities();

    // If no tool result arrived immediately (e.g. direct launch), load active tab
    setTimeout(() => {
      if (!state.loadedTabs[state.activeTab]) {
        void loadTab(state.activeTab);
      }
    }, 150);
  } catch (err) {
    // Graceful standalone preview fallback if opened outside an MCP host
    syncCapabilities();
    console.warn("RT Lab Workbench MCP connect failed:", err);
  }
}

void init();
