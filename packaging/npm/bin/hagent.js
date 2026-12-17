#!/usr/bin/env node
// Houdini Agent CLI launcher for npm / bun / pnpm.
// The npm package only carries this script. The real hagent (a self-contained build with its own
// Python) is downloaded from houdini-agent.com, checked against its SHA-256 and kept in a per-user
// cache; every run after that starts it directly.
// The newest ready build in the cache wins, so `hagent update` can install a newer version there
// without a new npm release. When a version's runtime matches a build already in the cache, only the
// small patch (HoudiniAgent-CLI-Patch-<version>-<platform>) is downloaded and applied to a copy of it.
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const { spawn, spawnSync } = require("child_process");

const VERSION = require("../package.json").version;
const BASE = (process.env.HAGENT_DOWNLOAD_BASE || "https://houdini-agent.com/download").replace(/\/+$/, "");
const WIN = process.platform === "win32";

const TARGET =
  WIN && process.arch === "x64" ? { plat: "win64", pkg: `HoudiniAgent-CLI-${VERSION}-win64.zip`, top: "hagent", exe: "hagent.exe" }
  : process.platform === "linux" && process.arch === "x64" ? { plat: "linux-x64", pkg: `HoudiniAgent-CLI-${VERSION}-linux-x64.tar.gz`, top: "HoudiniAgent-CLI", exe: "hagent" }
  : null;

function cacheRoot() {
  if (process.env.HAGENT_NPM_CACHE) return process.env.HAGENT_NPM_CACHE;
  if (WIN) return path.join(process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local"), "hagent", "npm");
  return path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "hagent", "npm");
}

const ROOT = cacheRoot();
const DIR = path.join(ROOT, VERSION);
const READY = path.join(DIR, ".hagent-ready");

function log(msg) { process.stderr.write(msg + "\n"); }

function fmtMB(n) { return (n / 1048576).toFixed(1) + " MB"; }

async function download(url, file) {
  const res = await fetch(url, { redirect: "follow" });
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  const total = Number(res.headers.get("content-length")) || 0;
  const hash = crypto.createHash("sha256");
  const out = fs.createWriteStream(file);
  const tty = process.stderr.isTTY;
  let got = 0, last = 0;
  try {
    for await (const chunk of res.body) {
      hash.update(chunk);
      got += chunk.length;
      if (!out.write(chunk)) await new Promise((r) => out.once("drain", r));
      const now = Date.now();
      if (tty && now - last > 200) {
        last = now;
        process.stderr.write(`\r  ${fmtMB(got)}${total ? " / " + fmtMB(total) + " (" + Math.floor((got / total) * 100) + "%)" : ""}   `);
      }
    }
  } finally {
    await new Promise((r) => out.end(r));
  }
  if (tty) process.stderr.write(`\r  ${fmtMB(got)}${" ".repeat(24)}\n`);
  return hash.digest("hex");
}

async function fetchText(url) {
  const res = await fetch(url, { redirect: "follow" });
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  return Buffer.from(await res.arrayBuffer()).toString("utf8");
}

function extract(archive, into) {
  // Windows: use the system bsdtar (it reads .zip); a Git-for-Windows tar earlier on PATH cannot.
  const tar = WIN ? path.join(process.env.SystemRoot || "C:\\Windows", "System32", "tar.exe") : "tar";
  const r = spawnSync(tar, ["-xf", archive, "-C", into], { stdio: ["ignore", "ignore", "pipe"] });
  if (r.error) throw new Error(`cannot run ${tar}: ${r.error.message}`);
  if (r.status !== 0) throw new Error(`extracting failed: ${String(r.stderr || "").trim()}`);
}

function rmrf(p) { fs.rmSync(p, { recursive: true, force: true }); }

function parseVer(v) { return /^\d+(\.\d+)*$/.test(v) ? v.split(".").map(Number) : null; }
function cmpVer(a, b) {
  const x = parseVer(a), y = parseVer(b);
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] || 0) - (y[i] || 0);
    if (d) return d;
  }
  return 0;
}

// Ready builds in the cache, newest first.
function readyBuilds() {
  let names = [];
  try { names = fs.readdirSync(ROOT); } catch (e) { return []; }
  return names.filter((n) => parseVer(n) && fs.existsSync(path.join(ROOT, n, ".hagent-ready")))
    .sort((a, b) => cmpVer(b, a));
}

function readTrim(p) { try { return fs.readFileSync(p, "utf8").trim(); } catch (e) { return ""; } }

