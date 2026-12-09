# VEX function quick index (official: sidefx.com/docs/houdini/vex/functions/)

Curated set used most in wrangle work. Signatures abbreviated; see the full
page per function for overloads.

## Read attributes / geometry (input geometry — copy 1)

| Function | Returns |
|---|---|
| `point(geohandle, "attrib", ptnum)` | float/vector point attr |
| `pointattrib(geo, "attrib", ptnum, &success)` | typed attr |
| `prim(geo, "attrib", primnum)` | prim attr |
| `primuv(geo, "attrib", primnum, uv{u,v})` | attr at parametric uv |
| `detail(geo, "attrib", 0)` | detail attr |
| `vertex(geo, "attrib", primnum, vertexindex)` / `vertex(geo, "attrib", linear_vtx)` | vertex attr |
| `attribtype`/`attribsize`/`attribclass` | introspection |
| `npoints(geo)` / `nprimitives(geo)` / `nvertices(geo)` | counts |
| `neighbours(geo, ptnum)` → int[] | adjacent points |
| `pointprims(geo, pt)` / `primpoints(geo, prim)` | adjacency int[] |
| `vertexpoint(geo, vtx)` / `pointvertex(geo, pt)` | topology |
| `vertexprim(geo, vtx)` / `vertexprimindex(geo, vtx)` / `primvertexcount(geo, prim)` | vertex↔prim math |
| `primintrinsic(geo, "name", prim)` | intrinsics (e.g. `transform`, `measuredarea`) |
| `getbbox(geo, &min, &max)` / `getbbox_center(geo)` / `getbbox_size(geo)` | bounds (overloads accept prim group) |
| `minpos(geo, pos)` | closest surface position to `pos` |
| `xyzdist(geo, pos, &prim, &uv[, maxdist])` | distance to surface |
| `primuv` + `xyzdist` combo | closest-point queries |
| `intersect(geo, orig, dir, &p, &uvw)` → prim num (-1 = miss) | ray hit |
| `spline()` / `primuv()` on curves | curve evaluation |

## Write attributes / create (output geometry — copy 3)

| Function | Notes |
|---|---|
| `setpointattrib(geo, "name", pt, value, mode="set")` | modes: set/add/mult/min/max/append |
| `setprimattrib` / `setdetailattrib` / `setvertexattrib` | same family |
| `setattrib(geo, "class", "name", elemnum, vtxnum, value, mode)` | generic writer; use for OTHER elements |
| `addpoint(geo, {x,y,z})` or `(geo, ptnum_to_copy)` | returns new pt |
| `addprim(geo, "poly"/"polyline"/"tet"...[, pts])` | wire vertices after, or pass pts[] |
| `addvertex(geo, prim, pt)` | required after empty "poly" |
| `removepoint(geo, pt)` / `removeprim(geo, prim, andpoints)` | deletion |
| `setpointgroup(geo, "grp", pt, on_off)` / `setprimgroup` | membership |
| `setprimintrinsic(geo, "transform", prim, matrix)` | packed/sphere transforms |

## Noise / randomness (vex/random.html)

| Function | Character |
|---|---|
| `noise(pos)` / `noise(x, y)` | Perlin noise (≈0..1) |
| `curlnoise` flavors: `curlnoise`, `curlnoise2d`, `curlxnoise`, `curlgxnoise`… | divergence-free (velocities) |
| `anoise` / `snoise` / `vnoise` / `pnoise` (periodic) | noise variants |
| `wnoise` (worley) / `anoise` cellular | cellular structure |
| `rand(seed)` or `rand(seed, offset)` | 0..1 hash; vector seed → vector result (cast float!) |
| `random`, `random_fhash`/`random_ihash`, `nrandom` | other hashes / random sources |
| `pscale`-independent patterns: multiply by `@pscale` explicitly | — |

Ranges differ per noise function (check its page); remap with `fit`. Amplitude-scaled manually.

## Math / vectors

`set()`, `float()`, `int()`, `cross(a,b)`, `dot(a,b)`, `normalize(v)`,
`length(v)`, `distance(a,b)`, `abs`, `floor`, `ceil`, `rint`, `frac`,
`clamp(x,lo,hi)`, `fit01(x, newmin, newmax)` / `fit` / `fit11`,
`lerp(a, b, f)` (float or vector a/b; amount float or per-component vector),
`invert(m)`, `qconvert`, `quaternion(angle, axis)` style constructors via
`quaternion()` / `qmultiply` / `qrotate`, `radians()`, `degrees()`,
`pow`, `sqrt`, `exp`, `log`, `sin/cos/tan` (radians), `atan2(y, x)`,
`chr`/`ord`/`sprintf`/`split`/`concat`/`strlen` (strings),
`len`, `append`, `insert`, `removeindex`, `slice`, `sort`, `argsort`,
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
