<p align="center">
  <img src="assets/brand/mark-color.svg" width="84" alt="Houdini Agent">
</p>

<h1 align="center">Houdini Agent</h1>

<p align="center"><b>An AI agent that works inside SideFX Houdini — and Unreal Engine.</b><br>Describe the scene you want. It builds the node network, writes the VEX, renders, looks at the result and fixes what is off.</p>

<p align="center">
  <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest"><img alt="release" src="https://img.shields.io/github/v/release/Kazama-Suichiku/Houdini-Agent?color=E85D3A&label=release"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/releases"><img alt="downloads" src="https://img.shields.io/github/downloads/Kazama-Suichiku/Houdini-Agent/total?color=E85D3A"></a> <a href="https://github.com/Kazama-Suichiku/Houdini-Agent/stargazers"><img alt="stars" src="https://img.shields.io/github/stars/Kazama-Suichiku/Houdini-Agent?style=flat&color=E85D3A"></a> <img alt="Houdini 19.5+" src="https://img.shields.io/badge/Houdini-19.5%2B-FF4713"> <img alt="Unreal Engine 5.5+" src="https://img.shields.io/badge/Unreal_Engine-5.5%2B-313131"> <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4"> <img alt="MIT" src="https://img.shields.io/badge/license-MIT-555">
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
    <td width="33%" valign="top"><b>Unreal Engine plugin</b><br>Drives a running UE editor: landscapes, PCG, World Partition, Sequencer, Blueprints, Niagara.</td>
    <td width="33%" valign="top"><b>Checks its own work</b><br>Captures the viewport, reads errors and cook times, and fixes problems before it reports back.</td>
  </tr>
  <tr>
    <td width="33%" valign="top"><b>Scene panels</b><br>Plain-language sliders and presets bound to parameters, so non-Houdini users can steer the result.</td>
    <td width="33%" valign="top"><b>40+ built-in skills</b><br>Terrain, scattering, FLIP, RBD, Karma, USD and more, each checked against Houdini 21.</td>
    <td width="33%" valign="top"><b>Bring your own model</b><br>Claude, GPT, Gemini, DeepSeek and more, by API key or by signing in to a subscription.</td>
  </tr>
</table>

## How it works

<p align="center"><img src="docs/readme/how-it-works.en.svg" width="860" alt="How Houdini Agent works"></p>

## Quick start

**Requirements:** Windows 10/11 x64 · Houdini 19.5 or newer · Unreal Engine 5.5 or newer for the UE plugin (optional)

1. Download `HoudiniAgent-Setup-<version>.exe` from the [website](https://houdini-agent.com) or [Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest) and run it. It installs per user, without admin rights.
2. Start Houdini, or pick a version in the app to launch. The app installs a small package into each Houdini version it finds and connects automatically. Several sessions can be connected at once.
3. In **Settings › Model & Provider**, add an API key or sign in to a ChatGPT, Claude or Google subscription.
4. Describe what you want in the chat.

The app updates itself in the background and asks you to relaunch when a new version is ready.

## More than a chat window

- **Three modes** — *Agent* changes the scene; *Ask* only reads; *Plan* asks questions, drafts a plan you can edit, then runs it step by step.
- **Safe by default** — scene changes are grouped into undo steps with Keep / Undo, checkpoints let you roll back a whole task, and an optional confirm mode asks before every change. Dangerous Python and shell commands are refused.
- **Works on real scenes** — reads and edits node code like a file, renders ROPs in the background, follows several Houdini sessions, and stops instantly when you press Esc.
- **Models** — DeepSeek, OpenAI, OpenRouter, ChatGPT / Claude / Google subscriptions, or any OpenAI- or Anthropic-compatible endpoint.
- **Extensible without code** — Agent Skills (`SKILL.md`), `HOUDINI_AGENT.md` instruction files, file-based memory, `hooks.json` command hooks and external MCP servers.
- **Community** — publish what you built, with a page, images and project files, to [houdini-agent.com/community](https://houdini-agent.com/community/).

## Command line

`hagent` runs the same agent from a terminal and shares sessions, sign-in and skills with the app. It ships with the Windows installer; a [Linux build](https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz) is also available.

```bash
hagent                                      # interactive
hagent -p "List the nodes under /obj" --mode Ask
hagent py "print(hou.hipFile.name())"       # talk to Houdini directly, no AI
```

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
