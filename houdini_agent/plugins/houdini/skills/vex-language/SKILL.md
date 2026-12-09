---
name: vex-language
description: VEX language reference for Houdini wrangles — @attribute binding syntax with type prefixes, known-attribute auto-cast table, three-geometry-copies semantics, geometry creation/traversal functions, and the official error-message table. Use when writing any VEX snippet (attribwrangle / volumewrangle / pointwrangle / DOP wrangles).
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: VEX runs in the CVEX context inside wrangle snippet parameters
---

# VEX Language Reference (SideFX official)

VEX is C-based, compiled (vcc), runs near C speed, threaded/parallel.
Snippets run per element (point/prim/vertex/voxel per the node type) in the
**CVEX context**. Authoritative pages: vex/snippets.html · vex/lang.html ·
vex/geometry.html · vex/functions/.

## Binding syntax — `@` attributes

`@name` reads/writes the attribute on the current element. Unknown attributes
are assumed **float**; prefix a type character the FIRST time you reference:

| VEX type | Syntax | | VEX type | Syntax |
|---|---|---|---|---|
| float | `f@name` | | matrix2 | `2@name` |
| int | `i@name` | | matrix3 | `3@name` |
| vector2 | `u@name` | | matrix (4×4) | `4@name` |
| vector | `v@name` | | string | `s@name` |
| vector4 | `p@name` | | dict | `d@name` |
| arrays | `i[]@name = neighbours(0, @ptnum);` | | | |

**Known attributes auto-cast** (no prefix needed): vectors `@P @Cd @N @v @vel
@force @accel @rest @torque @up @uv @w @scale @center @dPdx/@dPdy/@dPdz`;
vector4 `@orient @rot @backtrack`; ints `@id @ptnum @primnum @vtxnum @elemnum
@numpt @numprim @numvtx @numelem @nextid @pstate @ix/@iy/@iz @resx/@resy/@resz
@group_*`; strings `@name @instance`.

- Declaration with default (must start the line, constant RHS only —
  `vector @up = {0,1,0};` ok, `set(...)` / `1/area` are **errors**). After
  declaration, plain `@up` works.
- Group membership: `@group_<name>` virtual int attribute — read (==1) or
  write (1 = add, 0 = remove) the current element's membership.
- Implicit globals (no `$`): `@Time` ($T), `@Frame` ($FF), `@TimeInc`
  (1/$FPS), DOP-only `@SimTime`/`@SimFrame`.
- Volume wrangle: `@<volume_name>` binds a volume layer (`@height`, `@mask`…);
  extras `@center`, `@dPdx/dy/dz`, `@ix/@iy/@iz`, `@resx/@resy/@resz`.
- Other inputs: `v@opinput1_P` reads the matched element on input 1 (0-based
  numbering, matched by the node's "Attribute to Match"). **Auto-cast does NOT
  work with `opinputN_` — always write the prefix.**

## Three copies of geometry (why reads and writes don't mix)

- **input geometry** — read via `point(0, …)`, `primuv(0, …)` etc.
- **current geometry** — the `@foo` bound variables.
- **output geometry** — written by `setpointattrib(0, …)` / `addpoint(…)`.

Consequences (official): `point()` reads never show your `@foo =` writes;
`setpointattrib` **overrides** bound-variable writes; all writes queue and
apply after the whole iteration (lock-free determinism). Prefer bound
variables for the current element — `setattrib` only for OTHER elements (and
use `mode="add"` when multiple source points write the same target).

## Geometry creation / removal

`addpoint(geoself(), {0,1,0})` → int pt; `addprim(geoself(), "poly"|"polyline")`
→ int prim; `addvertex(geoself(), prim, pt)` — a poly with points but no
vertices will likely crash. Removal: `removepoint` / `removeprim`. Groups:
`setpointgroup` / `setprimgroup`. Intrinsics: `setprimintrinsic` (e.g. sphere
transforms). Traversal/topology: `vertexpoint`, `pointvertex`, `vertexprim`,
`vertexprimindex`, `primvertexcount`, `neighbours(0, @ptnum)`, `pointprims`,
`primpoints`.

## Language rules

- Every statement ends with `;`.
- Trig functions take **radians**.
- Vector literals `{…}` take only constants — varying values need `set()`:
  `x = set(0, @y, 0);` (`{0, @y, 0}` is a syntax error).
- `rand()` on a vector variable produces vector noise — cast `float(...)` for
  scalar use.
- `$F`-style HScript globals don't exist; use `@Frame`/`@Time`. `$F` in a
  snippet evaluates once but the node won't be time-dependent → won't animate.
- User functions: standard VEX function syntax inside the snippet.
  `#include` lines are hoisted out of the generated function. `math.h` is
  auto-included (M_PI, M_E, …).
- Structs can't be defined inside the function — wrap in `#outer // {` …
  `#endouter // }` to hoist.
- Early exit: `return;` mid-snippet.

## Run-over / class mapping (wrangle node parameter)

`0=Detail` (no per-element bindings; use Detail-wrangle for global work with
`addpoint`/`addprim`), `1=Primitives` (`@primnum`), `2=Points` (`@ptnum`),
`3=Vertices` (`@vtxnum`). Points run-over with `addpoint()`/`addprim()` is
legal (they write to output geometry) but detail run-over is the usual home
for pure generation.

## Official error table (snippets.html#troubleshooting-error-messages)

| Code | Error | Fix |
|---|---|---|
| `force += 2` | `unexpected '}', expecting ';'` | Statements need `;` |
| `@v += force;` (POP) | `Read-only expression…` | Particle DOPs can't write particle attrs |
| `{0, @y, 0}` | `unexpected identifier` | Use `set()` |
| `set(0, $F, 0)` | Doesn't animate | Use `@Frame` |

## Cross-references

- Function index: references/FUNCTIONS.md (curated) or full list at
  sidefx.com/docs/houdini/vex/functions/ (alphabetical).
- Node binding details per wrangle type: attribwrangle/volumewrangle/pointwrangle
  pages under nodes/sop/.
- OpenCL for VEX users: vex/ocl.html (for heavy per-element work).
- Project trap notes (learned from failures): no `place()` function exists in
  VEX (use `set()`/component assignment); `lerp()` takes float or vector
  a/b (vector amount blends per component); `_bound_ptnum`-style names are not accessible
  (correct binding is `@ptnum`).
