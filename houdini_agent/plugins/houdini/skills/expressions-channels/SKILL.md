---
name: expressions-channels
description: 'Parameter expressions, channel references, keyframes and CHOP channel processing in Houdini 21 — HScript globals ($F, $FF, $T, $FPS, $HIP, $OS, $JOB …), ch()/chs()/chf() references, geometry functions point()/prim()/detail()/npoints(), math helpers fit/fit01/clamp/rand/noise/smooth, backticks in string parms, Python expressions (hou.pwd(), hou.frame()), keyframes with slopes/accel and segment functions (linear(), bezier(), cubic(), constant(), ease(), cycle()), and CHOP networks that export channels back to parameters (Noise / Lag / Spring / Filter CHOPs, Channel SOP, export flag). Every function, node and HOM name is verified against Houdini 21.0. Use for expression, $F, ch(), channel reference, procedural animation, keyframe, slope, bezier, cycle animation, wiggle, noise on a parameter, CHOP, export to parameter, motion FX tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0. Expressions go through set_parm_expression (language hscript | python), keys through set_keyframes; anything more (segment functions, accel, CHOP flags) through execute_python with HOM.'
---

# Expressions, channels & CHOPs (Houdini 21)

Three ways to make a parameter change over time, cheapest first:

1. **Expression** — a formula in the parm (`set_parm_expression`). Procedural, no keys. HScript by default; Python per parm.
2. **Keyframes** — values at frames with interpolating segment functions (`set_keyframes`, or HOM for slopes / functions).
3. **CHOP network** — generate or filter whole channels (noise, lag, spring, smoothing), then *export* them onto parameters.

Always set expressions on a **single component** (`tx`, `sizey`, `radx`), never on the tuple name (`t`, `size`) — the tool rejects tuple names and tells you the component names.

## HScript globals (verified, `network/expressions` help)

| Variable | Meaning |
|---|---|
| `$F` / `$FF` | Current frame (integer) / float frame. For sub-frame-precise math prefer `$T * $FPS + 1` |
| `$T` | Time in seconds = ($F-1)/$FPS |
| `$FPS`, `$FSTART`, `$FEND`, `$NFRAMES` | Playback rate and global frame range |
| `$RFSTART`, `$RFEND` | Visible playbar sub-range |
| `$HIP`, `$HIPNAME`, `$HIPFILE`, `$JOB`, `$HOME`, `$HFS` | Scene dir, scene name w/o extension, full scene path, project dir, home, install dir |
| `$OS` | Name of the current node (handy in file paths) |
| `$PI`, `$E` | Constants |
| `$CH`, `$IV`, `$OV`, `$IM`, `$OM`, `$IT`, `$OT` | Inside keyframe segment expressions: channel name, in/out value, in/out slope, segment start/end time |
| `$N`, `$NRENDER` | Inside ROPs: frame being rendered, frame count |

Node-local variables (`$PT`, `$TX`, `$CY` …) exist only on the nodes that document them; in modern networks prefer `@ptnum`, `@P.x` syntax inside HScript or move the logic into a wrangle (see vex-language skill).

## HScript expression functions you will use

```hscript
ch("tx")                      # parm on this node
ch("../ctrl/amp")             # relative path to a sibling node's parm
ch("/obj/geo1/xform1/ry")     # absolute path
chs("../file1/file")          # string parm value
chf("../ctrl/amp", 1)         # parm evaluated at frame 1 (rest/freeze values)
chramp("../ctrl/ramp", $F/100, 0)   # sample a ramp parm (0..1 position, component)

point("../scatter1", 0, "P", 1)     # point 0, attribute P, component 1 (Y)
prim("../grid1", 3, "Cd", 0)        # primitive attribute component
detail("../measure1", "area", 0)    # detail attribute component
details("../attribcreate1", "name") # string detail attribute
npoints("../scatter1")   nprims("../grid1")
bbox("../box1", D_YMAX)  centroid("../box1", D_X)

fit($F, 1, 100, 0, 1)    fit01(rand($F), 0.5, 2)    clamp(ch("amp"), 0, 1)
smooth($F, 12, 55)       # 0..1 ease ramp between frames 12 and 55
rand($F)                 # 0..1, constant per frame
noise($T*2, 0, 0)        # smooth 3D lattice noise; scale inputs for frequency
sin($T*360) * 0.5        # HScript trig takes DEGREES
if($F < 50, 0, 1)        # all branches are evaluated
```

