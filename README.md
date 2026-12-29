<p align="center">
  <img src="assets/brand/mark-color.svg" width="84" alt="Houdini Agent">
</p>

<h1 align="center">Houdini Agent</h1>

<p align="center"><b>An AI agent that works inside SideFX Houdini, Unreal Engine, Unity and Blender.</b><br>Describe the scene you want. It builds the node network, writes the VEX, renders, looks at the result and fixes what is off.</p>

<p align="center">
  <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/Kazama-Suichiku/Houdini-Agent?color=E85D3A&label=release"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases"><img alt="downloads" src="https://img.shields.io/github/downloads/Kazama-Suichiku/Houdini-Agent/total?color=E85D3A"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/stargazers"><img alt="stars" src="https://img.shields.io/github/stars/Kazama-Suichiku/Houdini-Agent?style=flat&color=E85D3A"></a> <img alt="Houdini 19.5+" src="https://img.shields.io/badge/Houdini-19.5%2B-FF4713"> <img alt="Unreal Engine 5.5+" src="https://img.shields.io/badge/Unreal_Engine-5.5%2B-313131"> <img alt="Unity 2022.3+" src="https://img.shields.io/badge/Unity-2022.3%2B-222C37"> <img alt="Blender 4.2+" src="https://img.shields.io/badge/Blender-4.2%2B-F5792A"> <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4"> <img alt="MIT" src="https://img.shields.io/badge/license-MIT-555">
</p>

<p align="center"><a href="https://houdini-agent.com"><b>Website</b></a> · <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest"><b>Download</b></a> · <a href="https://houdini-agent.com/community/"><b>Community</b></a> · <a href="#quick-start"><b>Quick start</b></a> · <a href="README_CN.md"><b>中文</b></a></p>

<p align="center">
  <img src="docs/readme/build.en.webp" width="920" alt="Houdini Agent building a valley scene">
  <br><sub>One request, a four-stage valley scene: terrain, roads, village, water, power lines and forest, built and checked in a live Houdini session.</sub>
</p>

## See it work

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/plan.en.webp" alt="Plan first">
      <p><b>Plan first</b><br>Plan mode asks what it needs to know, drafts phases and steps, and runs them once you confirm.</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/meshy.en.webp" alt="Generate 3D assets">
      <p><b>Generate 3D assets</b><br>Concept image, image to 3D, retexture, rig and animate with Meshy, then import into the scene.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top" colspan="2">
      <img src="docs/readme/network.en.webp" alt="A network you can read">
      <p><b>A network you can read</b><br>Every stage is named, grouped and split into layers you can inspect one at a time.</p>
    </td>
  </tr>
</table>

<p align="center"><img src="docs/readme/cam_overview.jpg" width="24%" alt=""> <img src="docs/readme/cam_falls.jpg" width="24%" alt=""> <img src="docs/readme/cam_village.jpg" width="24%" alt=""> <img src="docs/readme/cam_power.jpg" width="24%" alt=""><br><sub>Rendered from the scene in the demo above</sub></p>

## Why Houdini Agent

<table>
  <tr>
    <td width="33%" valign="top"><b>Real node networks</b><br>Creates, wires and edits nodes, writes VEX and Python, saves HDAs. Every change can be kept or undone.</td>
    <td width="33%" valign="top"><b>Unreal, Unity and Blender too</b><br>Works in the running editor: levels, materials, Blueprints and C# scripts, Geometry Nodes, animation, game UI.</td>
    <td width="33%" valign="top"><b>Checks its own work</b><br>Captures the viewport, reads errors and cook times, and fixes problems before it reports back.</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><b>Scene panels</b><br>Plain-language sliders and presets bound to Houdini or Unreal parameters, so anyone can steer the result.</td>
    <td width="33%" valign="top"><b>80+ built-in skills</b><br>38 for Houdini, checked against Houdini 21: terrain, FLIP, RBD, Karma, USD and more. The rest cover Unreal, Unity, Blender and Meshy.</td>
    <td width="33%" valign="top"><b>Bring your own model</b><br>Claude, GPT, Gemini, DeepSeek and more, by API key or by signing in to a subscription.</td>
  </tr>
</table>

## How it works

<p align="center"><img src="docs/readme/how-it-works.en.svg" width="860" alt="How Houdini Agent works"></p>

## Quick start

**Requirements:** Windows 10/11 x64, and any of the apps you want the agent to work in:

| App | Version | How it connects |
|-----|---------|-----------------|
| Houdini | 19.5 or newer | A small package is added to each Houdini version found |
| Unreal Engine | 5.5 or newer | Loaded when the agent opens the editor, or connects to a running one |
| Unity | 2022.3 LTS or newer | An editor-only package is added to the project |
| Blender | 4.2 LTS or newer | A startup script is added to each Blender version found |

