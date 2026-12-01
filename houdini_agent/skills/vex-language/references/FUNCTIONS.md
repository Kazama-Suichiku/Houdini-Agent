# VEX function quick index (official: sidefx.com/docs/houdini/vex/functions/)

Curated set used most in wrangle work. Signatures abbreviated; see the full
page per function for overloads.

## Read attributes / geometry (input geometry — copy 1)

| Function | Returns |
|---|---|
| `point(geohandle, "attrib", ptnum)` | float/vector point attr |
| `pointattrib(geo, "attrib", ptnum, &success)` | typed attr |
| `prim(geo, "attrib", primnum, u)` | float/vector prim attr at u |
| `primuv(geo, "attrib", primnum, uv{u,v})` | attr at parametric uv |
| `detail(geo, "attrib", 0)` | detail attr |
| `vertex(geo, "attrib", linenum, vertexindex)` | vertex attr |
| `attribtype`/`attribsize`/`attribclass` | introspection |
| `npoints(geo)` / `nprims(geo)` / `nvertices(geo)` / `nprimitives(geo)` | counts |
| `neighbours(geo, ptnum)` → int[] | adjacent points |
| `pointprims(geo, pt)` / `primpoints(geo, prim)` | adjacency int[] |
| `vertexpoint(geo, vtx)` / `pointvertex(geo, pt)` | topology |
| `vertexprim(geo, vtx)` / `vertexprimindex(geo, vtx)` / `primvertexcount(geo, prim)` | vertex↔prim math |
| `primintrinsics(geo, prim)` / `primintrinsic(geo, prim, "name")` | intrinsics (e.g. `transform`, `measuredarea`) |
| `bbox(geo)` / `bbox_center` / `bbox_size` | bounds (aliases accept prim group) |
| `minpos(geo, "group")` / `maxpos` | extreme positions |
| `xyzdist(geo, pt_or_pos, &prim, &uv[, &uv])` | distance to surface |
| `primuv` + `xyzdist` combo | closest-point queries |
| `intersect(geo, orig, dir, &p, &uv, &prim)` | ray hit |
| `spline()` / `luv`-style curve evals | curve evaluation |

## Write attributes / create (output geometry — copy 3)

| Function | Notes |
|---|---|
| `setpointattrib(geo, "name", pt, value, mode="set")` | modes: set/add/mult/min/max/append |
| `setprimattrib` / `setdetailattrib` / `setvertexattrib` | same family |
| `setattrib(geo, "class", "name", elemnum, vtxnum, value, mode)` | generic writer; use for OTHER elements |
| `addpoint(geo, {x,y,z})` or `(geo, ptnum_to_copy)` | returns new pt |
| `addprim(geo, "poly"/"polyline"/"tet"...[, pts])` | wire vertices after, or pass pts[] |
| `addvertex(geo, prim, pt)` | required after empty "poly" |
| `removepoint(geo, pt)` / `removeprim(geo, prim, keep_points=False)` | deletion |
| `setpointgroup(geo, "grp", pt, on_off)` / `setprimgroup` | membership |
| `setprimintrinsic(geo, prim, "transform", matrix)` | packed/sphere transforms |
| `addvariadicprim` | n-gon style flexible prims |

## Noise / randomness (vex/random.html)

| Function | Character |
|---|---|
| `noise(pos)` / `noise(pos, filt, radius)` | gradient-ish flow noise, −1..1 |
| `curlnoise` flavors: `curlnoise`, `curlnoise2`, `curlnoise3`, `curlgxnoise`… | divergence-free (velocities) |
| `anoise` / `snoise` / `vnoise` / `mnoise` | periodic/alibi variants |
| `wnoise` (worley) / `anoise` cellular | cellular structure |
| `rand(seed)` or `rand(seed, offset)` | 0..1 hash; vector seed → vector result (cast float!) |
| `random_f`/`random_r`-style helpers via `rand` | — |
| `pscale`-independent patterns: multiply by `@pscale` explicitly | — |

Noise functions return −1..1 (except `rand`). Amplitude-scaled manually.

## Math / vectors

`set()`, `float()`, `int()`, `cross(a,b)`, `dot(a,b)`, `normalize(v)`,
`length(v)`, `distance(a,b)`, `abs`, `floor`, `ceil`, `round`, `frac`,
`clamp(x,lo,hi)`, `fit01(x, newmin, newmax)` / `fit` / `fit11`,
`lerp(a, b, f)` (2 values + float ONLY — no vector blend variant),
`invert(m)`, `qconvert`, `quaternion(axis, angle)` style constructors via
`quaternion()` / `qmultiply` / `qrotate`, `radians()`, `degrees()`,
`pow`, `sqrt`, `exp`, `log`, `sin/cos/tan` (radians), `atan2(y, x)`,
`chr`/`ord`/`sprintf`/`split`/`concat`/`strcmp` (strings),
`arraysize`, `append`, `insert`, `removeindex`, `slice`, `sort`, `argsort`,
`find` (array/string).

## String / dict

`sprintf("%d", x)`, `split(s, separators)`, `join(arr, sep)`, `startswith`,
`re_match(pattern, s)`, `dict()`, `set(key, val)` on dicts, `keys(d)`,
`d@attr` dict attributes.

## Include headers (auto via #include <header.h>)

`<math.h>` auto-included in snippets. Common: `<voplib.h>`, `<pbr.h>`
(shaders only).

## Context availability

SOP/CVEX snippet context exposes the geometry family above. POP DOP context
cannot WRITE particle attributes (read-only @v etc.). SOP-compile blocks can
contain wrangles (faster, parallel).