Notes: `fit`/`fit01` clamp to the new range. `point()` and friends read the **cooked** geometry of another node — avoid referencing the node's own output (dependency loop). `bbox`/`centroid` take `D_XMIN … D_ZMAX`, `D_XSIZE`, `D_X`, `D_Y`, `D_Z` constants. Multi-line HScript expressions use `{ …; return x; }` blocks.

## String parameters and backticks

String parms are text: variables expand, but **expressions need backticks**:

```text
$HIP/geo/$HIPNAME.$OS.$F4.bgeo.sc        # $F4 = frame padded to 4 digits
$HIP/render/shot_`padzero(3, ch("../ctrl/version"))`.$F4.exr
`chs("../ctrl/assetdir")`/tex/diffuse.png
```

To check the evaluated string run `hou.text.expandString("$HIP/$F4")` or `node.parm("file").eval()` via `execute_python`.

## Python expressions

`set_parm_expression(..., language="python")`. The body is evaluated as a Python expression (a multi-line body needs an explicit `return`). Handy names: `hou.pwd()` (this node), `hou.frame()` / `hou.time()`, `hou.ch("../ctrl/amp")`, `hou.evalParm("../ctrl/amp")`, `hou.pwd().inputs()[0].geometry()` for input geometry.

```python
hou.pwd().parm("sizey").eval() * 0.5 + hou.frame() * 0.01
len(hou.pwd().inputs()[0].geometry().points())
```

Use Python only when HScript cannot do it (dicts, string logic, HOM queries); it is slower. Read an existing parm's state with `parm.expression()`, `parm.expressionLanguage()` (`hou.exprLanguage.Hscript` / `hou.exprLanguage.Python`). `parm.deleteAllKeyframes()` removes an expression as well as keys; `parm.revertToDefaults()` resets the value.

## Keyframes

`set_keyframes(node_path, parm_name, keys=[{frame, value, slope?}], clear_existing)` creates `hou.Keyframe`s. Without an explicit function each key gets the default segment function (`bezier()` in H21, verified), so values ease through keys with automatic slopes.

For segment functions, in-slopes, acceleration or cycling use `execute_python`:

```python
p = hou.parm("/obj/geo1/xform1/ty")
p.deleteAllKeyframes()
k = hou.Keyframe(); k.setFrame(1);  k.setValue(0);  k.setExpression("linear()")
p.setKeyframe(k)
k = hou.Keyframe(); k.setFrame(24); k.setValue(2);  k.setExpression("bezier()")
k.setInSlope(0.0); k.setSlope(0.0)       # flat tangents (ease in/out)
k.setAccel(0.3)                          # tangent weight (bezier)
p.setKeyframe(k)
k = hou.Keyframe(); k.setFrame(48); k.setValue(0); k.setExpression("cycle(1, 48)")
p.setKeyframe(k)                         # segment after frame 48 repeats 1-48
```

Segment functions (expression of the key that **starts** the segment): `constant()` (step / hold), `linear()`, `bezier()` (slopes + accel), `cubic()` (slopes, no accel), `ease()` / `easein()` / `easeout()`, `spline()` (passes through key values), `qlinear()` (quaternion, for rotations), `cycle(f1, f2)` / `cycleoffset(f1, f2)` (cumulative), `repeat(f1, f2)`. Inspect with `[(k.frame(), k.value(), k.expression()) for k in p.keyframes()]`. Other useful HOM: `p.keyframesInRange(a, b)`, `p.deleteKeyframeAtFrame(f)`, `p.setKeyframeExtrapolation(...)`, `hou.playbar.setFrameRange(1, 240)`, `hou.playbar.setPlaybackRange(1, 240)`, `hou.setFps(24)`, `hou.setFrame(f)`.

String parms take `hou.StringKeyframe` (value via `setExpression`).

## CHOPs: channel processing → export