1. Download `HoudiniAgent-Setup-<version>.exe` from the [website](https://houdini-agent.com) or [Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest) and run it. It installs per user, without admin rights.
2. On first launch, check the apps you work in. Then open one yourself, or ask the agent to open a project. It connects automatically; restart Houdini or Blender once if it was already open.
3. In **Settings › Models & providers**, add an API key or sign in to a ChatGPT, Claude or Google subscription.
4. Describe what you want in the chat.

The app updates itself in the background and asks you to relaunch when a new version is ready.

## More than a chat window

- **Three modes** — *Agent* changes the scene; *Ask* only reads; *Plan* asks questions, drafts a plan you can edit, then runs it step by step.
- **Safe by default** — scene changes are grouped into undo steps with Keep / Undo, checkpoints let you roll back a whole task, and an optional confirm mode asks before every change. Dangerous Python and shell commands are refused.
- **Works on real scenes** — reads and edits node code like a file, renders ROPs in the background, follows several Houdini sessions, plays exported videos and image sequences in the chat, and stops instantly when you press Esc.
- **Models** — DeepSeek, OpenAI, OpenRouter, ChatGPT / Claude / Google subscriptions, or any OpenAI- or Anthropic-compatible endpoint.
- **From one app to the next** — moves models between Houdini, Blender, Unreal and Unity with axes, units and scale converted.
- **Plugins** — install skill packs and connectors such as GitHub, Notion, Figma or ComfyUI from a catalog of over 1,000, or search the official MCP Registry.
- **Scheduled tasks** — run a prompt every few minutes, daily or once at a set time while the app is open.
- **Extensible without code** — Agent Skills (`SKILL.md`), `HOUDINI_AGENT.md` instruction files, file-based memory, `hooks.json` command hooks and external MCP servers.
- **Community** — ask questions, share tutorials and publish what you built, in the app or at [houdini-agent.com/community](https://houdini-agent.com/community/).

## Command line

`hagent` runs the same agent from a terminal and shares sessions, sign-in and skills with the app. It ships with the Windows installer. To install only the command line, on Windows or Linux x64:

```bash
curl -fsSL https://houdini-agent.com/install.sh | sh      # Linux
irm https://houdini-agent.com/install.ps1 | iex           # Windows PowerShell
npm install -g houdini-agent                              # either, with Node.js 18+
```

```bash
hagent                                      # interactive
hagent -p "List the nodes under /obj" --mode Ask
hagent py "print(hou.hipFile.name())"       # talk to Houdini directly, no AI
hagent update                               # update to the latest version
```

### Use it from Claude Code, Codex and other agents

`hagent mcp` gives another agent the same skills and tools Houdini Agent uses itself. The agent keeps its own model, so you don't need to set one up here. Add it once:

```bash
claude mcp add --scope user hagent -- hagent mcp     # Claude Code
codex mcp add hagent -- hagent mcp                   # Codex
```

Then ask as usual, for example "use hagent to build a terrain in my open Houdini scene". It covers:

- the 80+ skills;
- Houdini, Unreal Engine, Unity and Blender: 150+ tools for scenes, nodes, code, materials, rendering and viewport screenshots;
- Meshy 3D and image generation, retexturing, remeshing, rigging and the asset library;
- scene checkpoints and rollback, background jobs, subagents, memory, and the connectors you installed in Houdini Agent.

To offer fewer tools, add `--app`, for example `hagent mcp --app houdini`. In scripts, use the same tools without MCP:

```bash
hagent instances                            # which Houdini, Unreal, Unity and Blender are connected
hagent skill terrain-heightfield            # read a skill; `hagent skills` lists them
hagent tools --app unreal                   # list tools; `hagent tools create_node` shows one tool's parameters
hagent tool ue_status                       # call a tool; prints JSON, screenshots are saved to files
```

The apps need to be connected already: install the desktop app and open it once. The other agent's own permission prompts apply; Houdini Agent doesn't ask again. More in [Call tools directly without the AI](https://houdini-agent.com/help/en/cli/cli-direct/).

## Documentation

- [Help center](https://houdini-agent.com/help/en/) — setup, every feature, troubleshooting, CLI reference
- [Release notes](https://houdini-agent.com/help/en/release-notes/)

<details>
<summary>Building from source</summary>

```bash
python launcher.py                          # run the app from source
cd houdini_agent/ui_web && npm install && npm run build   # build the web UI once (npm run dev for a mock UI in the browser)
pytest                                      # tests
./build_installer.ps1                       # installer and CLI packages
```

</details>

## Star history

<a href="https://star-history.com/#Kazama-Suichiku/Houdini-Agent&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date&theme=dark">
    <img alt="Star history" src="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date" width="640">
  </picture>
</a>

## License

MIT · made by KazamaSuichiku
