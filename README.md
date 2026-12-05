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

```mermaid
flowchart LR
  U["You"] -->|"describe the task"| A["Houdini Agent<br/>desktop app"]
  A <-->|"tool calls"| M["AI model<br/>Claude · GPT · Gemini · DeepSeek"]
  A <-->|"local bridge"| H["Houdini 19.5+<br/>one or more sessions"]
  A <-->|"plugin"| E["Unreal Editor 5.5+"]
  A -->|"assets"| Y["Meshy AI"]
```

## Overview

An AI agent for SideFX Houdini — and, through plugins, for other 3D software, starting with **Unreal Engine**. Houdini Agent is a standalone desktop app (Qt shell + a web front end in QtWebEngine, laid out like the Claude desktop app) that connects to one or more running Houdini sessions over a local TCP **bridge** and works on the scene through an autonomous tool-calling loop: it reads and builds node networks, writes VEX wrangles, runs Python and shell commands, renders ROPs in the background, reads and edits files, searches the web and the bundled Houdini docs, plans complex tasks, delegates research to subagents, generates and imports 3D assets with **Meshy AI**, and remembers user preferences across sessions.

It is extensible without touching the code: Agent Skills (`SKILL.md` folders), instruction files (`HOUDINI_AGENT.md`), file-based memory, `hooks.json` command hooks and external MCP servers.

## What's New in 3.0

3.0 is the largest release since the standalone app. Highlights:

- **Unreal Engine** — the first plugin: the agent drives a running Unreal Editor the way it drives Houdini (actors, assets, levels, import, screenshots, Python in the editor with undo). 13 UE skills cover landscapes, PCG, World Partition, Geometry Script, lighting, Sequencer, Blueprints, animation and Niagara; every recipe is checked in a real UE 5.5 and 5.7 editor. A small C++ helper plugin, loaded only into the editor the agent opens, adds what UE's Python cannot do: landscapes and paint layers, landscape splines, Level Instances, Blueprint graph nodes, Animation Blueprint state machines, Niagara emitters and modules, frame stats. See [Unreal Engine](#unreal-engine-plugin-unreal).
- **Plugins** — other software connects through plugins (`houdini_agent/plugins/<id>/`) with their own tools and skills, switched on and off in Settings › Plugins; their tools load only when needed.
- **New interface** — a web front end laid out like the Claude desktop app replaces the QML UI: thinking and tool calls in one collapsible timeline per reply, messages sent while the agent works (read at its next step, or queued), instant Stop, a context breakdown like Claude Code's `/context`, compaction shown as a status row in the conversation, background updates with *Relaunch to update*.
- **Agent core aligned with Claude Code** — context compaction rebuilt to keep the prompt cache (the summary covers the current turn, so long tasks keep going); file, shell and background-job tools; read-only and general subagents; deferred tools through `tool_search`; web search through a Claude plan; effort levels instead of a Think switch; truncation recovery and end-of-turn checks; one permission rule table for Python and shell; `hooks.json`; external MCP servers.
- **Memory & instructions** — `HOUDINI_AGENT.md` instruction files and file-based auto memory replace the old database memory.
- **Skills** — rebuilt on the Agent Skills standard (`SKILL.md` folders): 40 built-in skills, 12 of them new, with every node, parameter, HOM and VEX name checked against Houdini 21.
- **Working with Houdini** — node code is read and edited like a file (`read_node_code` / `edit_node_code`); each `execute_python` call is one undo step and is rolled back when it fails; Stop really interrupts Houdini (running Python, TOP cooks); long cooks show as busy, not disconnected; automatic scene checkpoints before changes; a per-.hip task ledger keeps long tasks on track; ROPs render in a background hython process.
- **Meshy** — 14 tools driven by the agent (concept images, image / multi-view to 3D, retexture, remesh, rig, preset animations, import / export); images from Meshy or from a ChatGPT plan's GPT Image models.
- **Removed** — the QML UI, the rules module, the template library, the Python plugin / hook system with per-tool switches, the embedded panel inside Houdini, the database memory and the Think switch.

## Core Features

### Agent Loop & Modes

The model receives a request, calls tools, inspects the results and keeps iterating until the task is done. The mode selector in the composer offers:

- **Agent** — the full tool set: create, modify, connect and delete nodes, set parameters, run Python/shell, write files, render, generate and import assets, save the scene.
- **Ask** — read-only. The model only receives read-only tools (scene inspection, docs, web, file reading, skills, memory search, read-only subagents) and runs at most 15 iterations.
- **Plan** — a planning pass with read-only tools plus `ask_question` (clarifying questions with options) and `create_plan` (phases, steps, dependencies, risks and a DAG diagram). The plan appears as a card that can be edited, revised by instruction, confirmed or rejected; once confirmed, execution runs with the full tool set plus `update_plan_step`, which drives the step states live.

```
User request → model → tool calls → results → more tool calls → … → final reply
```

- **Streaming** — thinking and answer text stream in real time; all thinking steps of one reply are grouped in a single collapsible card.
- **Thinking & effort** — models think natively and their reasoning always shows in the reply's process group. Next to the model name the picker shows the **effort** ("model · Medium"): subscription models, and Claude models called over the Anthropic protocol (adaptive thinking with `output_config.effort` — Low / Medium / High / Extra high / Max, as each model supports; Opus 5.5 and Haiku 5.5 default to Medium, others to High). Higher effort thinks more thoroughly but is slower and uses more of your limits.
- **Messages while running** — `Enter` sends a message the agent reads at its next step: it waits at the end of the transcript (take it back, or press Stop / `Esc` once to pull it back into the composer) and then stays where it was read. `Ctrl+Enter` queues it in a tray above the composer (reorder, edit, send now, remove); queued messages are sent one by one after the turn and are kept, not sent, when you stop.
- **Finishing the turn** — when a reply is cut off by the output token limit, the turn continues with a message telling the model where the cut fell; a tool call cut mid-arguments is dropped, never run (up to 3 recoveries). When the model ends a turn while plan steps or todos are still open, or with a reply that only announces its next step without acting or asking, it is reminded to continue or to ask the user (at most 2 reminders per turn). `Stop` hooks in `hooks.json` can also keep the turn going.
- **Stop** — the Stop button or `Esc` (anywhere in the window) stops at once, even while the model is still thinking or a tool is running. What the model already wrote stays; a tool that was running is marked *Stopped* (it may have taken effect in part, since Houdini finishes the call on its own), pending confirmations show *Stopped, not run*, and the reply ends with "You stopped the response". The model is told it was interrupted, in Claude Code's wording, so the next message continues from there instead of resuming the old plan.
- **Todo lists** (`add_todo` / `update_todo`) rendered live in the reply.
- **Message actions** — copy as Markdown, edit & resend, regenerate, continue, rate, fork from any message, and rewind to a message (optionally undoing the scene changes made after it).
- **Multiple sessions** — a sidebar with search, pinning, rename, fork, export and delete; sessions are saved to disk and restored at startup.

### Supported AI Providers

| Provider | Models (bundled list) | Notes |
|----------|-----------------------|-------|
| **DeepSeek** | `deepseek-v4-flash`, `deepseek-v4-pro`, `deepseek-v4-flash-vision-exp` | Key: `DEEPSEEK_API_KEY` |
| **OpenAI** | `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`, `gpt-5.5` | Key: `OPENAI_API_KEY` |
| **OpenRouter** | 16 curated models: Claude Opus/Sonnet/Haiku 5.5, Fable 5.1, Opus 5, GPT-6.1 Sol, GPT-6 Astra/Luna, GPT-5.6 Sol, Gemini 4 Argon, Gemini 3.8 Flash, DeepSeek V4.1 Flash / V4 Pro, Grok 4.7, Kimi K3, MiniMax M3 | Key: `OPENROUTER_API_KEY` |
| **ChatGPT subscription** | GPT-6.2 / 6.1 / 6 / 5.6 / 5.5 family (Codex) | Sign in with your ChatGPT account; no API key |
| **Claude subscription** | Claude Opus / Fable / Sonnet / Haiku family | Sign in with a Claude account. Anthropic does not allow third-party products to use Claude subscriptions; the app shows this warning and the account may be refused or limited |
| **Google Antigravity** | Gemini 4 / 3.8 / 3 models and Claude models | Sign in with a Google account |
| **Custom** | Any | Any number of custom providers, each with a base URL, API key, OpenAI-compatible or Anthropic Messages protocol, and its own model list (context size and vision flag per model). The Duojie relay (Claude / GPT / Grok through one key) ships as a pre-added custom provider you can edit or delete |

