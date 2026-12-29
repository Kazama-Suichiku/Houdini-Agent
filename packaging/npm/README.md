# houdini-agent

The command-line version of [Houdini Agent](https://houdini-agent.com), the AI agent for SideFX Houdini. Talk to the agent from a terminal or script batch jobs against your scene. Sessions, sign-in, models and Skills are shared with the desktop app.

```bash
npm install -g houdini-agent     # or: bun add -g houdini-agent / pnpm add -g houdini-agent
hagent --version
hagent                           # interactive
hagent -p "List the nodes under /obj" --mode Ask
```

Claude Code, Codex and other agents can use its skills and tools for Houdini, Unreal Engine, Unity and Blender with their own model: `claude mcp add --scope user hagent -- hagent mcp` or `codex mcp add hagent -- hagent mcp`. See [Call tools directly without the AI](https://houdini-agent.com/help/en/cli/cli-direct/).

Windows x64 and Linux x64 (glibc 2.28+). The package itself is a small launcher: on install (or on first run, if install scripts are disabled) it downloads the self-contained `hagent` build for this version from houdini-agent.com, verifies its SHA-256 and caches it in `%LOCALAPPDATA%\hagent\npm` or `~/.cache/hagent/npm`.

- Documentation: https://houdini-agent.com/help/cli/
- Other ways to install: https://houdini-agent.com/downloads/#cli

Environment variables: `HAGENT_DOWNLOAD_BASE` (download mirror), `HAGENT_NPM_CACHE` (cache folder), `HAGENT_SKIP_DOWNLOAD=1` (skip the download during install).