// Patch path: copy a cached build with the same runtime and swap in the new app layer. Returns the
// prepared folder, or null when no cached build matches or anything goes wrong (then the full package is used).
async function patchFrom(work) {
  let info;
  try { info = JSON.parse(await fetchText(`${BASE}/HoudiniAgent-CLI-${VERSION}-${TARGET.plat}.json`)); } catch (e) { return null; }
  const p = info && info.patch;
  if (!p || info.version !== VERSION || !info.runtime_hash || !Array.isArray(info.items) || !/^[0-9a-f]{64}$/.test(p.sha256 || "")) return null;
  const items = info.items.map(String);
  if (items.some((i) => i.startsWith("/") || i.split("/").includes(".."))) return null;
  const base = readyBuilds().find((n) => readTrim(path.join(ROOT, n, "_internal", "RUNTIME_HASH")) === info.runtime_hash);
  if (!base) return null;
  try {
    log(`hagent ${VERSION}: downloading the update patch (${fmtMB(p.size || 0)}) ...`);
    const archive = path.join(work, path.basename(p.name));
    const got = await download(`${BASE}/${path.basename(p.name)}`, archive);
    if (got !== p.sha256) throw new Error("patch checksum mismatch");
    const src = path.join(work, "pkg");
    fs.cpSync(path.join(ROOT, base), src, { recursive: true, filter: (f) => path.basename(f) !== ".hagent-ready" });
    const px = path.join(work, "p");
    fs.mkdirSync(px);
    extract(archive, px);
    for (const it of items) {
      const dst = path.join(src, ...it.split("/"));
      rmrf(dst);
      const from = path.join(px, ...it.split("/"));
      if (fs.existsSync(from)) {
        fs.mkdirSync(path.dirname(dst), { recursive: true });
        fs.renameSync(from, dst);
      }
    }
    if (readTrim(path.join(src, "_internal", "VERSION")) !== VERSION) throw new Error("patched build reports another version");
    return src;
  } catch (e) {
    log(`hagent ${VERSION}: patch not used (${e.message}); downloading the full package instead.`);
    rmrf(path.join(work, "pkg"));
    return null;
  }
}

async function install() {
  if (!TARGET) throw new Error(`hagent supports Windows x64 and Linux x64 only (this is ${process.platform} ${process.arch})`);
  if (fs.existsSync(READY)) return;
  fs.mkdirSync(ROOT, { recursive: true });
  const work = fs.mkdtempSync(path.join(ROOT, ".tmp-"));
  try {
    let src = await patchFrom(work);
    if (!src) {
      const archive = path.join(work, TARGET.pkg);
      log(`hagent ${VERSION}: downloading ${TARGET.pkg} ...`);
      const got = await download(`${BASE}/${TARGET.pkg}`, archive);
      const want = ((await fetchText(`${BASE}/${TARGET.pkg}.sha256`)).match(/^[0-9a-fA-F]{64}/) || [""])[0].toLowerCase();
      if (!want) throw new Error("the published .sha256 file is malformed");
      if (want !== got) throw new Error(`checksum mismatch (expected ${want}, got ${got})`);
      const x = path.join(work, "x");
      fs.mkdirSync(x);
      extract(archive, x);
      src = path.join(x, TARGET.top);
    }
    if (!fs.existsSync(path.join(src, TARGET.exe))) throw new Error("unexpected package layout");
    fs.writeFileSync(path.join(src, ".hagent-ready"), VERSION + "\n");
    try {
      fs.renameSync(src, DIR);
    } catch (e) {
      // Another hagent process finished first, or a half-finished copy is in the way.
      if (fs.existsSync(READY)) return;
      rmrf(DIR);
      fs.renameSync(src, DIR);
    }
    log(`hagent ${VERSION}: installed to ${DIR}`);
  } finally {
    rmrf(work);
  }
}

// The build to start: the newest ready one in the cache, never older than this npm package.
function chooseBuild() {
  const best = readyBuilds()[0];
  return best && cmpVer(best, VERSION) >= 0 ? best : VERSION;
}

// Drop builds older than the one in use (a running one stays locked on Windows; removed next time).
function cleanup(keep) {
  let names = [];
  try { names = fs.readdirSync(ROOT); } catch (e) { return; }
  for (const name of names) {
    if (name === keep) continue;
    const old = parseVer(name) && cmpVer(name, keep) < 0;
    const stale = name.startsWith(".tmp-") && Date.now() - fs.statSync(path.join(ROOT, name)).mtimeMs > 86400000;
    if (old || stale) { try { rmrf(path.join(ROOT, name)); } catch (e) { /* in use */ } }
  }
}

function run(ver, args) {
  const EXE = path.join(ROOT, ver, TARGET.exe);
  // HAGENT_LAUNCHER=2 tells `hagent update` it may install newer builds into this cache itself.
  const child = spawn(EXE, args, { stdio: "inherit", windowsHide: false, env: { ...process.env, HAGENT_LAUNCHER: "2" } });
  // Ctrl+C reaches the child directly (same console / process group); stay alive to report its exit.
  for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) {
    process.on(sig, () => { if (sig !== "SIGINT") child.kill(sig); });
  }
  child.on("error", (e) => { log(`hagent: cannot start ${EXE}: ${e.message}`); process.exit(1); });
  child.on("exit", (code, signal) => {
    if (signal) {
      process.removeAllListeners(signal);
      process.kill(process.pid, signal);
    } else {
      process.exit(code == null ? 1 : code);
    }
  });
}

async function main() {
  const args = process.argv.slice(2);
  if (args[0] === "--npm-postinstall") {
    // Pre-download during `npm install`; never fail the install (the first run retries).
    if (process.env.HAGENT_SKIP_DOWNLOAD || chooseBuild() !== VERSION) return;
    try { await install(); } catch (e) { log(`hagent: download skipped (${e.message}); it will be retried on first run.`); }
    return;
  }
  let ver = chooseBuild();
  if (ver === VERSION) {
    try {
      await install();
    } catch (e) {
      log(`hagent: ${e.message}`);
      log("Alternatives: https://houdini-agent.com/downloads/#cli");
      process.exit(1);
    }
  }
  try { cleanup(ver); } catch (e) { /* best effort */ }
  run(ver, args);
}

main();