- **Subscriptions** run through a local [CLIProxyAPI](https://github.com/router-for-me/CLIProxyAPI) process that the app downloads (sha256-verified), configures and manages under `%LOCALAPPDATA%\HoudiniAgent\cpa\`. It listens on `127.0.0.1` only, with a random client key; OAuth credentials stay on the machine.
- **Model catalog refresh** — OpenRouter, OpenAI and DeepSeek model lists are fetched from each provider's `/v1/models` (chat models only, cached for 6 hours, refreshed silently at startup when stale, or manually from Settings › Model & Provider). Subscription model lists are synced from the local proxy. Without network or key, the bundled list is used.
- API keys come from the environment variables above (each also accepts a `DCC_AI_` prefixed name) or from Settings › Model & Provider, which saves them to `config/houdini_ai.ini`.

### Vision & Images

- Attach images to a message with the `+` button, `Ctrl+V` or drag-and-drop; thumbnails appear in the chat.
- Images are sent only to vision-capable models; for other models the text is sent alone and a notice is shown (attached images stay available to Meshy image-to-image).
- `capture_viewport`, `capture_houdini_window` and `read_image` return images the model can look at; `capture_viewport` is withheld from non-vision models.

### Desktop UI

- **Layout** — collapsible session sidebar, chat column, header with model / instance switcher, scene context bar, and optional right-hand panels: an **Inspector** (Houdini instance, .hip, context usage, connectors, background tasks) and **Scene panels** (see below).
- **Scene panels** — the main way users control their scene, made for people who do not know Houdini: plain-language sliders, toggles, menus, colors, vectors and buttons bound to node / HDA parameters, grouped by purpose, with presets. A panel is stored in the .hip (user data on `/obj`), so it travels with the scene; the side bar shows the panels of the open .hip. Moving a control sets the parameter in Houdini (one undo step) and edits made in Houdini show up on the panel. A control whose node or parameter is gone turns grey with the reason; the rest keep working. The agent builds panels with the `scene-panel` skill whenever it sets up something adjustable, is told each turn which panels the scene has and which bindings are broken, keeps them in sync (`rename_node` rewrites bindings itself), and is reminded at the end of a turn when it changed nodes a panel covers without updating it.
- **Scene feedback** — tool calls render as compact rows; node operations show created / deleted / modified nodes with **Keep / Undo**, parameter changes show old → new values, and node paths in replies are clickable links that select the node in Houdini.
- **Confirm cards** — in confirm mode, gated tools show a card with **Allow once / Always allow this session / Deny**.
- **Command palette** (`Ctrl+K`) — fuzzy search over commands, sessions, models, projects and scene nodes.
- **Quick Window** (Windows) — `Ctrl+Shift+Space` opens a floating prompt bar over Houdini; the app also has a system-tray icon and desktop notifications.
- **Starters** — the empty chat offers a few Meshy and Houdini starter prompts that drop into the input.
- **Projects** — bind a project to a .hip folder with its own instructions; settings, projects and watch tasks can be exported/imported as a secret-free JSON bundle.
- **Watch tasks** — recurring prompt runs, Houdini connection checks or Meshy background-task checks, with desktop notifications.
- **Context popover** — used / limit tokens with a per-category breakdown, how much is left until auto-compact ("Auto-compacts soon" under 30K) and a "compact now" button. A compaction, automatic or manual, shows in the conversation as one status row: *Compacting…* → *Compacted session · saved N tokens*, or *Compaction failed* with what to do next.
- **Settings** — General (language, long-term memory, default image model), Appearance (four themes including a light "Day" theme, accent colors, font style, density, font size), Sessions (delete confirmation, confirm mode), Model & Provider, Skills, Memory, About (version, update check, automatic background updates).
- **Meshy library** — a side panel listing your Meshy generation history with thumbnails, one-click import into Houdini, and account / credit balance.
- **Bilingual** — Chinese / English UI (Settings › General). With the English UI the agent replies in English; otherwise it replies in the user's language.

## Tools

97 built-in tools, plus tools from external MCP servers. Rarely used tools (marked ◇ below — NetworkBox, layout readback, profiling, cross-instance tools, `find_nodes_by_param`, all Meshy tools and all external MCP tools) are **deferred**: the model sees only their names in the description of `tool_search` and loads the full definitions on demand (`select:a,b` or keyword search). In Ask / Plan, `tool_search` loads read-only tools only.

### Node Operations

| Tool | Description |
|------|-------------|
| `create_wrangle_node` | Create a Wrangle node with VEX code (attrib/point/primitive/volume/vertex; run-over class) |
| `create_node` | Create one node by type name, optionally with initial parameters |
| `create_nodes_batch` | Create several nodes and their connections in one call |
| `connect_nodes` | Connect two nodes (input index) |
| `delete_node` | Delete a node |
| `copy_node` | Copy a node into the same or another network |
| `set_node_parameter` | Set one parameter (on a bad name the error lists similar / available parameter names) |
| `batch_set_parameters` | Set the same parameter on several nodes |
| `set_display_flag` | Set display / render flags |
| `set_node_flags` | Set bypass / template / display / render / lock / selectable flags on one or more nodes |
| `rename_node` | Rename a node |
| `set_parm_expression` | Put an HScript or Python expression on a parameter |
| `set_keyframes` | Key a parameter (frame, value, optional slope) |
| `read_node_code` | Read a node's code (Wrangle VEX, Python SOP) verbatim with line numbers |
| `edit_node_code` | Exact string replacement in a node's code; requires reading it first, shows the original lines when `old_string` does not match, edits inside locked HDAs only with `allow_hda_edit` |
| `save_hip` | Save the current .hip (optionally to a new path) |
| `undo_redo` | Undo or redo |
| `save_as_hda` | Save a subnet (or a set of nodes collapsed into one) as an HDA |

### Query & Inspection

| Tool | Description |
|------|-------------|
| `get_network_structure` | Network topology; NetworkBoxes are folded into an overview, `box_name` drills into one |
| `get_node_parameters` | Node status, flags, errors, connections and every parameter (name, type, default, current value, menu items), paged |
| `get_geometry_info` | Point / vertex / primitive counts, bounding box, attributes, groups and sampled attribute values of a SOP output |
| `list_children` | List child nodes with flags (optionally recursive) |
| `read_selection` | Details of the currently selected nodes |
| `search_node_types` | Keyword search over node types |
| `find_nodes_by_param` ◇ | Find nodes by parameter value |
| `get_node_inputs` | Input-port meaning (210+ common nodes pre-cached) |
| `check_errors` | Cook errors and warnings |
| `verify_and_summarize` | Check for orphan / erroring nodes, connections and display flags, and summarize the network |
| `capture_viewport` | Viewport screenshot returned to the model (up to 1920×1080), optionally saved to a file |
| `capture_houdini_window` | Screenshot of the main window or a pane (network editor, parameter editor, scene viewer, render view) |

### Network Organization & Profiling

| Tool | Description |
|------|-------------|
| `layout_nodes` | Auto-layout (`auto` / `grid` / `columns`) |
| `get_node_positions` ◇ | Node positions |
| `collapse_into_subnet` | Collapse nodes from one network into a named subnet (wiring and display flag carry over) |
| `list_network_boxes` ◇ | List NetworkBoxes and their contents |
| `perf_start_profile` ◇ | Start a `hou.perfMon` profile, optionally force-cooking a node |
| `perf_stop_and_report` ◇ | Stop profiling and report cook time / memory per node |

### Code, Shell & Rendering

| Tool | Description |
|------|-------------|
| `execute_python` | Run Python with `hou` in Houdini; long output is paged. Each call is one undo group; a call that raises is rolled back and the error names the failing line |
| `execute_shell` | Run a shell command in the app process (not inside Houdini), with `$HFS/bin` on `PATH` and `HIP` / `HIPFILE` set; waits up to `timeout` (default 120 s, max 600 s) and then moves a still-running command to the background instead of killing it; `run_in_background` starts it there directly. Background jobs report back to the agent when they finish |
| `run_rop` | Render / write out a ROP or cache node in a separate hython process from a snapshot of the scene, so Houdini stays responsive; runs in the background by default |
| `get_background_job` | Status and output tail of background jobs |
| `stop_background_job` | Kill a background job and its process tree |

Background jobs notify the agent automatically when they finish.

### Files

| Tool | Description |
|------|-------------|
| `read_file` | Read a text file with line numbers (paged) |
| `read_image` | Look at a local image (EXR / HDR are converted to PNG) |
| `list_directory` | List a directory |
| `glob_files` | Find files by glob pattern, newest first |
| `grep_files` | Regex search in file contents |
| `write_file` | Create or overwrite a text file (an existing file must be read first) |
| `edit_file` | Exact string replacement; keeps the file's encoding and line endings |

Writes are refused for system folders, the Houdini install, the app install and binary scene files (`.hip`, `.hda`, …).

### Web & Documentation

| Tool | Description |
|------|-------------|
| `web_search` | Web search. When signed in to a Claude plan, a separate small Haiku request runs Anthropic's server-side search through the plan and returns a cited summary plus sources (counts against the plan); otherwise, or if that fails, scrapes Brave, then DuckDuckGo. Cached for 5 minutes |
| `fetch_webpage` | Fetch a page's main text, paged by line |
| `search_local_doc` | Search node / VEX / HOM docs and the knowledge bases by name or English description, ranked by relevance (APEX nodes only when asked for) |
| `get_houdini_node_doc` | Node help (local help server → SideFX online docs → node type info), paged |

### Skills, Subagents & Memory

| Tool | Description |
|------|-------------|
| `run_skill` | Load a skill's instructions, or one of its reference files |
| `list_skills` | List skills with descriptions and resources |
| `create_skill` / `update_skill` | Save a reusable workflow as a user skill / update a user skill |
| `run_subagent` | Delegate a self-contained task to a subagent and get back only its report (optionally in the background) |
| `save_memory` / `forget_memory` / `search_memory` | Create/update, delete and search memory files |

### Scene Checkpoints

| Tool | Description |
|------|-------------|
| `list_checkpoints` | Automatic scene snapshots of the current .hip |
| `restore_checkpoint` | Roll the scene back to a checkpoint (the current state is saved first) |

Before the first scene-changing tool of each turn, the app saves a full snapshot of the scene without changing the file name you are working on; the last 20 per scene are kept. A restored scene is not saved to disk until you save it.

### Scheduled Tasks

| Tool | Description |
|------|-------------|
| `schedule_task` | Send a prompt to the agent every N minutes (≥ 5), daily at a time, or once |
| `list_scheduled_tasks` / `cancel_scheduled_task` | List / remove scheduled tasks |

Scheduled tasks run while the app is open; a run missed while it was closed fires once at the next start.

### Houdini Connection & Multiple Instances (standalone app)

| Tool | Description |
|------|-------------|
| `check_houdini_connection` | Diagnose the bridge (processes, ports, package install, logs) with repair advice |
| `repair_houdini_connection` | `reconnect`, `reinstall_package`, or `launch_houdini` and wait for the bridge |
| `list_houdini_instances` | All running Houdini instances on the bridge (port, PID, version, .hip, current network) |
| `switch_houdini_instance` | Change the instance that scene tools target |
| `run_in_houdini_instance` ◇ | Run one scene tool on a specific instance |
| `transfer_nodes_between_instances` ◇ | Copy nodes between two instances, also across Houdini versions |
| `close_houdini_instance` ◇ | Close an instance, saving first by default |

### Scene Panels

| Tool | Description |
|------|-------------|
| `list_scene_panels` | Panels of the open .hip with control counts and broken bindings |
| `get_scene_panel` | A panel's definition plus each control's binding status, type, range and current value |
| `save_scene_panel` | Create or replace a panel; refused when any control's node or parameter does not exist |
| `delete_scene_panel` | Delete a panel |

### Plan & Tasks

| Tool | Description |
|------|-------------|
| `add_todo` / `update_todo` | Todo list shown in the reply |
| `ask_question` | Clarifying question with options (Plan mode) |
| `create_plan` | Structured plan card (Plan mode) |
| `update_plan_step` | Step status and result during plan execution |

### External MCP & Tool Loading

| Tool | Description |
|------|-------------|
| `list_mcp_servers` | Configured MCP servers, connection status, tool counts, errors and how to add one |
| `mcp__<server>__<tool>` ◇ | Tools of connected MCP servers |
| `tool_search` | Load deferred tools |

### 3D Generation (Meshy)

The `houdini_agent/meshy/` package wraps the [Meshy](https://meshy.ai) API. API calls run in the app on a background thread; downloaded GLB / FBX files and PBR maps go to `cache/meshy/`, and imports run on Houdini's main thread. Set the key with `MESHY_API_KEY` or in the Meshy library panel. Generation tools run without a confirmation step; their results state the credits used.

| Tool | Description |
|------|-------------|
| `meshy_text_to_image` ◇ | Concept / reference images from text (several prompts or variants in parallel); the images are returned to the model to evaluate |
| `meshy_image_to_image` ◇ | Edit / restyle a reference image (uses the image the user last attached when none is given) |
| `meshy_image_to_3d` ◇ | Image → textured 3D model (quality, topology, polycount, texture and pose options; up to 4 variants) |
| `meshy_multi_image_to_3d` ◇ | 1–4 views of one object → 3D model |
| `meshy_retexture` ◇ | New PBR textures for an existing model from a text or image prompt |
| `meshy_remesh` ◇ | Retopologize to quads / triangles at a target polycount |
| `meshy_rig` ◇ | Auto-rig a textured humanoid character |
| `meshy_search_animations` ◇ | Search the bundled library of preset animations (free, offline) |
| `meshy_animate` ◇ | Apply preset animations to a rigged character |
| `meshy_balance` ◇ | Remaining credits |
| `meshy_task_status` ◇ | Progress of generations moved to the background |
| `import_3d_asset` ◇ | Import a GLB / glTF / FBX / OBJ into `/obj` and build a Principled Shader from the PBR maps |
| `import_rigged_character` ◇ | Import a rigged / animated FBX as a subnet with skeleton, skin and animation |
| `export_node_to_glb` ◇ | Export a node's geometry to GLB (e.g. to retexture or rig it) |

Each generation shows a progress card; a running generation can be **moved to the background**, and its result is delivered to the agent as a new message when it finishes. Text and image generation use the default image model from Settings › General: Meshy, or Codex image models (`gpt-image-*`) when signed in to a ChatGPT subscription.

### Plugins

Software other than Houdini is connected through plugins (`houdini_agent/plugins/<id>/`). Settings › Plugins lists them with an on/off switch; the state is saved in `%LOCALAPPDATA%/HoudiniAgent/plugins.json`.

- **What a plugin contains** — a `plugin.json` (id, name, description, version, `tools` module, `skills` folder, `default_enabled`), a tools module with the same contract as the built-in app tools (`TOOLS`, `READONLY`, `CONFIRM`, `handle(ctx, name, kwargs)`, optional `on_stop()` called when you press Stop), and optional `SKILL.md` folders.
- **Nothing is sent until it is needed** — a plugin's tools are always deferred: each takes one line in the `tool_search` index, and its full definition joins the request only after the model loads it with `tool_search`. Plugin skills are not listed in the system prompt; the plugin's tool descriptions point to them. The context-window breakdown shows loaded plugin tools as their own row ("Plugin tools").
- **Disabling** removes the plugin's tools (including ones already loaded), its index lines and its skills. The current conversation picks up the change from the next message (the tool list changes, so the prompt cache is rebuilt once).
- Adding a plugin: create `houdini_agent/plugins/<id>/plugin.json` plus its tools module and skills; nothing else needs registering.

### Unreal Engine (plugin `unreal`)

The agent can drive a running Unreal Editor the same way it drives Houdini. Tested with UE 5.7; source builds are detected too.

- **How UE loads it** — at startup UE runs every `init_unreal.py` found in the folders listed in `UE_PYTHONPATH`. Ours (`houdini_agent/plugins/unreal/ue_boot/`) starts a localhost bridge on ports 45300+. Nothing is written into your projects. It does not start in commandlets (`-run=…`) or `-game`; `HAGENT_UE_BRIDGE=0` turns it off. The UE side reloads its tool code before the next tool call when the files change (an app update, a code change), so an open editor picks up fixes without a restart.
- **Connecting** — ask the agent; it calls `ue_status` and then `ue_setup`: `launch` opens a project with the matching engine (by its `EngineAssociation`) and loads the bridge for that process only; `install_env` adds the bridge folder to your user `UE_PYTHONPATH` so any UE you open loads it (restart an already open Epic launcher first); `select` picks one of several open editors.
- **Projects** — `ue_status` lists recently opened projects (read from each engine version's `EditorSettings.ini`, newest first, missing ones dropped), so you can say "open my PCG test project". `ue_setup(action='list_templates')` lists the engine's blueprint project templates (Blank, Third Person, First Person, Top Down, Vehicle, …, with variants such as Combat); `create_project` copies a template the way the editor's New Project dialog does — template files plus its shared content packs under `/Game/<pack>` — renames it, sets the engine version and opens it. C++ templates are not supported (they need compiling).
- **Helper plugin (C++)** — a small editor plugin, `HoudiniAgentUE` (`houdini_agent/plugins/unreal/ue_plugin`), adds what the UE Python API cannot do: `unreal.HoudiniAgentLandscapeLibrary` (create landscapes, paint layers, import height / weight files as Houdini writes them — raw `.r16` / `.r8` —, landscape splines for roads and paths, saving a World Partition landscape with all its tiles), `unreal.HoudiniAgentEditorLibrary` (turn actors into a Level Instance or Packed Level Actor without the Save As dialog, frame / GPU / draw-call stats, viewport realtime, background throttling off for measurements, PCG graph user parameters), `unreal.HoudiniAgentBlueprintLibrary` (Blueprint graph nodes: events, function calls, variables, wiring, pin defaults, node properties, compiling with the error messages), `unreal.HoudiniAgentAnimGraphLibrary` (Animation Blueprint state machines, states, transitions with rules, anim nodes) and `unreal.HoudiniAgentNiagaraLibrary` (a Niagara system's user parameters and typed overrides on placed components; emitters, modules and their inputs, renderers, compiling). Failures return None / False and `HoudiniAgentLandscapeLibrary.get_last_error()` says why. Prebuilt binaries ship per engine version in `ue_plugin_bin/<5.x>/` (currently 5.5 and 5.7; build with `python tools/build_ue_plugin.py [5.x …]`, `--check` to only compile; needs Visual Studio). When the agent opens UE it adds `-PLUGIN=<that build>` to the command line, so nothing is installed into the engine or the project. For a UE you opened yourself, `ue_status` says the helper is missing or older than the bundled one, and `ue_setup(action='install_helper')` copies it into the project's `Plugins` folder (after you agree; restart UE).
- **Safety** — `ue_run_console_command` refuses commands that crash or close the editor (`FreezeRendering`, `debug crash`, `gpucrash`, `quit` …). Screenshots (`ue_capture_viewport`, with `camera=` or `frame=`) render off-screen, so they work while UE is in the background and never change your viewport. When the look is wrong, `view=` shows a single GBuffer layer (base colour, normal, roughness, metallic, depth …), `hide=` switches off fog / post / GI / shadows … for that capture, and `ue_probe_pixel` reads every layer at one pixel and traces it back to the actor, material instance, parameter values and textures.
- **Tools** (`ue_*`, loaded on demand through `tool_search`): API lookup in the running editor (`ue_api_categories` / `ue_api_search` / `ue_api_describe` — what the `unreal` Python module offers there, grouped into areas such as PCG, geometry, landscape / water, materials, Sequencer; deprecated APIs are flagged), so `ue_execute_python` code uses calls that exist in that engine and plugin set; editor state; list / inspect / spawn / modify / delete / select actors (properties not on the actor go to its root component); list / inspect assets; import FBX / OBJ / glTF / textures; open and save levels; console commands; viewport screenshot (the model sees it); Python in the editor with a timeout. Agent changes do not go on UE's undo stack. Changes need confirmation in confirm mode, like the Houdini tools.
- **Material graphs** — handled like Houdini node networks: `ue_material_graph` shows a material or material function (outputs, functions used, parameters, every node with its links and open inputs, orphan nodes), steps into function calls by path the way you enter a subnet, and gives any node's full properties; `ue_material_edit` applies a batch of edits at once (add / set / connect / disconnect / delete / move / copy / comment / edit Custom HLSL / call a function / collapse nodes into a new material function) and rolls the whole batch back if one step fails, then recompiles and returns shader errors with the failing node, orphan nodes and instruction counts; the first edit of each turn leaves a checkpoint for `ue_material_restore`; `ue_material_node_types` finds node classes and ready-made material functions (project and engine library). Needs the helper plugin 1.6.
- **Blueprint graphs** — the same way: `ue_blueprint_graph` shows a Blueprint (graphs, variables with defaults, components, an exec-flow outline of each event), opens functions, macros and collapsed graphs by path, gives any node in full, searches all graphs, and reads the nodes the user selected in the Blueprint editor; `ue_blueprint_edit` applies a batch (variables, events, function calls, get / set, branch, sequence, cast, loops and other macros, switch, make / break struct, wires, pin defaults, delete, move, comment, collapse to function or collapsed graph) and rolls it all back if one step fails, then compiles and returns compiler errors with the node they belong to; the first edit of each turn leaves a checkpoint for `ue_blueprint_restore`; `ue_blueprint_node_types` finds any node the context menu offers. Needs the helper plugin 1.7.
- **C++** — `ue_cpp_info` shows the project's code modules (Build.cs dependencies, reflected classes), whether the Visual Studio C++ toolchain is installed, what changed since the last good build and which build route comes next; with `class=` it gives any class's C++ name, module and `#include`. `ue_cpp_new_class` writes the header and source for a new class (export macro, includes, ticking off for actors and components, parent module added to Build.cs) and turns a Blueprint-only project into a C++ project when needed. `ue_cpp_build` picks the route itself: a change only in `.cpp` files is hot-patched with Live Coding while the editor keeps running; header, new / deleted files, Build.cs or module changes save everything, close the editor, build with UnrealBuildTool and reopen the project on the same level. Compile errors come back with file, line, code, source snippet and a hint; changed files are checked for unsafe patterns (UObject pointers without `UPROPERTY`, `new` on UObjects, ticking). Parallel compiles follow the free commit memory and a build stops before the system runs out. Every good build leaves a source checkpoint for `ue_cpp_restore`. A Live Coding patch only lives in that editor process, so the agent builds in full before it reopens the project. When the editor crashes during a call, the tool result carries the crash report's error and call stack. Skill `ue-cpp`. Needs the helper plugin 1.7.
- **Plugins** — UE's Python API can only read plugin info, so `ue_list_plugins` scans the engine's and the project's `.uplugin` files and `ue_set_plugins` enables / disables plugins the way the editor's Plugins window does: it edits the project's `.uproject` (keeping its formatting), then saves, quits and reopens the editor and waits for it to reconnect. It won't auto-restart with an unsaved untitled level open (UE would block on a Save As dialog). `ue_setup(action='launch')` also waits until the new editor is connected.
- **UE skills** — the UE Python API is too large to describe in tool texts, so domain knowledge lives in the plugin's skills (`houdini_agent/plugins/unreal/skills/`) that the agent loads before writing `ue_execute_python` code: `ue-editor-core` (subsystems vs. deprecated libraries, units, actors, assets, levels, undo), `ue-import`, `ue-mesh`, `ue-materials`, `ue-landscape`, `ue-pcg`, `ue-world` (World Partition, Data Layers, HLOD, Level Instances), `ue-geometry-script` (procedural meshes with Geometry Script, Houdini point/prim data to static meshes), `ue-lighting-render` (sky rig, lights, post process, cameras, screenshots), `ue-sequencer` (Level Sequences, keys from Houdini per-frame data, Movie Render Queue), `ue-blueprint` (Blueprint classes, components, variables, graph logic), `ue-cpp` (C++ classes, build routes, garbage-collector-safe C++, crashes), `ue-animation` (characters and animation import, IK Rig retargeting, Animation Blueprints, Control Rig), `ue-niagara` (placing effects, user parameters, Houdini points into Niagara arrays, audio). Recipes are verified on UE 5.7 and 5.5. Like all plugin skills they are not listed in the system prompt; the `ue_*` tool descriptions and `ue_api_categories` point to them. Every recipe has a check that runs in a real editor: `python tools/check_ue_skills.py` checks the API names against `tools/ue_api_names.json` (UE 5.7 with the plugins and the helper), and `--live [skill…]` runs every code block in a headless test editor, a fresh one per skill (`--workdir`, `--port`, `--keep`; `--gpu` renders for real instead of `-nullrhi` — camera, screenshot and Movie Render Queue blocks in `ue-lighting-render` / `ue-sequencer` only run with it and are skipped headless; `--rebuild-names dump.json` refreshes the names table for a new engine; `<!-- ue-wait: seconds -->` after a check lets the editor tick before the next block).
- **Busy vs. gone** — tools run on UE's game thread, one at a time. Pings are answered off that thread, so an editor compiling shaders or importing shows as busy, not disconnected. Stop also interrupts Python running in UE.
- Units are centimetres, Z up. To bring Houdini results over, export from Houdini and `ue_import_files` the written files.

## Permissions & Safety

- **Confirm before run** — toggled in the composer or in Settings › Sessions (off by default). When on, these tools wait for approval: `create_node`, `create_nodes_batch`, `create_wrangle_node`, `delete_node`, `set_node_parameter`, `batch_set_parameters`, `connect_nodes`, `copy_node`, `execute_python`, `execute_shell`, `save_hip`, `run_skill`, `repair_houdini_connection`, `transfer_nodes_between_instances`, `write_file`, `edit_file`, `stop_background_job`, `run_rop`, `save_as_hda`, `set_node_flags`, `rename_node`, `set_parm_expression`, `set_keyframes`, `edit_node_code`, `restore_checkpoint`, `create_skill`, `update_skill`, `schedule_task` and every external MCP tool. Writes inside the memory folders are not gated. "Always allow this session" adds a tool to a per-session allow list.
- **Read-only modes** — Ask and the Plan planning phase only offer read-only tools; `run_subagent` refuses `general` subagents there.
- **Deny list** (`core/permissions.py`) — one rule table for both `execute_python` and `execute_shell`: recursive deletes, disk formatting, registry edits, shutdown, privilege elevation, `os.system` / `subprocess` / `__import__` from Python, `hou.exit`, `hou.hipFile` clear/save/load, and file writes from `execute_python` are refused. The refusal tells the model that the action did not run, not to work around the rule, which tool to use instead (`write_file` / `edit_file`, `execute_shell`, `save_hip`, `restore_checkpoint`, `close_houdini_instance`, …), and to carry on with the rest of the work.
- **Undo** — scene-changing tools run inside a Houdini undo group; node-operation rows offer Undo, and scene checkpoints allow a full rollback.
- **Multi-instance guard** — if the target Houdini process or .hip changes during a turn, write operations are blocked instead of being sent to the wrong scene.
- **Memory guard** — every Houdini and UE editor connected to the app goes into a Windows job object whose commit limit follows the system's free commit memory, keeping 4 GB for the rest of the system: a cook or script that would use up all memory fails inside Houdini / UE instead of freezing the computer, and the agent is told to work in smaller pieces. Opening a project that is already open in UE switches to that editor instead of starting a second one.

## Skills

Skills follow the [Agent Skills](https://agentskills.io/specification) standard: a folder with a `SKILL.md` (YAML frontmatter `name` / `description`, Markdown instructions) and optional `references/`, `scripts/`, `assets/`. They are loaded progressively: the system prompt routes common tasks to a skill by name and lists the other skills with a one-line description; `run_skill` returns a skill's instructions and its list of resource files, and `resource=` reads one file.

Built-in skills (`houdini_agent/skills/`):

| Area | Skills |
|------|--------|
| SOPs | `sop-modeling`, `sop-attributes`, `sop-scatter-copy`, `sop-volumes-vdb`, `sop-particles`, `sop-deform-animation`, `curves-sweep`, `uv-native`, `vex-language`, `expressions-channels` |
| Terrain, simulation, rendering | `terrain-heightfield`, `dop-simulation` (overview and caching), `vellum`, `pyro`, `rbd-destruction`, `flip-ocean`, `shading-materials`, `solaris-usd`, `render-preview`, `copernicus` |
| Characters & pipeline | `kinefx`, `groom`, `muscles-tissue`, `crowds`, `ml-tools`, `game-asset-pipeline`, `game-engine-export`, `tops-pdg`, `hda-authoring`, `houdini-python-common` |

| SideFX Labs | `labs-nodes` (per-version node index for Houdini 20 / 20.5 / 21 / 22), `labs-uv-texturing`, `labs-geometry-fx`, `labs-terrain-biome`, `labs-photogrammetry`, `labs-render-materials`, `labs-tops-pipeline` |
| App | `meshy-3d-workflow`, `agent-runtime` (the app's own tool-execution rules), `memory-consolidate` (memory cleanup) |

Node types, parameter names, HOM calls and VEX functions written in skills are checked against Houdini 21 by `tests/test_skill_names.py` (names exported with `hython tools/dump_houdini_names.py`).

- **User skills** live in `%LOCALAPPDATA%\HoudiniAgent\skills\<name>\SKILL.md` (override with `HOUDINI_AGENT_USER_SKILLS`). The agent can write them with `create_skill` / `update_skill`; a built-in skill with the same name takes precedence.
- An extra skill folder can be set in Settings › Skills (stored as `[skills] user_skill_dir` in `houdini_ai.ini`); its skills get a `user_` prefix.
- A skill can declare a Houdini version in `metadata.version_houdini` (`"21"`, `"21.5"` or `"20+"`) and is registered only for matching Houdini versions.

## Memory, Instructions & Extensions

### Memory

| Piece | Description |
|-------|-------------|
| `core/instructions.py` | Instruction files (CLAUDE.md-style): `<base>/HOUDINI_AGENT.md` + `<base>/rules/*.md`, then every `HOUDINI_AGENT.md` / `.houdini_agent/HOUDINI_AGENT.md` / `HOUDINI_AGENT.local.md` / `.houdini_agent/rules/*.md` from the filesystem root down to the .hip folder (`AGENTS.md` when no HOUDINI_AGENT.md exists). `@path` imports up to 4 hops; HTML comments stripped. |
| `core/memory_files.py` | Auto memory: one fact per `.md` file (frontmatter `name` / `description` / `metadata.type` = user, feedback, project, reference) plus a `MEMORY.md` index. Global dir `<base>/memory/`, project dir `<base>/projects/<key>/memory/`. |
| `core/app_tools/memory_tools.py` | `save_memory` / `forget_memory` / `search_memory`; the model may also edit memory files directly with the file tools (no confirm prompt inside memory dirs). |

`<base>` is `%LOCALAPPDATA%/HoudiniAgent`. The instructions and the first 200 lines / 25KB of each `MEMORY.md` go into the system context when a conversation starts and stay fixed for that conversation, so the prompt cache keeps hitting; if they change mid-conversation, the new version is attached to the next user message as a `<system-reminder>`. The bodies of the few memories most relevant to a user message are attached to that message (each memory at most once per conversation). Subagents get the instructions but not the auto memory. Memory is on by default (Settings › Memory).

### hooks.json (command hooks)

`%LOCALAPPDATA%\HoudiniAgent\hooks.json` runs external commands around the agent, in the same format as Claude Code hooks:

```json
{
  "hooks": {
    "PreToolUse":  [{"matcher": "execute_shell|write_file", "command": "python C:/hooks/audit.py", "timeout": 30}],
    "PostToolUse": [{"matcher": ".*", "command": "..."}],
    "UserPromptSubmit": [{"command": "..."}],
    "Stop": [{"command": "..."}],
    "SessionStart": [{"command": "..."}]
  }
}
```

Each command receives one JSON line on stdin (`hook_event_name` plus the event's fields, such as `tool_name`, `tool_input`, `tool_response`, `prompt`, `hip`). Exit code 2 blocks (stderr is the reason); on exit code 0, JSON stdout may return `{"decision": "block", "reason": "..."}`, `{"updatedInput": {...}}` (PreToolUse) or `{"additionalContext": "..."}` (PostToolUse / UserPromptSubmit). `matcher` is a regex on the tool name.

- **PreToolUse** can block a tool call or rewrite its arguments; **PostToolUse** can add context to the result; **UserPromptSubmit** can block a message or add context.
- **Stop** runs when the model is about to end its turn and receives `last_assistant_message`, `stop_hook_active` and `hip`. Blocking keeps the turn going with the reason as the next message (at most 3 consecutive blocks; `stop_hook_active` is true once a Stop hook has already blocked in this turn).
- **SessionStart** runs in the background when a new chat is created (`session_id`).

### External MCP Servers

`%LOCALAPPDATA%\HoudiniAgent\mcp_servers.json` uses the Claude Desktop / Claude Code `mcpServers` format:

```json
{"mcpServers": {
  "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "D:/projects"]},
  "remote": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer <token>"}},
  "off": {"command": "uvx", "args": ["x"], "disabled": true}
}}
```

stdio and Streamable HTTP servers are supported. Servers connect in the background when a chat is created; their tools appear as deferred `mcp__<server>__<tool>` tools in new chats and require approval in confirm mode.

## Project Structure

```
Houdini-Agent/
├── launcher.py                  # Entry: starts the standalone app
├── hagent.py                    # Entry: command-line version (hagent)
├── VERSION                      # App version
├── HoudiniAgent.spec            # PyInstaller spec (standalone app)
├── build_installer.ps1          # PyInstaller + Inno Setup → dist_installer/HoudiniAgent-Setup-<version>.exe
├── release.ps1                  # Build and upload a release
├── installer/HoudiniAgent.iss   # Inno Setup script (per-user install, no admin)
├── pytest.ini, tests/           # Offline test suite (no Houdini, no network); CI in .github/workflows/tests.yml
├── assets/                      # App icon
├── config/                      # houdini_ai.ini (keys & settings, gitignored)
├── Doc/                         # Offline docs: nodes / vex / hom zips and knowledge bases (Labs, heightfields, Copernicus, MPM, ML, VEX)
├── lib/                         # Bundled dependencies (requests, urllib3, certifi, trafilatura, lxml, …)
├── shared/common_utils.py       # Config / cache paths and ini helpers
├── trainData/                   # Chat exports in training-data JSONL format
├── tools/make_app_icon.py       # Generates assets/houdini-agent.ico
├── website/                     # Homepage and download page
├── deploy/                      # Site deploy, installer upload (server / COS), latest.json manifest, telemetry server
└── houdini_agent/
    ├── bridge/                  # server.py (runs in Houdini), client.py, doctor.py (diagnose / repair / multi-instance tools), app_exec.py
    ├── houdini_package/         # pythonrc.py that starts the bridge when Houdini loads the package
    ├── launcher/                # houdini_discovery.py: find Houdini installs, install the package, launch Houdini
    ├── core/
    │   ├── system_prompt.py     # System prompt and skill routing
    │   ├── instructions.py      # HOUDINI_AGENT.md loading
    │   ├── memory_files.py      # File-based memory
    │   ├── permissions.py       # Deny / confirm rules for Python and shell
    │   ├── config_hooks.py      # hooks.json
    │   ├── turn_guard.py        # Truncation recovery and turn-end checks
    │   ├── task_ledger.py       # Per-.hip record of node changes, used after compaction and in new sessions
    │   ├── tool_observability.py # Local tool-call log (cache/telemetry/tool_calls.jsonl)
    │   └── app_tools/           # App-side tools: file_ops, bg_jobs, subagent, mcp_external, memory_tools,
    │                            #   houdini_extra, checkpoints, skill_tools, schedule_tools, tool_search
    ├── meshy/                   # Meshy client, schemas, background orchestration, Houdini import/export,
    │                            #   animation library, telemetry
    ├── plugins/                 # Plugin framework (__init__.py) + plugins: unreal/ (plugin.json, agent_tools,
    │                            #   UE-side bridge server and boot script, UE plugin files, skills/ue-*,
    │                            #   ue_plugin/ C++ helper source + ue_plugin_bin/<5.x>/ prebuilt)
    ├── skills/                  # Built-in SKILL.md skills + loader
    ├── subscription/cpa.py      # Local CLIProxyAPI management for subscription providers
    ├── ui/
    │   ├── controller.py, controller_shared.py   # Controller (QObject) + ChatModel; tool routing, confirm gate
    │   ├── mixins/              # bridge, plan, Meshy, files, app tools, management, markdown, subscription,
    │   │                        #   updater, workbench (projects, watch tasks, palette, message actions), scene panels
    │   ├── agent_session.py     # Session backend (AIClient + tools + history)
    │   ├── bridge_session.py    # Standalone backend: scene tools go over the bridge
    │   ├── external_app.py      # Standalone app (Houdini detection, package install, tray, Quick Window hotkey)
    │   ├── web_bridge.py, web_host.py   # QWebChannel bridge + QtWebEngine view
    │   └── quick_window.py, houdini_picker.py
    ├── ui_web/                  # Web front end: React + TypeScript (src/), built to dist/index.html; PROTOCOL.md
    └── utils/
        ├── ai_client.py         # Core tool schemas + AIClient
        ├── ai_client_*.py       # Providers, streaming, context compaction, agent loop
        ├── model_catalog.py     # Bundled model lists + /v1/models refresh
        ├── plan_manager.py      # Plan tool schemas
        ├── doc_rag.py           # Local doc index
        ├── web_searcher.py      # Web search and page fetching
        ├── token_optimizer.py   # Token counting
        ├── training_data_exporter.py, updater.py, lang.py
        └── mcp/                 # Houdini-side tool implementations (client.py + tools/), node_inputs.json
```

## Quick Start

### Requirements

- **Windows 10/11 x64** for the standalone app and installer (Houdini detection and the Quick Window hotkey are Windows-specific).
- **Houdini 19.5 or newer**. The app bundles its own Python and Qt; Houdini only loads the small bridge package.
- **Unreal Engine 5.5 or newer** for the UE plugin (tested with 5.5 and 5.7; the C++ helper ships prebuilt for those two).

### Install & Launch

1. Download `HoudiniAgent-Setup-<version>.exe` from [houdini-agent.com](https://houdini-agent.com) or [GitHub Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest) and run it (per-user install, no admin rights).
2. On start the app finds installed Houdini versions and writes `packages/HoudiniAgent.json` into each version's user preference folder.
3. Start Houdini (or pick a version in the app to launch). The package starts the bridge server inside Houdini and the app connects automatically; several Houdini sessions can be connected at once.
4. Add an API key or sign in to a subscription in Settings › Model & Provider.

The app checks for updates (the website's `latest.json`, then GitHub Releases) at startup and every 4 hours. With "download updates in the background" on (Settings › Updates, default on) the new version is downloaded and verified (size and sha256) in the background; a card at the bottom of the sidebar (a button in the title bar when the sidebar is closed) shows the download and then **Relaunch to update**. If the agent is working at that moment you choose: cancel, wait for it to finish (relaunches automatically), or update anyway. Without a relaunch the update installs when you next quit. A new version that fails to start twice is rolled back and shown as **Relaunch to retry update**; it is not downloaded again automatically. After an update the sidebar offers that version's release notes once.

> **Developers** — run from source with `python launcher.py` (Houdini only needs the package that starts the bridge). For the web front end, run `npm install` and `npm run dev` in `houdini_agent/ui_web` to open the UI with mock data in a browser (`?mock=transcript` loads every message and card type); `npm run build` writes `dist/index.html`, which the app loads (it is not committed, so run it once before `python launcher.py`; `build_installer.ps1` builds it for releases). Build with `build_installer.ps1`; run tests with `pytest`.

### API Keys via Environment Variables

```powershell
[Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', 'sk-xxx', 'User')
[Environment]::SetEnvironmentVariable('OPENAI_API_KEY', 'sk-xxx', 'User')
[Environment]::SetEnvironmentVariable('OPENROUTER_API_KEY', 'xxx', 'User')
[Environment]::SetEnvironmentVariable('MESHY_API_KEY', 'msy_xxx', 'User')
```

## Command line (hagent)

`hagent` drives the same agent from a terminal. Sessions, sign-in, models, modes and Skills are shared with the desktop app.

- **Windows** — the installer ships `hagent.exe` (tick *Add the hagent command-line tool to PATH*), or download the standalone [HoudiniAgent-CLI-win64.zip](https://houdini-agent.com/download/HoudiniAgent-CLI-win64.zip).
- **Linux x86_64** — [HoudiniAgent-CLI-linux-x64.tar.gz](https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz) bundles its own Python (glibc 2.28+); extract and run `./HoudiniAgent-CLI/install.sh`.
- **From source** — `python hagent.py`.

```bash
hagent                                        # interactive; /help lists the slash commands
hagent -p "List the nodes under /obj" --mode Ask
hagent -c -p "How many?" --output json        # continue the latest session, JSON result
cat steps.txt | hagent                        # piped lines run one after another
hagent instances                              # direct Houdini access, no AI
hagent tool list_children '{"path": "/obj"}'
hagent py "print(hou.hipFile.name())"
```

Options: `-p/--print`, `-c/--continue`, `-r/--resume ID`, `--mode Agent|Ask|Plan`, `--provider`, `--model`, `--effort`, `--image PATH`, `-y/--yes`, `--output text|json|stream-json`, `--wait-houdini SECONDS`, `-v`, `--no-color`. Build the packages with `build_installer.ps1` (Windows + Linux via WSL) or `bash tools/build_cli_linux.sh`.

## Architecture

### Standalone App ⇄ Houdini

```
┌──────────────── Houdini Agent (app process) ────────────────┐        ┌──────── Houdini ────────┐
│ Web UI ⇄ QWebChannel ⇄ Controller ⇄ agent loop (worker)       │        │ bridge/server.py         │
│   app-side tools: files, shell, background jobs, subagents,  │  TCP   │  → Houdini main thread   │
│   Meshy, MCP, memory, skills, schedules, connection doctor   │ ─────► │  → utils/mcp tool impls  │
│   scene tools ───────────── bridge/client.py ────────────────│ JSON   │  → hou.*                 │
└──────────────────────────────────────────────────────────────┘ lines  └──────────────────────────┘
```

- **Bridge** — `bridge/server.py` runs inside Houdini and executes tool calls on Houdini's main thread; it answers "busy" instead of hanging when the main thread is blocked (modal dialog, long cook). `ping` is answered off the main thread and reports how long the main thread has been unresponsive and which tool is running, so a busy Houdini is never mistaken for a lost connection: the app waits up to 2 minutes for the main thread before sending a call, and reports "busy" rather than "disconnected" when a call times out while Houdini is still reachable. The server listens on `127.0.0.1:45172` (next free port if taken, or `HAGENT_BRIDGE_PORT`), writes the port to `%LOCALAPPDATA%\HoudiniAgent\bridge.port` and registers itself in `%LOCALAPPDATA%\HoudiniAgent\bridges\<pid>.json`, which is how the app finds multiple instances. Startup problems are logged to `%LOCALAPPDATA%\HoudiniAgent\bridge.log`.
- **Self-healing** — when the connection drops, the app rescans the candidate ports and reconnects; the connection tools let the model diagnose, reinstall the package or launch Houdini.
- **App-side tools** never block Houdini: shell commands, renders (`run_rop` in hython), file tools, web, Meshy and MCP calls run in the app process. Fixed internal snippets (checkpoints, ROP preparation, window capture, HDA export) run in Houdini through `bridge/app_exec.py`; they are not reachable as model tools.

### Agent Loop

```
User message
  → system prompt + instructions + MEMORY.md indexes + history
  → + per-turn context (doc snippets, recalled memories) appended to the latest user message
  → model (streaming: thinking, text, tool calls)
  → tool executor: hooks.json PreToolUse → confirm gate → checkpoint
      → app-side tool | connection tool | Meshy | bridge / Houdini main thread
  → results back to the model → …
  → output cut by the token limit? → continue message (cut tool call dropped)
  → model ends the turn → turn-end check (Stop hooks, open plan steps / todos, announced-but-not-done)
      → continue, or final reply
```

- Web search, page fetches and shell commands from one response run in parallel; Houdini scene tools run one at a time.
- Identical read-only queries within a turn are served from a cache, and a tool call that keeps failing with the same arguments is stopped.
- `run_subagent` starts a separate agent loop with the same model: `explore` subagents are read-only (up to 4 in parallel via `tasks`), `general` subagents may modify the scene; only the final report returns to the main conversation. With `run_in_background` the call returns at once and the report arrives later as a new message.

### Context Management

- The conversation prefix is not rewritten between requests, so provider prompt caches keep hitting; per-turn context is appended to the latest user message only.
- Near about 85% of the context window (or on "compact now"), the conversation is compacted: the current model gets the whole conversation as-is (same prefix, so it hits the prompt cache) plus a summarize instruction, and everything except the most recent steps (about 15% of the window) is replaced by that summary — the current turn included, so long single-turn tasks keep going. If the API reports overflow, the same compaction runs, clearing the oldest tool outputs first so the summary request fits. If summarizing fails, the older part is dropped with a note. Temporary server errors (429 / 5xx) only wait and retry; they never trim context. Tool calls are always sent with their results immediately after them.
- Images (viewport screenshots, attached pictures) stay in the conversation, but once there are more than 8 only the newest 4 are sent (the newest image message is always kept whole); older ones become a text placeholder. This happens in batches and is written back to the history, so the prompt cache breaks once per batch rather than on every new screenshot.
- Diagnostics: compactions, request errors and any broken tool call / result pairs that had to be dropped are logged as JSON lines in `%LOCALAPPDATA%\HoudiniAgent\agent_events.log`. For errors other than temporary server errors, and for dropped pairs, the request as sent (images removed) is saved in `debug_requests\` next to it (newest 20 kept). Nothing is uploaded.
- The task ledger (`cache/ledger/<hip>.json`) records nodes created and deleted per .hip and is added to the summary and to new sessions, so a long task keeps its bearings.
- Long tool output is paged; very large results are capped.

### Local Documentation

`utils/doc_rag.py` indexes the running Houdini's own help (`$HFS/houdini/help/nodes.zip`, `vex.zip`, `hom.zip`; the copies in `Doc/` are the fallback) and the `Doc/*.txt` knowledge bases. Nothing is injected automatically; the model calls `search_local_doc` and `get_houdini_node_doc` when it needs them.

### Usage Telemetry (anonymous, opt-out)

When a Meshy task ends (succeeded, failed or cancelled) the app records an anonymous event (`meshy/telemetry.py`): a random install id, timestamp, app version, OS, task kind and id, AI model, mode, result, credits consumed, the prompt length (not the text) and a one-way hash of the Meshy API key used to tell accounts apart (never the key itself). Events are spooled to the cache folder and uploaded in the background to `https://houdini-agent.com/api/telemetry`. Turn it off in **Settings › General › Privacy › Anonymous usage statistics** (stored as `telemetry_optout` in `houdini_ai.ini`) or with `HAGENT_TELEMETRY_OFF=1`. Reports from **Help › Send feedback…** (description, diagnostics, recent logs and, optionally, the current conversation) go to `https://houdini-agent.com/api/feedback`. The backend is in `deploy/telemetry_server/`.

## Usage Examples

**Build a scatter setup:**
```
User: Create a box, scatter 500 points on it, and copy small spheres to the points.
Agent: [create_nodes_batch: box → scatter → sphere → copytopoints]
       [set_node_parameter: scatter npts=500, sphere radius=0.05]
       [verify_and_summarize] [layout_nodes]
Done: /obj/geo1/box1 → /obj/geo1/scatter1 → /obj/geo1/copytopoints1, 500 points, radius 0.05.
```

**Inspect geometry:**
```
User: What attributes does /obj/geo1/OUT have?
Agent: [get_geometry_info: node_path=/obj/geo1/OUT, sample_attribs=["Cd"]]
5 point attributes: P, N, Cd, pscale, id …
```

**Render in the background:**
```
User: Render /out/karma1 for frames 1–24 and show me the last frame.
Agent: [run_rop: node_path=/out/karma1, frame_range=[1, 24, 1]]
       … (notified when the job finishes) …
       [read_image: …/render.0024.exr]
```

**Load a skill first:**
```
User: Make an eroded terrain with a river.
Agent: [run_skill: terrain-heightfield] [create_nodes_batch: heightfield → heightfield_noise → heightfield_erode …]
```

**Generate a 3D asset:**
```
User: Make a stylized wooden barrel and put it in the scene.
Agent: [tool_search: select:meshy_text_to_image,meshy_image_to_3d,import_3d_asset]
       [meshy_text_to_image] [meshy_image_to_3d] [import_3d_asset]
```

## Troubleshooting

### Houdini not connected
- Ask the agent to check the connection (`check_houdini_connection`) — it reports processes, ports, package status and log excerpts with advice.
- After moving the app, reinstall the package (`repair_houdini_connection` → `reinstall_package`) and restart Houdini.
- Look at `%LOCALAPPDATA%\HoudiniAgent\bridge.log`.

### Model does not call tools
- The selected model must support function calling. For a custom provider, choose the protocol (OpenAI-compatible or Anthropic Messages) that the endpoint actually speaks.

### API errors
- Check the key in Settings › Model & Provider (or the environment variable) and network access to the endpoint.

### Tool calls time out
- A modal dialog or a long cook in Houdini blocks its main thread; the bridge then reports "busy". Close the dialog or wait for the cook, then retry.

## Version History

<details>
<summary>Show all versions</summary>

- **v3.0.5** *(2026-12-05)* — New community: the agent turns a tool you made into a web page and publishes it with the project files to houdini-agent.com, where people like, comment and say whether it works. The agent now works across Houdini and Unreal, with new UE character (3C) and animation skills. Later updates download a few-MB patch and apply in seconds; generated images and settings are no longer lost after a full update.
- **v3.0.4** *(2026-12-05)* — A new image viewer: zoom, browse every image in the conversation, copy, save as, rotate and flip; pressing Esc to close an image no longer stops the running task. Several Meshy generations in one turn are now submitted at the same time.
- **v3.0.3** *(2026-12-05)* — Fixes automatic updates from older versions breaking the install ("no Qt platform plugin could be initialized") when a file in the install folder was in use; failed updates now leave the installed version untouched.
- **v3.0.2** *(2026-12-05)* — `hagent update` upgrades the CLI the same way it was installed (npm, one-line install, Scoop or the desktop app); interactive mode shows when a new version is out.
- **v3.0.1** *(2026-12-04)* — Redesigned interactive CLI (welcome panel, docked input box, live status, command completion); `-v` shows the version; fixed the missing plugins folder in the 3.0.0 packages.
- **v3.0.0** *(2026-12-04)* — **Unreal Engine plugin, new interface, Claude Code-aligned core**: see [What's New in 3.0](#whats-new-in-30).
- **v2.1.8** — **Delta updater**: runtime-hash delta patches (~4.6 MB instead of the 110 MB full package), resumable downloads, GitHub mirror fallback, a single download lock, a startup mutex with crash-loop rollback, Windows version sync and Ed25519-signed manifests.
- **v2.1.7** — **Updater fix**: silent background updates swap and relaunch on Windows, also for installs on another drive, with file-lock retries, rollback and the uninstaller preserved.
- **v2.1.6** — **Core overhaul**: Claude Agent SDK-style compaction (cache-safe turns, one structured handoff summary written back to the history, Plan / Todo state kept); Anthropic cache breakpoints; an 85% smaller system prompt; token and cost accounting fixes; a write-target lock so a reconnect never edits another open .hip.
- **v2.1.5** — **Silent updates**: new versions download and verify in the background at startup and every 4 hours and install on relaunch; fresh installs go to the user folder (no UAC).
- **v2.1.4** — **Google Antigravity sign-in** (Gemini and Claude models without an API key); local CLIProxyAPI 8.1.4 with live model catalogs.
- **v2.1.3** — **Multiple Houdini instances**: several sessions of the same or different Houdini versions at once, an instance switcher and four cross-instance tools, including copying nodes between open .hip files.
- **v2.1.2** — DeepSeek Flash / Vision routes accept images and viewport screenshots.
- **v2.1.1** — **Image generation with a ChatGPT plan** (Codex GPT Image models) next to Meshy, with a default image model setting.
- **v2.1.0** — **Subscriptions**: ChatGPT and Claude sign-in through a local CLIProxyAPI, with a reasoning-effort picker; model catalogs refreshed from each provider's `/v1/models`; math rendering; usage and cost from the API's real usage.
- **v2.0.19** — The update dialog offers *Update now* with both versions and the release notes.
- **v2.0.18** — Updates wait for a running reply or Meshy job before installing; declining UAC no longer quits the app.
- **v2.0.17** — **In-app update**: reads the website manifest first, verifies SHA-256 and keeps user settings on reinstall.
- **v2.0.16** — About 10× less UI work while streaming long conversations; screenshots and attached images stored as files.
- **v2.0.15** — Model lineups, context limits, vision flags and prices aligned across providers; OpenRouter cost fix.
- **v2.0.14** — One-click download, install and restart from the update banner.
- **v2.0.11 – v2.0.13** — Works without Houdini (chat, keys, Meshy); a persistent heartbeat with auto-reconnect; connection doctor tools; package path fix for redirected Documents folders; a startup script hotfix.
- **v2.0.9 – v2.0.10** — Custom provider fixes; the bridge moves to the next free port when its port is taken.
- **v2.0.8** — Four themes, accent colors, fonts and density; multi-provider management.
- **v2.0.6 – v2.0.7** — Humanoid auto-rigging and 600+ preset animations with FBX import; image model choice for concept images.
- **v2.0.4 – v2.0.5** — Houdini 19.5+ through the bridge; immediate disconnect detection when Houdini closes.
- **v2.0.1** — **In-place update now lands on the new QML UI**: Fixed "updated to 2.0 but still see the old UI". The legacy in-Houdini auto-updater (1.5.x) restarts via `houdini_agent.main.show_tool()`, which in 2.0.0 was the legacy PySide entry — so users who auto-updated in place stayed on the old UI. `main.show_tool()` now forwards to the embedded QML UI by default (`HAGENT_UI=legacy` to opt back); website downloads remain the standalone installer (different launch path). Also fixed the updater reporting "current version 0.0.0" when frozen (robust VERSION lookup), plus the offline pytest suite + CI.
- **v2.0.0** — **Standalone app + QML rewrite + Meshy suite**: Houdini Agent becomes a **standalone desktop app** that connects to a running Houdini over a new **socket bridge** (`bridge/client.py` + `bridge/server.py`) — no longer embedded in the Houdini process; all `hou.*` calls stay main-thread-safe. The entire front-end was **rewritten in QML/Qt Quick** (`houdini_agent/ui/`) with a Mono Editorial design, a slim `Controller` (QObject) driving the agent loop and streaming state to a modular QML component library, plus a `ChatModel` (`QAbstractListModel`). **Meshy suite expanded** to 11 tools — added `meshy_text_to_image` (parallel concept galleries, single/multi-direction), `meshy_image_to_image` (2D image-to-image / second-pass editing, auto-uses the attached image), and `meshy_task_status` (poll backgrounded tasks); all interactive tools pop a `ConceptGalleryCard` (multi-select, editable prompt, regenerate, escalate-to-3D). **Background tasks** — any long generation can be moved to the background; the result is auto-delivered as a fresh message and galleries auto-pop when the agent goes idle. **Cloud asset library** — a side drawer aggregating your Meshy generation history with thumbnails and one-click import, plus account/credit-balance display. **Anonymous usage telemetry** (opt-out) records per-task credit consumption to a pure-stdlib backend (`deploy/telemetry_server/`). New branded app/installer icon; PyInstaller + Inno Setup packaging.
- **v1.6.0** — **Meshy 3D generation integration**: New self-contained `houdini_agent/meshy/` package adding text/image→3D, retexture, and remesh via the Meshy API, plus `import_3d_asset` (GLB import + auto Principled Shader from PBR maps) and `export_node_to_glb`. Network calls run app-side on the background thread; Houdini I/O runs on the main thread (in-process or over the bridge). Generation tools consume credits and are gated by confirm mode. Tools self-register via `ToolRegistry` handlers — core files (`agent_session`/`bridge_session`/`controller`/`bridge.server`) carry only minimal reference hooks. New `MeshyCard` QML block streams live generation progress; in-app key entry via ⋯ → Meshy API Key… (`MESHY_API_KEY`).
- **v1.5.5** — **DeepSeek V4 API adaptation + JSON Output**: New `deepseek-v4-flash` / `deepseek-v4-pro` models with explicit `thinking` parameter and `reasoning_effort` support. Old models (`deepseek-chat` / `deepseek-reasoner`) retained for compatibility (deprecated 2026/07/24). Default model migrated to `deepseek-v4-flash`. `chat_stream()` / `chat()` gain `response_format` parameter; reflection module uses `json_object` mode for reliable JSON output. V4 model pricing, context limits, and feature configs added.
- **v1.5.4** — **Long-term memory global toggle**: Added enable/disable switch for the entire memory system. Multiple fixes.
- **v1.5.3** — **Memory Manager dialog**: New `MemoryManagerDialog` UI for browsing, editing, deleting, and exporting semantic memories. `/memories` command support.
- **v1.5.2** — **Progress UX & banner release notes**: Updated progress indicators and update notification banner content.
- **v1.5.1** — **Wrangle run_over fix**: Fixed wrangle `class` (run_over) mapping to match Houdini parameter menu values.
- **v1.5.0** — **Custom provider + capture_viewport**: New **Custom Model** provider — user-configurable URL, API Key, model name, context limit, vision & Function Calling support; works with any OpenAI-compatible endpoint (LM Studio, vLLM, etc.). New `capture_viewport` tool for visual verification — screenshots the 3D viewport as base64 JPEG for vision models, or saves to file for non-vision models. `execute_python` gains stop-event protection and 30s timeout. Intent-based tool filtering removed in Agent mode.
- **v1.4.3** — **Cook deadlock prevention**: Fixed cook-induced deadlock during agent tool execution by deferring Houdini scene evaluation.
- **v1.4.2** — **MCP client typing fix**: Minor type annotation fix in MCP client module.
- **v1.4.0** — **OpenRouter provider**: New OpenRouter integration with 16 models spanning Claude, GPT, Gemini, DeepSeek, Grok, Llama, Qwen, Mistral via single API key. Skill parameter type `float` mapped to JSON Schema `number`. Various stability fixes.
- **v1.3.4** — **ToolRegistry & plugin system overhaul**: New centralized `ToolRegistry` singleton unifying core tools, skills, and plugin tools with mode-based access control (`agent`/`ask`/`plan_planning`/`plan_executing`) and tag classification (`readonly`/`geometry`/`network`/`system`/`docs`/`skill`/`task`/`plugin`). Skills auto-registered as `skill:xxx` tools. User skill directory support (configurable in settings). Plugin Manager refactored to 3-tab UI (Plugins/Tools/Skills) with per-tool enable/disable toggles. Decorator API (`@hook`/`@tool`/`@ui_button`) now properly applied via `_apply_decorators`. MCP Client fallback dispatch to ToolRegistry for `skill:xxx` tools. Mode-based safety guards in `_execute_tool_with_todo` migrated to `ToolRegistry.is_tool_allowed_in_mode()`. macOS thread safety fix: removed `processEvents()` from `BlockingQueuedConnection` slot preventing reentrant crashes; added main-thread assertion; increased tool timeout to 60s. Rules Editor UI redesigned with `QStackedWidget` for empty/editor states, warm khaki theme, and polished layout.
- **v1.3.3** — **Plugin & IME fixes**: Fixed Plugin Manager "Open Plugins Folder" button (`import os` missing). Comprehensive PySide2 IME fix for macOS Chinese input — overrode `inputMethodQuery` to provide cursor rectangle/surrounding text/position to macOS NSTextInputClient; set `StrongFocus` policy and `ImhNone` hints; enhanced `focusInEvent` to force IME reactivation; added `commitString` fallback in `inputMethodEvent`. Warm khaki theme applied to Plugin Manager and Rules Editor dialogs (previously cold blue/gray). Added `PLUGIN_DEV_GUIDE.md` plugin development documentation.
- **v1.3.2** — **User Rules system**: Cursor-like custom context rules — UI rules via Rules Editor dialog (create/edit/delete/enable/disable, stored in `config/user_rules.json`) + file rules from `rules/` directory (`.md`/`.txt` auto-loaded). All enabled rules merged and injected as `<user_rules>` into system prompt. Rules integrated into system prompt construction pipeline.
- **v1.3.1** — **Plugin Hook System**: External community extension architecture — `HookManager` singleton with event registration/dispatch (7 events: before/after request, tool, content, session), `PluginLoader` scanning `plugins/` directory, `PluginContext` API (hooks, tools, buttons, settings, chat cards), external tool registration (AI Function Calling), `PluginManagerDialog` with enable/disable/reload/settings UI, `PluginSettingsPage` with auto-generated forms from schema, decorator API (`@hook`/`@tool`/`@ui_button`), example plugin template, glassmorphism styles, i18n support.
- **v1.3.0** — **Plan mode auto-resume**: Fixed AI prematurely terminating Plan execution. Added `on_plan_incomplete` callback in `agent_loop_stream` — when AI returns pure text but plan has pending steps, injects a "resume" user message with latest plan progress, forcing continuation. Enhanced Plan execution prompt with strict "never stop early" discipline. `update_plan_step` returns richer progress summary (e.g. "3/10 steps completed"). Max 3 resume attempts per session to prevent infinite loops.
- **v1.2.9** — **Update notification & Plan DAG fix**: New `UpdateNotificationBanner` widget — lightweight banner above input area (not in chat flow) with "Update Now" and dismiss buttons. Plan mode DAG architecture diagram now displays fully without height cap (removed 400px `setFixedHeight` limit).
- **v1.2.8** — **Undo snapshot fix**: Fixed container node undo — child nodes now fully restored by calling `createNode` with `run_init_scripts=False` and `load_contents=False`, then recursively restoring children from snapshot. Fixed "Undo All" creating duplicate nodes — removed redundant double-execution in `_undo_all_ops`.
- **v1.2.7** — **PySide2 IME support**: Enabled Chinese input method in `ChatInput` — explicitly set `WA_InputMethodEnabled`, track IME composing state via `_ime_composing` flag, prevent `keyPressEvent` from intercepting IME candidate confirmation.
- **v1.2.6** — **Streaming content fix**: Fixed multi-turn agent loop content sticking together — preserved newline-only chunks in streaming pipeline, auto-injected `\n\n` separators between AI iterations.
- **v1.2.5** — **README & Release update**: Comprehensive README overhaul — documented Plan mode (3 tools: `create_plan`, `update_plan_step`, `ask_question`; interactive PlanViewer with DAG flow diagram), brain-inspired long-term memory system (5 modules: memory store, embedding, reward engine, reflection, growth tracker), bilingual i18n system, updated tool count to 38+, expanded Duojie model list (13 models including Claude, Gemini, GLM, Kimi, MiniMax, Qwen), updated project structure with all new files, and added architecture sections for Plan Mode, Memory System, and i18n.
- **v1.2.4** — **Modern UI: warm khaki theme & compact layout**: Visual refresh — CursorTheme palette shifted to warm khaki tones with pill-style toggles. Header and input area redesigned for compact single-line layout. Provider/model selectors, Web/Think toggles, and overflow menu consolidated into one row. Hidden buttons moved to overflow menu for cleaner appearance.
- **v1.2.3** — **Bilingual i18n system & temperature tuning**: Full internationalization — `i18n.py` module with `tr()` function, 800+ translation entries for Chinese and English. Language toggle in overflow menu with instant UI retranslation (header, input area, session tabs, system prompts). Persistent language preference via QSettings. Temperature parameter tuning for different providers and models.
- **v1.2.2** — **Anthropic Messages protocol adapter & Think switch**: Full Anthropic Messages API compatibility layer for Duojie models (GLM-4.7, GLM-5) — complete message format conversion (system extraction, multimodal images, tool_use/tool_result blocks, strict role alternation), tool definition conversion (OpenAI function → Anthropic input_schema), streaming SSE parser with thinking/text/tool_use delta handling, and non-streaming fallback. New `DUOJIE_ANTHROPIC_API_URL` endpoint and `_DUOJIE_ANTHROPIC_MODELS` registry for automatic protocol routing. **Think switch actually works**: `_think_enabled` flag now controls whether `<think>` block content and native `reasoning_content` are displayed — when Think toggle is off, thinking content is silently discarded instead of being shown. Applies to both XML `<think>` tag parsing and native reasoning fields (`reasoning_content`, `thinking_content`, `reasoning`). **Thinking field unification**: OpenAI protocol branch now checks 3 possible field names for thinking content across different providers. **New models**: `glm-4.7`, `glm-5` added to Duojie provider with 200K context and prompt caching support.
- **v1.2.1** — **Streaming VEX code preview**: New Cursor Apply-style real-time code preview — when AI writes VEX code via `create_wrangle_node` or `set_node_parameter`, a `StreamingCodePreview` widget shows the code being written character-by-character before execution. Built on a new `tool_args_delta` SSE event that broadcasts tool_call argument increments during streaming. Includes partial JSON parser to extract VEX code from incomplete JSON strings. Preview auto-dismissed when tool execution completes and replaced by `ParamDiffWidget`. **AIResponse height fix**: `_auto_resize_content` now counts visual lines via `block.layout().lineCount()` instead of `doc.size().height()`, fixing stale height during streaming. **ParamDiffWidget collapse redesign**: Multi-line diffs default to collapsed with 120px preview window (QScrollArea) instead of fully hidden — users see a preview without clicking.
- **v1.2.0** — **Glassmorphism UI overhaul**: Complete visual redesign — `CursorTheme` palette shifted from VS Code gray (`#1e1e1e`) to deep blue-black (`#0f1019`) with `rgba()` translucent borders and more vibrant accent colors. **AuroraBar**: New streaming animation widget — a 3px silver-white flowing gradient bar on the left side of AI responses during generation, freezing to faint silver on completion. **Input glow**: Sine-wave breathing border animation on the input field while AI is running. **Glass panel shadows**: `QGraphicsDropShadowEffect` on header and input panels for depth. **Agent/Ask mode dropdown**: Replaced dual-checkbox mutual exclusion with a `QComboBox` placed left of the input field, with dynamic color theming via QSS property selectors. **SimpleMarkdown color adaptation**: All inline HTML colors in headings, tables, links, lists, blockquotes updated to match the new blue-black palette. **QSS template rewrite**: 599 insertions / 500 deletions in `style_template.qss` for full theme adaptation.
- **v1.1.4** — **Centralized QSS theme system & font scaling**: Major UI architecture refactor — all inline `setStyleSheet()` calls across 7 files replaced with `setObjectName()` selectors, now controlled by a single `style_template.qss` (1497 lines). New `ThemeEngine` manages QSS template rendering with font-size scaling tokens (`{FS_BODY}`, `{FS_SM}`, etc.). **Font zoom**: `Ctrl+=`/`Ctrl+-` to zoom in/out, `Ctrl+0` to reset, plus "Aa" button in header opens `FontSettingsDialog` with real-time slider preview. Scale preference persisted via `QSettings`. **Dynamic state styling**: Context label, key status, optimize button use QSS property selectors (`[state="warning"]`, `[state="critical"]`) instead of runtime `setStyleSheet` calls. **CursorTheme cleanup**: Removed direct `CursorTheme` imports from `main_window.py`, `session_manager.py`, `chat_view.py` — styles now fully QSS-driven.
- **v1.1.3** — **Updater ETag caching**: Auto-updater now uses HTTP ETag conditional requests — 304 responses don't count against GitHub API rate limits. New `cache/update_cache.json` stores ETag and release data. On 403 rate-limit or network errors, gracefully degrades to cached release data instead of failing. Better version parsing error handling. Removed premature `theme.py` (design tokens not yet integrated).
- **v1.1.2** — **Node layout tools**: New `layout_nodes` tool with 3 strategies — `auto` (smart, uses NetworkEditor.layoutNodes or moveToGoodPosition), `grid` (fixed-width grid arrangement), `columns` (topological depth-based column layout with adjustable spacing). New `get_node_positions` for querying node coordinates. **Layout workflow rule**: System prompt enforces execution order: create nodes → connect → verify_and_summarize → layout_nodes → create_network_box (layout must happen before NetworkBox because fitAroundContents depends on node positions). **Widget flash fix**: `CollapsibleSection` and `ParamDiffWidget` now call `setVisible` after `addWidget` to prevent parentless widget flash-as-window artifacts.
- **v1.1.1** — **English system prompt & bare node name auto-resolution**: System prompt fully rewritten in English for better multi-model compatibility (Chinese reply enforced via `CRITICAL: You MUST reply in Simplified Chinese`). **Bare node name auto-resolution**: New `_resolve_bare_node_names()` post-processor automatically replaces bare node names (e.g. `box1`) in AI replies with full absolute paths (e.g. `/obj/geo1/box1`) using a session-level node path map collected from tool results. Safety rules: only replaces names ending with digits, only when unique path mapping exists, skips code blocks, skips existing path components. **Labs catalog English labels**: Category names in `doc_rag.py` switched to English. **NetworkBox grouping threshold**: Raised to 6+ nodes per box; smaller groups are left ungrouped to reduce clutter.
- **v1.1.0** — **Performance profiling & expanded knowledge**: New `perf_start_profile` / `perf_stop_and_report` tools for precise Houdini perfMon-based cook-time and memory profiling. New `analyze_cook_performance` skill for quick network-wide cook-time ranking and bottleneck detection without perfMon. **Expanded knowledge bases**: 5 new domain-specific knowledge bases — SideFX Labs (301KB, with auto-injected node catalog in system prompt), HeightFields/Terrain (249KB), Copernicus/COP (87KB), MPM solver (91KB), Machine Learning (53KB); knowledge trigger keywords extended from VEX-only to all domains. **Labs catalog injection**: System prompt dynamically injects a categorized Labs node directory so the AI proactively recommends Labs tools for game dev, texture baking, terrain, procedural generation, etc. **Universal node-change detection**: `execute_python`, `run_skill`, `copy_node`, and other mutation tools now take before/after network snapshots to auto-generate checkpoint labels and undo entries — previously only `create_node` / `set_node_parameter` had this. **Connection port labels**: `get_network_structure` and all connection displays now show `input_label` (e.g. `First Input(0)`) alongside the index for clearer data-flow understanding. **Thinking section always expanded**: `ThinkingSection` defaults to expanded and stays open after finalization (user preference). **Obstacle collaboration rules**: System prompt now explicitly forbids the AI from abandoning a plan when encountering obstacles — instead it must pause, describe the blocker clearly, and request specific user action. **Performance optimization guidelines**: System prompt includes 6 common optimization strategies (cache nodes, avoid time-dependent expressions, VEX over Python SOP, reduce scatter counts, packed primitives, for-each loop audit). **Pending ops cleanup**: Chat clear now properly resets the batch operations bar and pending ops list.
- **v1.0.5** — **PySide2/PySide6 compatibility**: Unified `qt_compat.py` layer auto-detects PySide version; all modules import from this single source. `invoke_on_main()` helper abstracts `QMetaObject.invokeMethod`+`Q_ARG` (PySide6) vs `QTimer.singleShot` (PySide2). Supports Houdini 20.5 (PySide2) through Houdini 21+ (PySide6). **Streaming performance fix**: `AIResponse.content_label` switched from `QLabel.setText` (O(n) full re-render) to `QPlainTextEdit.insertPlainText` (O(1) incremental append) — eliminates long-reply streaming stutter. Dynamic height auto-resize via `contentsChanged` signal. Buffer flush threshold raised to 200 chars / 250ms. **Image content stripping**: New `_strip_image_content()` in `AIClient` strips base64 `image_url` from older messages to prevent 413 context overflow; integrated into `_progressive_trim` (level-aware: keeps 2→1→0 recent images) and `agent_loop_auto`/`agent_loop_json_mode` (pre-strip for non-vision models). **Cursor-style image lifecycle**: Only the current round's user message retains images for vision models; all older rounds are automatically stripped to plain text. **@-mention keyboard navigation**: Up/Down arrows navigate the completer list; Enter/Tab select; Escape closes; mouse click and focus-out auto-dismiss the popup. **Token Analytics**: Records now displayed newest-first (reversed order). **DeepSeek context limit**: Updated from 64K→128K for both `deepseek-chat` and `deepseek-reasoner`. **Wrangle class mapping**: System prompt now documents run_over class integer values (0=Detail, 1=Primitives, 2=Points, 3=Vertices, 4=Numbers) for `set_node_parameter`. **Progressive trim tuning**: Level 2 keeps 3 rounds (was 5); level 3 keeps 2 rounds (was 3); `isinstance(c, str)` guard prevents crashing on multimodal tool content.
- **v1.0.4** — **Mixin architecture**: `ai_tab.py` decomposed into 5 focused Mixin modules (`HeaderMixin`, `InputAreaMixin`, `ChatViewMixin`, `AgentRunnerMixin`, `SessionManagerMixin`) for better maintainability. **NetworkBox tools**: 3 new tools — `create_network_box` (semantic color presets: input/processing/deform/output/simulation/utility, auto-include nodes), `add_nodes_to_box`, `list_network_boxes`; `get_network_structure` enhanced with `box_name` drill-in and overview mode that auto-folds boxes to save tokens. **NetworkBox grouping rules**: System prompt requires AI to organize nodes into NetworkBoxes after each logical stage (min 6 nodes per group), with hierarchical navigation guidelines. **Confirm mode**: `AgentRunnerMixin` adds confirmation dialog for destructive tools (create/delete/modify) before execution. **ThinkingSection overhaul**: Switched from `QLabel` to `QPlainTextEdit` with scrollbar, dynamic height calculation matching `ChatInput` approach, max 400px. **PulseIndicator**: Animated opacity-pulsing dot widget for "in progress" status. **ToolStatusBar**: Real-time tool execution status display below input area. **NodeCompleterPopup**: `@`-mention autocomplete for node paths. **Updater refactored**: Now uses GitHub Releases API (not branch-based VERSION file), cached `zipball_url`. **Training data exporter**: Multimodal content extraction (strips images, keeps text from list-format messages). **Module reload**: All Mixin modules added to reload list; `MainWindow` reference refreshed after reload; `deleteLater()` on old window for clean teardown.
- **v1.0.3** — **Agent / Ask mode**: Radio-style toggle below the input area — Agent mode has full tool access; Ask mode restricts to read-only/query tools with a whitelist guard and system prompt constraint. **Undo All / Keep All**: Batch operations bar tracks all pending node/param changes; "Undo All" reverts in reverse order, "Keep All" confirms everything at once. **Deep thinking framework**: `<think>` tag now requires a structured 6-step process (Understand → Status → Options → Decision → Plan → Risk) with explicit thinking principles. **Auto-updater**: `VERSION` file for semver tracking; silent GitHub API check on startup; one-click download + apply + restart with a progress dialog; preserves `config/`, `cache/`, `trainData/` during update. **`tools_override`**: `agent_loop_stream` and `agent_loop_json_mode` accept custom tool lists for mode-specific filtering. ParamDiff defaults to expanded. Skip undo snapshot when parameter value is unchanged.
- **v1.0.2** — **Parameter Diff UI**: `set_node_parameter` now shows inline red/green diff for scalar changes and collapsible unified diff for multi-line VEX code, with one-click undo to restore old values (supports scalars, tuples, and expressions). **User message collapse**: messages longer than 2 lines auto-fold with "expand / collapse" toggle. **Scene-aware RAG**: auto-retrieval query enriched with selected node types from Houdini scene; dynamic `max_chars` (400/800/1200) based on conversation length. **Persistent HTTP Session**: `requests.Session` with connection pooling eliminates TLS renegotiation per turn. **Pre-compiled regex**: XML tag cleanup patterns compiled once at class level. **Sanitize dirty flag**: skip O(n) message sanitization when no new tool messages are added. **Removed inter-tool delays** (`time.sleep` eliminated between Houdini tool executions).
- **v1.0.1** — **Image preview dialog**: click thumbnails to enlarge in a full-size modal viewer. **Stricter `<think>` tag enforcement**: system prompt now treats missing tags as format violations; follow-up replies after tool execution also require tags. **Robust usage parsing**: unified cache hit/miss/write metrics across DeepSeek, OpenAI, Anthropic, and Factory/Duojie relay formats (with one-time diagnostic dump). **Precise node path extraction**: `_extract_node_paths` now uses tool-specific regex rules to avoid picking up parent/context paths. **Multimodal token counting**: images estimated at ~765 tokens for accurate budget tracking. **Duojie think mode**: abandoned `reasoningEffort` parameter (ineffective), relies on `<think>` tag prompting only. Tool schema: added `items` type hint for array parameter values.
- **v1.0.0** — **Vision/Image input**: multimodal messages with paste/drag-drop/file-picker, image preview with thumbnails, model-aware vision check. **Wrangle run_over guidance** in system prompt (prevents wrong VEX execution context). **New models**: `gpt-5.3-codex`, `claude-opus-4-6-normal`, `claude-opus-4-6-kiro`. **Proxy tool_call fix**: robust splitting of concatenated `{...}{...}` arguments from relay services. **Legacy module cleanup** on startup.
- **v0.6.1** *(dev)* — Clickable node paths, token cost tracking (tiktoken + per-model pricing), Token Analytics Panel, smart parameter error hints, streamlined `verify_and_summarize` (built-in network check), duplicate call dedup, doc-check error suggestions, connection retry with backoff, updated model defaults (GLM-4.7, GPT-5.2, Gemini-3-Pro)
- **v0.6.0** *(dev)* — **Houdini Agent**: Native tool chain, round-based context trimming, merged `get_node_details` into `get_node_parameters`, Skills system (8 analysis scripts), `execute_shell` tool, local doc RAG, Duojie/Ollama providers, multi-session tabs, thread-safe tool dispatch, connection retry logic
- **v0.5.0** *(dev)* — Dark UI overhaul: dark theme, collapsible blocks, stop button, auto context compression, code highlighting
- **v0.4.0** *(dev)* — Agent mode: multi-turn tool calling, GLM-4 support
- **v0.3.0** *(dev)* — Houdini-only tool (removed other DCC support)
- **v0.2.0** *(dev)* — Multi-DCC architecture
- **v0.1.0** *(dev)* — Initial prototype

</details>

## Star history

<a href="https://star-history.com/#Kazama-Suichiku/Houdini-Agent&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date&theme=dark">
    <img alt="Star history" src="https://api.star-history.com/svg?repos=Kazama-Suichiku/Houdini-Agent&type=Date" width="640">
  </picture>
</a>

## Author

KazamaSuichiku

## License

MIT
