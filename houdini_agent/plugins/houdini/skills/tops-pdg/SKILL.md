---
name: tops-pdg
description: PDG/TOPs reference — TOP networks for batch/farm task graphs, work items, schedulers (local/SG/HQueue), wedging, key TOP node families (ROP Fetch, HDA Processor, File Cache TOPs, partitioners), per official SideFX docs. Use for batch processing, render farms, wedged variations, or automating repeated cooks.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: TOP context (/task); PDG engine; Local scheduler built-in
---

# TOPs / PDG Reference (SideFX official)

TOPs = task networks in `/task` built from **work items** — PDG evaluates the
graph, schedules cooks (local machine or farm), tracks outputs on disk.

## Core concepts

| Concept | Meaning |
|---|---|
| Work item | Unit of work with attributes + output files |
| Generator | Creates work items (ropfetch, hdaprocessor, wedges, range-style) |
| Processor | Transforms items (attribwrap-style TOPs, partitioners) |
| Partitioner | Groups items (by attribute/index/combination) — upstream of batch ops |
| Scheduler | WHERE items run: `localscheduler` (default) / `deadlinescheduler` / `hqueuescheduler` / `tractorscheduler` / `pythonscheduler` etc. |
| Cook state | Waiting → Cooking → Cooked/Failed/Canceled; dirty-tracking on param changes |

## Key node families

- **Render/output**: `ropfetch` (cook any ROP node per work item — geometry,
  karma, ifd), `ropgeometry`-style, `labs::ropkarma` (Labs Karma with
  versioning/wedging).
- **HDA batch**: `hdaprocessor` — cooks an HDA in hython per work item with
  parameter values from item attrs (Object/SOP/COP2/LOP assets).
- **Caching**: `labs::topfilecache` (TOP) / `labs::filecache` (SOP) + filter/partitioner
  trio (filecachefilter, filecachepartitioner) — the Labs sim-cache-on-TOPs
  workflow.
- **Wedges**: `wedge`-family (parameter sets across items — variation
  studies; wedge attributes drive downstream nodes).
- **Data**: `attributecreate` / `attributefromparameters` / `attributecopy`
  TOPs, `filterbyexpression` / `filterbyattribute` / `filterbyrange`, `labs::filter_by_value`,
  `labs::cut_geometry_to_partitions`, `labs::data_diff`,
  `labs::concatenate_text`, `labs::extract_image_metadata`,
  `labs::generate_from_imageplanes`, `labs::archive_project` (collect+archive
  HIP dependencies).
- **Control**: `switch` TOP, `feedbackbegin` / `feedbackend` (iteration),
  `waitforall`, `pythonscript` / `pythonprocessor`, remote graphs (`remotegraph`).

## Schedulers & farms

- `localscheduler`: max runnings, per-item shell; everything else needs farm
  scheduler nodes + plugin config (Deadline/HQueue/Tractor).
- Work item **outputs** must be deterministic paths (`@pdg_output` style
  tokens in paths) — farm workers need shared mounts or
  transfer/`filecopy` TOP handling.
- `HUD`/reporting: PDG graph UI shows per-item state; failures re-queue by
  marking dirty; `Retry` semantics per scheduler.

## Agent-relevant cautions (project)

- Cooking TOP graphs from tools blocks like any DOP cook — prefer small test
  graphs first, then full range via background (`Save to Disk in
  Background`-style patterns in File Cache TOPs).
- TOP nodes live in `/task` networks — bridge tools work with full paths
  (`/task/topnet1/ropfetch1`); `get_network_structure` covers TOP nets.
- Work item attrs are read via TOP-specific expressions (`@attr`, `pdg_*`);
  VEX/parm-style `$` vars mostly don't apply inside TOP params.
- Failure loops: a failed item dirties downstream — fix the ROOT cause
  rather than re-cooking blindly (repeat-failure protection in this app
  applies to tool calls, not TOP retries).

## Cross-references

- TOPs book: sidefx.com/docs/houdini/tops/ (executing tasks with PDG)
- Node pages: nodes/top/ (generators, partitioners, schedulers)
- PDG service manager / farm setup: tops/service manager pages
- Labs TOP helpers: run_skill("labs-nodes") (TOPs section)
