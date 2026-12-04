#!/usr/bin/env node
// Houdini Agent CLI launcher for npm / bun / pnpm.
// The npm package only carries this script. The real hagent (a self-contained build with its own
// Python) is downloaded once per version from houdini-agent.com, checked against its SHA-256 and
// kept in a per-user cache; every run after that starts it directly.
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
  WIN && process.arch === "x64" ? { pkg: `HoudiniAgent-CLI-${VERSION}-win64.zip`, top: "hagent", exe: "hagent.exe" }
  : process.platform === "linux" && process.arch === "x64" ? { pkg: `HoudiniAgent-CLI-${VERSION}-linux-x64.tar.gz`, top: "HoudiniAgent-CLI", exe: "hagent" }
  : null;

function cacheRoot() {
  if (process.env.HAGENT_NPM_CACHE) return process.env.HAGENT_NPM_CACHE;
  if (WIN) return path.join(process.env.LOCALAPPDATA || path.join(os.homedir(), "AppData", "Local"), "hagent", "npm");
  return path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), ".cache"), "hagent", "npm");
}

const ROOT = cacheRoot();
const DIR = path.join(ROOT, VERSION);
const EXE = TARGET && path.join(DIR, TARGET.exe);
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

async function install() {
  if (!TARGET) throw new Error(`hagent supports Windows x64 and Linux x64 only (this is ${process.platform} ${process.arch})`);
  if (fs.existsSync(READY)) return;
  fs.mkdirSync(ROOT, { recursive: true });
  const work = fs.mkdtempSync(path.join(ROOT, ".tmp-"));
  try {
    const archive = path.join(work, TARGET.pkg);
    log(`hagent ${VERSION}: downloading ${TARGET.pkg} (once per version) ...`);
    const got = await download(`${BASE}/${TARGET.pkg}`, archive);
    const want = ((await fetchText(`${BASE}/${TARGET.pkg}.sha256`)).match(/^[0-9a-fA-F]{64}/) || [""])[0].toLowerCase();
    if (!want) throw new Error("the published .sha256 file is malformed");
    if (want !== got) throw new Error(`checksum mismatch (expected ${want}, got ${got})`);
    const x = path.join(work, "x");
    fs.mkdirSync(x);
    extract(archive, x);
    const src = path.join(x, TARGET.top);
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
    // Drop builds of other versions left by earlier upgrades.
    for (const name of fs.readdirSync(ROOT)) {
      if (name === VERSION || name.startsWith(".tmp-")) continue;
      try { rmrf(path.join(ROOT, name)); } catch (e) { /* still running (Windows locks it); removed next upgrade */ }
    }
  } finally {
    rmrf(work);
  }
}

function run(args) {
  const child = spawn(EXE, args, { stdio: "inherit", windowsHide: false });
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
    if (process.env.HAGENT_SKIP_DOWNLOAD) return;
    try { await install(); } catch (e) { log(`hagent: download skipped (${e.message}); it will be retried on first run.`); }
    return;
  }
  try {
    await install();
  } catch (e) {
    log(`hagent: ${e.message}`);
    log("Alternatives: https://houdini-agent.com/downloads/#cli");
    process.exit(1);
  }
  run(args);
}

main();
