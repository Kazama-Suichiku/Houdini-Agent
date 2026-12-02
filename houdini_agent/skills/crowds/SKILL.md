---
name: crowds
description: Houdini crowds reference — agent primitives (definition/rig/shapes/clips), crowd setup SOPs, crowd solver DOPs, terrain adaptation, per official SideFX docs. Use for crowd simulation, agent agents, agentprim tasks, or motion-clip playback on agents.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: Agent primitives + crowd solver (DOP); agent SOP family
---

# Crowds Reference (SideFX official)

Crowds = agent primitives (packaged character: rig + shapes + animation
clips) + state-machine crowd solver in DOPs + setup SOP family.

## Agent primitive anatomy

An agent is ONE packed primitive carrying:

- **Agent Definition** (shared, cached): rig (skeleton transforms), shape
  library (skinned meshes), layers (render/collision/proxy combos),
  animation clips, metadata, transform groups.
- Instances reference the definition by path — thousands of agents share it
  (memory-cheap).
- Definition files cached to disk via `agentdefinitioncache` SOP
  (`.hda`-style folders per agent type).

## Setup SOP family (all `agent*` prefixed)

| SOP | Purpose |
|---|---|
| `agent` | Create agent primitive from skeleton+shape (or empty) |
| `kinefx::agentfromrig` / `apex::packcharacter` | Build agents from KineFX rigs / APEX characters |
| `agentlayer` / `agentcollisionlayer` / `agentproxy` | Add render/collision/proxy layers |
| `agentedit` / `agenttransformgroup` / `agentlookat` | Edit defs; transform groups (gear slots); head-look |
| `agentprep` | Add common attrs (height/speed etc.) for simulation |
| `agentclip` / `agentclipproperties` / `agentcliptransitiongraph` | Add/manage animation clips + transition graphs (locomotion state machines) |
| `agentrelationship` | Parent/child (rider+mount) |
| `agentterrainadaptation` / `kinefx::adapttoterrain` | Leg/foot conform to terrain, anti-foot-slide |
| `agentconfigurejoints` | Joint rotation limits |
| `agentunpack` / `kinefx::agentanimationunpack` / `kinefx::agentcharacterunpack` | Extract geometry/skeleton/anim back out |
| `agentconstraintnetwork` | Constraint networks for limbs |
| `agentmetadata` / `agentdefinitioncache` | Custom data; disk cache of definitions |
| `agentproxy` | Simple proxy geometry per agent |

## Crowd simulation (DOP)

- Crowd setup: **Crowd Source** (`crowdsource` SOP: agents + initial
  states) feeding a `dopnet` with **Crowd Solver** (`crowdsolver` DOP: state
  machine + steering + physics), `crowdtrigger` / `crowdstate` /
  `crowdtransition` DOPs.
- States reference animation clips on the agents; transitions via
  **Triggers** (proximity, height, speed, expression, manual, PSource events).
- Steering: avoidance forces, path/terrain following; applies
  `agentterrainadaptation` output for foot placement.
- Import back to SOPs via `dopimport` SOP for render;
  crowds render procedurals exist for Karma (see run_skill("solaris-usd")
  procedurals — farm-side expansion without baking).

## Rigs and animation sources

- Skeletons from KineFX (run_skill("kinefx")) or FBX import; clips from real mocap
  or motionclip extracts.
- APEX characters pack into agents via `apex::packcharacter` — the modern
  authoring path (H20+).
- Transition graphs need paired clips with compatible root motion; property
  naming conventions from `agentprep`.

## Agent-relevant cautions (project)

- Agent definitions are SHARED — editing one agent's layer/clip mutates all
  instances referencing that definition; duplicate the definition first
  (`agentdefinitioncache` to a new folder) for per-agent variation.
- Crowd sims are frame-dependent like all DOPs (see run_skill("dop-simulation")
  caching/reset semantics); `crowdsolver` cache-to-disk via File Cache on
  imported agents afterwards.
- Analysis skills on packed agents: geometry() shows only the packed prim —
  unpack first (`agentunpack`) for shape inspection.

## Cross-references

- Crowds book: sidefx.com/docs/houdini/crowds/ (intro, agents, solver,
  triggers, states, vexpressions for crowd VEX)
- Agent SOP pages: nodes/sop/agent*.html
- Karma crowd procedural: solaris/houdini_crowd_procedural.html
