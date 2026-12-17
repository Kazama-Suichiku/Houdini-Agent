---
name: community-thread
description: Drafting a post for the Houdini Agent community forum (houdini-agent.com/community) with community_draft_thread — asking for help with a problem, or sharing a tip, tutorial or result. The user reviews and can edit the draft on a confirmation card; nothing is posted until they click 发帖. Use only when the user asks to post, ask the community, or share something there; never post on your own initiative.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
---

# Drafting a community post

The forum is public. `community_draft_thread` only checks the draft and shows a card in the chat; the user
can change the category, title, body and tags and drop images or attachments, then clicks 发帖. Images and
attachments are uploaded only then. Load the tool with `tool_search("select:community_draft_thread")`.

Only call it when the user asks ("把这个问题发到社区求助", "分享到社区"). Don't offer to post unprompted, and
never call it twice for the same request: if the card is waiting, tell the user to confirm on it.

## Pick the category
- **question** 提问求助: something doesn't work and the user wants help.
- **share** 分享与教程: a technique, workflow or tutorial.
- **works** 作品讨论: discussing a published community work (publishing a work itself is `community-publish`).
- **feedback** 建议与反馈: suggestions or bug reports about Houdini Agent.

## Write the post (in the user's language)
- **Title** (5–120 characters): the concrete problem or topic, e.g. "Vellum 布料在碰撞体边缘一直抖". Not "求助" or "有个问题".
- **Body** (Markdown, no HTML): for a question —
  1. what the user wants to achieve;
  2. what was tried (nodes, key parameter values, code), from this conversation and the scene;
  3. the actual result, with error messages quoted verbatim in a code block;
  4. versions (Houdini / UE / Blender / Unity, renderer, OS if relevant).
  For a share: what it does, the steps, the key settings, and the result.
- **Tags** (≤5): lowercase English, digits or `-` (vellum, pyro, vex, karma).
- **Images** (≤9, PNG/JPG/GIF/WebP, ≤5 MB each): a viewport capture or render usually helps
  (`capture_viewport(output_path=...)`). List the paths in `images` and place them in the body with
  `![说明](<that path>)`; unplaced images are appended at the end.
- **Attachments** (≤5): only files the user agrees to share (.hip, .hda, .zip …). Ask before attaching scene files.

Leave out API keys, tokens, local user names and private paths; describe paths generically
(`$HIP/geo/cloth.bgeo.sc`).

## After the card
- Card waiting: end the turn and tell the user to check the draft and click 发帖.
- Posted: the result has the thread link; share it. Replies arrive as notifications in the 社区 panel.
- Cancelled: acknowledge and move on; don't redraft unless asked.
