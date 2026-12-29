---
name: community-publish
description: Publishing a tool the user built with the agent to the Houdini Agent community (houdini-agent.com/community) — gathering what it does and how to use it, capturing images / turntables / screenshots, exporting the HDA, .hip or UE assets to attach, writing a self-contained introduction page from the template (sandboxed iframe rules), and the community_create_draft / community_prepare_publish / community_prepare_update / community_my_posts tools. Use when the user wants to publish, share, post or update their work on the community.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
---

# Publishing to the Houdini Agent community

A post is an introduction page (HTML written by you, with images, video, small scripts) plus downloadable
project files. People browse, like, comment and report "works / does not work". Publishing is public, so
the user always confirms: you prepare a draft, `community_prepare_publish` shows a confirmation card with a
live preview, and nothing is uploaded until the user clicks 发布 on it. It goes public as soon as it is uploaded.

Only publish when the user asks to. Load the tools with `tool_search("select:community_create_draft,community_prepare_publish,community_prepare_update,community_my_posts")`.

## Workflow
1. **Understand what you are publishing.** Read back what was built in this conversation and the scene
   (`get_network_structure`, `get_node_parameters`, the HDA's parameter interface, scene panels). Collect:
   what it makes, the inputs it expects, the parameters that matter (name, effect, default / range), how to
   install and use it, requirements (Houdini / UE version, licence, plugins, Labs). Ask the user only for
   what you cannot find out (e.g. the title they want, or whether a file may be shared).
2. **Create the draft:** `community_create_draft(slug="stone-wall-generator")`. It returns the draft folder:
   `site/index.html` (a copy of the template), `site/` for media, `files/` for downloads.
3. **Capture media into `site/media/`** (make the folder; JPG for stills, ≤1920 px wide, a few hundred KB each):
   - Houdini viewport: `capture_viewport(output_path="<draft>/site/media/overview.jpg", width=1600, height=900,
     camera=...)`. Frame the result first; hide helper geometry.
   - Lit renders and turntables: `run_skill('render-preview')` (Karma / OpenGL ROP, auto-framed camera,
     turntable rig), render to `site/media/`. A turntable can be an MP4 (encode the frames with ffmpeg via
     `execute_shell` if it is installed; H.264, `-pix_fmt yuv420p`, ≤20 MB) or a frame sequence scrubbed with a
     range slider (no encoder needed, 24–36 JPGs).
   - Before / after: two captures with the same camera, e.g. the input geometry and the result.
   - Meshy assets: `meshy_library_view` gives local image paths; copy the ones you use.
   - Unreal: `ue_capture_viewport` lets you check a view; to save a file, run
     `unreal.AutomationLibrary.take_high_res_screenshot(1920, 1080, "<path>.png")` through the UE Python tool, then copy it in.
   - Cover for the list page: `site/cover.jpg` (or .png / .webp), 16:9, about 1280×720, the most telling image.
   - Look at what you captured (`read_image`) and redo shots that are dark, empty or badly framed.
4. **Export the project files into `files/`** (≤10 files, ≤200 MB each). Every account has a storage quota
   for all its posts together (2 GB on a free account) and downloaders spend their monthly allowance, so keep
   files lean: no caches that can be re-cooked, no unused textures. The confirmation card shows the space left.
   - HDA: `save_as_hda(..., hda_path="<draft>/files/<name>.hda", install=false)` writes the asset without
     changing the user's network (see `run_skill('hda-authoring')` for a clean interface first: labels,
     ranges, help). Prefer an HDA over a .hip when the tool is one node.
   - Scene: save the .hip only with the user's agreement (`save_hip()` with no path), then copy the file into
     `files/`. Do not `save_hip(file_path=<draft>)`: that re-points the user's session to the copy. If the
     scene reads textures or caches from `$HIP`, zip them together with the .hip.
   - Unreal: `ue_save`, then zip the relevant `Content/` folders or exported `.uasset` / `.fbx` files.
   - Anything big or many small files: one `.zip`. Never attach executables, caches you can regenerate, or
     files with credentials.
5. **Write the page:** edit `site/index.html` (rules below). Replace every `{{...}}` placeholder, delete the
   sections you have no content for, keep it honest (only claim what you verified).
6. **Prepare the publication:** `community_prepare_publish(draft="stone-wall-generator", title=…, summary=…,
   tags=[…], app="houdini")`. It validates the draft (sizes, file count, broken or local paths, leftover
   placeholders, secrets) and returns clear errors to fix. It fills provenance itself (agent version, host app
   and version, scene name, tools used in this conversation). On success the card is shown and the call waits
   for the user: the result (post URL, pending review or published) comes back as the tool result, or later as
   a new message if the user takes long. Do not call it twice for the same draft and do not poll.
7. Updating: `community_my_posts` lists the user's posts and ids; edit the same draft and call
   `community_prepare_update(post_id=…, draft=…, title=…, summary=…)`. `meta_only=true` changes only the title,
   summary and tags. The bundle is replaced as a whole; download counts are kept per file name.

## Page rules (the page runs in a sandboxed iframe)
- Self-contained: CSS and JS inline or in `site/`; reference files with relative paths (`media/hero.jpg`).
  External `https:` images / fonts load, but prefer local copies.
- No local absolute paths (`C:\…`, `file:///`, `/Users/…`) and no secrets (API keys, tokens, emails you
  were not asked to publish). The validator rejects them.
- Sandboxed without same-origin: scripts run, but `localStorage`, `sessionStorage`, cookies and
  `indexedDB` are unavailable (wrap any use in try/catch or avoid it), and calls to houdini-agent.com APIs
  fail. Do not link to the attached files from the page; downloads are on the post page around it.
- Interactive is welcome: before / after slider, parameter sliders driving a preview (frame sequences,
  canvas, CSS), `<video autoplay muted loop playsinline>`, tabs. Keep it fast: ≤150 MB and ≤500 files in `site/`.
  Encode videos for the web (H.264, ≤1080p, about 4 Mbps, index at the front of the file) and give each one a poster image;
  a high-bitrate render output keeps buffering for viewers.
- Look and tone: the template matches houdini-agent.com (cream background, serif headings, coral accent
  `#E85D3A`, dark mode via `prefers-color-scheme`). Keep its structure: hero (title, one-paragraph pitch,
  tags, hero media) → what it does → before / after → gallery → inputs and parameters table → how to use
  (numbered) → files and requirements. Write in the user's language; short sentences; no marketing filler.
- Title ≤80 characters, summary ≤140 (one sentence), ≤6 tags in lowercase `[a-z0-9-]` (e.g. terrain, hda,
  procedural, scatter, unreal).

The template is in this skill folder: `template.html` (copied for you by `community_create_draft`; read it
with `run_skill('community-publish', {'resource': 'template.html'})` if you need it again).