CHOP nodes live in a CHOP network: `/ch` (global) or a local `chopnet` (OBJ or SOP level). A CHOP with its **export flag** on writes each of its channels to `<export prefix>/<channel name>`; the parameter turns orange and its value comes from the CHOP.

| Node | Use | Key parms |
|---|---|---|
| `chop/channel` | Hand-built channels (name + value multiparm) | `numchannels`, `name0`, `value0`, `range`, `start`, `end`, `rate` |
| `chop/fetch` | Read existing parameter animation into CHOPs | `nodepath`, `path` (parm pattern), `range` |
| `chop/noise` | Procedural noise channel | `function` (sparse / perlin / harmonic / brownian …), `seed`, `period`, `amp`, `channelname`, `range` |
| `chop/wave` | Sine/square/ramp waves | |
| `chop/math` | Add/multiply/remap channels or inputs | `chanop`, `chopop`, `gain`, `postoff`, `fromrange`, `torange` |
| `chop/filter` | Smooth / despike | `type` (gauss / box / despike …), `width`, `passes` |
| `chop/lag` / `chop/spring` / `chop/jiggle` | Follow-through, overshoot, springy secondary motion | `lag`, `overshoot` / `springk`, `dampingk` / `stiff`, `damp` |
| `chop/cycle`, `chop/trim`, `chop/resample`, `chop/timeshift` | Loop, cut, retime | |
| `chop/object` | Object transforms as channels (world/relative) | `targetpath`, `compute` |
| `chop/geometry` | Point attributes of a SOP as channels | `soppath`, `method`, `attribscope` |
| `chop/export` | Explicit export to a node/parm pattern | `nodepath`, `path`, `channels` |
| `chop/null` | Output to export / reference | |

Every generator/filter CHOP shares `range` (full / frame / user), `start`, `end`, `rate`, `units` and the `export` (Export Prefix) parm.

Recipe — noise on an object's Y translation (verified in 21.0):

```python
cn = hou.node("/obj").createNode("chopnet", "motion")
nz = cn.createNode("noise", "wiggle")
nz.parm("channelname").set("ty"); nz.parm("amp").set(0.2); nz.parm("period").set(0.5)
# A) export: the channel replaces the parm value
nz.parm("export").set("/obj/geo1")    # channel "ty" -> /obj/geo1/ty
nz.setExportFlag(True)
# B) or keep the parm's own value and add the CHOP via expression (export flag off):
# set_parm_expression /obj/geo1 ty  ->  1.0 + chop("/obj/motion/wiggle/ty")
```

An exported channel **replaces** the value (keys and expressions on that parm are overridden while the flag is on). To *add* to existing animation use variant B, or bring the animation in with `chop/fetch` from a *different* source parm — fetching the same parm you export to creates a feedback loop. `node.isExportFlagSet()` checks the flag; turning it off restores the parm's own value.

Geometry round-trip: `chop/geometry` (`soppath`) turns point attributes into channels; process them (filter, lag); the **Channel SOP** (`channel`, parms `choppath`, `method`, `attscope`, `chanscope`) writes them back onto points. Good for smoothing jittery point animation.

## Agent workflow

1. `get_node_parameters` to find the exact component name and current value/expression.
2. Set with `set_parm_expression` / `set_keyframes`; the tool returns the value at the current frame — check it is sensible.
3. Verify motion at 2–3 frames: `execute_python` with `hou.setFrame(f); parm.eval()`, or `capture_viewport` after setting the frame.
4. For anything more than one or two parms (rigs of expressions), put controls on a null or spare parms and reference them with `ch()` so the user can tune one place.

## Pitfalls

- HScript `sin`/`cos` use degrees; Python `math.sin` uses radians.
- `ch("x")` on a missing parm silently returns 0 — check paths (a misspelt relative path is the #1 bug).
- `$F` is an integer frame: motion blur / substeps need `$FF` or `$T`.
- Backticks only work in **string** parms; in numeric parms just write the expression.
- Keyframes + expression: `setExpression` on a keyed parm replaces the current key's segment expression, not the whole animation. Use `deleteAllKeyframes()` first when switching approach.
- Export conflicts: two CHOPs exporting to the same parm — only one wins. Turn off stale export flags.
