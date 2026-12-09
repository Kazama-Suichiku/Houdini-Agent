---
name: curves-sweep
description: 'Procedural curve modelling in Houdini 21 — building curves without drawing (Curve SOP versions, Line/Circle/Add, VEX), resampling and curve attributes (curveu, tangentu), Convert Line, Refine, Carve, Spline Fillet, Orientation along Curve frames (N/up conventions), Sweep 2.0 (built-in tube/square/ribbon or custom cross-sections, scale and twist ramps, end caps, UVs), PolyWire, Copy to Curves, Rails, sagging cables and wires (VEX parabola, Labs Cable Generator), and recipes for pipes, railings, fences and power lines. Every node type and parameter name is verified against Houdini 21.0. Use for curve, spline, path, sweep, tube, pipe, cable, wire, rope, rail, railing, fence, handrail, extrude-along-path or cross-section tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0 SOP context. create_node resolves "curve" to curve::2.0 and "sweep" to sweep::2.0; pass versioned names when you need a specific version.'
---

# Curves & Sweep (Houdini 21)

A curve in Houdini is an open polygon primitive (a *polyline*) or a NURBS/Bezier primitive. Almost every curve tool works on polylines; `resample` turns any curve type into an evenly spaced polyline, so put it first. Pipelines look like:

**make curve → resample (+ attributes) → orient → sweep / polywire / copy along → UVs → clean up**

## Making curves without drawing

The H21 **Curve SOP** (`curve::2.0`, what `create_node("curve")` gives you) is an interactive Bezier/poly drawing state: its points live in stashed data, not in parameters, so an agent cannot type coordinates into it. Use instead:

| Need | Node / method |
|---|---|
| Straight segment | `line` — `origin`, `dir`, `dist`, `points` |
| Circle / arc / ring | `circle` — `type` (use "poly" for a polyline), `rad`, `orient`, `divs`, `arc` ("openarc" for an open arc), `angle` |
| Explicit coordinates | legacy Curve SOP via `execute_python`: `geo.createNode("curve", exact_type_name=True)` then set `coords` to `"0,0,0 1,0.5,0 2,0,1"`; `type` poly/nurbs/bezier. (Without `exact_type_name=True` you get `curve::2.0`, which has no `coords`.) |
| Procedural (spirals, splines from data) | Detail-mode `attribwrangle`: `addpoint` + `addprim(0, "polyline", …)` |
| From edges of a mesh | `labs::edgegroup_to_curve` or `convertline` (below) |
| User drew one | keep the `curve::2.0` node; feed it into the chain; its input can also be existing curves to edit (`updatefrominput`) |

```vex
// Detail wrangle: helix polyline for a pipe coil, spring or spiral stair rail
int n = 200;
int prim = addprim(0, "polyline");
for (int i = 0; i < n; i++) {
    float t = i / float(n - 1);
    float a = t * 6.0 * 2.0 * PI;              // 6 turns
    vector p = set(cos(a) * 0.5, t * 3.0, sin(a) * 0.5);
    addvertex(0, prim, addpoint(0, p));
}
```

## Conditioning curves

| Node | Use | Key parms |
|---|---|---|
| `resample` | Even spacing, converts NURBS/Bezier to polyline; adds curve attributes | `length` (with `dolength`), `segs` (with `dosegs`), `treatpolysas` (straight / subd / interp: "subd" smooths a polyline into a rounded curve), `docurveuattr` → point attr `curveu` (0→1 per curve), `dotangentattr` → `tangentu`, `doptdistattr`, `docurvenumattr` |
| `convertline` | Explode every polygon edge into its own 2-point line (wire frames, struts, beams); writes `restlength` | `keeporder`, `remove` |
| `polypath` | Re-join many 2-point segments into long polylines | `maxendptdist` |
| `refine` | Insert points (U) on curves without changing the shape | `firstu`/`domainu1`, `divsu`, `refinespace` |
| `carve` | Cut a curve by U: keep a section, animate growth | `domainu1`, `domainu2` (enable `secondu`), `keepin`, `keepout`, `arclen` (use arc length instead of parametric U) |
| `fillet` (Spline Fillet) | Blend between separate curve primitives (joins two curves with a smooth bridge) | `fillettype`, `primtype`, `cut` |
| `smooth::2.0` | Relax a jagged polyline | `strength`, `constrainedpoints` |
| `ends` | Open/close curves | `closeu` |
| `labs::curve_resample_by_density::1.0` | Variable density along the curve (ramp) | `densityramp` |

Rounded corners on a polyline: `resample` with `treatpolysas` = "subd", or `curve::2.0`'s rounded-corner feature when the user drew it. For hard 90° pipe bends with a fixed radius, place the points so each corner is approximated, then `resample` "subd" with a small `length`.

## Frames: orient along the curve

`orientalongcurve` computes a stable frame per point (parallel transport, no flipping):

- Default output: `N` = **tangent** (its Z axis) and `up` (its Y axis). These are exactly the attributes Copy to Points uses (`N` → Z, `up` → Y), so copies follow the curve with no extra work. Turn on `outputxaxis` (`out`), `outputquaternion` (`orient`) or `outputtransform3` if you need them.
- Up vector: `upvectortype` (normal / x / y / z / attrib / custom), `upvector`, `upvectoratstart`, `useendupvector` + `endupvector` to steer roll at the end.
- Twist: `applyroll` + `roll`, `fulltwists`, `incroll`, `rollper` (edge / distance / attrib / fulledges / fulldistance).
- Tangent style: `tangenttype` (avgdir default; "next" for strictly segment-aligned frames on polylines).

`polyframe` is the general-purpose alternative (`style`, `tangentu` name, `N`), but on curves prefer `orientalongcurve`.

## Sweep 2.0 (`sweep::2.0`)

Inputs: **1 = backbone curves**, **2 = cross-section curves** (optional). Sweep computes the same frames as Orientation along Curve internally (same `upvectortype`, `tangenttype`, roll/yaw/pitch parms).

| Group | Parms |
|---|---|
| Shape | `surfaceshape`: "input" (curves on input 2), "tube" (`radius`, `cols`), "square" (`width`, `cols`), "ribbon" (`width`) |
| Topology | `surfacetype` (quads default; rows / cols / tris …), `primtype` (auto / poly / mesh / nurbs / polysoup) |
| Size | `scale` (cross-section scale), `applyscale` + `scaleramp` (taper along the curve, ramp over `curveu`) |
| Twist | `applyroll` (on by default), `roll`, `fulltwists`, `incroll`, `rollper`; also `applyyaw`, `applypitch` |
| Caps | `endcaptype` none / single / grid / sidesingle, `capdivs`, `caproundness`, `addendcapsgroup` → `endcapsgroup` |
| Corners | `stretcharoundturns` (default on) + `maxstretcharoundturns` keep the profile width constant at sharp bends |
| Multiple profiles | `copyorder`: all / each / cyclevtx / cyclepr / attrib (`crosssectionattrib`, default `variant`) |
| UVs | `computeuvs`, `lengthweighteduvs`, `normalizeu`, `normalizev`, `flipu`, `uvscale`, `wrapu`/`wrapv` (snap to whole tiles so tiling textures don't seam) |
| Per-point control | `transformbyattribs` on: backbone `pscale`/`scale`/`orient`/`up`/`N` drive each ring — e.g. set `pscale` from `curveu` in a wrangle for custom thickness profiles |

Cross-section rules: draw the profile in the **XY plane, centred at the origin** (it is placed so its Z points along the tangent). An open profile gives an open strip, a closed one a closed tube. To get real metric texture repeat, turn off `normalizev` and set `uvscale` so V advances with length.

## Other ways to give a curve thickness

| Node | Use |
|---|---|
| `polywire` | Fast round tubes on curves and branching networks (handles junctions), `radius`, `div`, `segs`, per-point scale via `usescaleattrib` + `scaleattrib` (`pscale`) — the tool for branching wire networks and tree skeletons |
| `labs::polywire_uv::1.0` | PolyWire with continuous UVs across junctions (`width`, `div`, `uvmode`) |
| `copytocurves` | Input 1 = geometry, input 2 = curves: deforms/copies a piece along each curve (chains, rope links, tread) |
| `copytopoints::2.0` | Instancing posts/brackets at resampled curve points (after `orientalongcurve`) |
| `rails` | Input 1 = cross-sections, input 2 = two rail curves: skin a profile between two guide rails |
| `labs::sweep_geometry` | Repeat a mesh tile along a curve (ends + middle pieces) |

## Cables and wires with sag

No native "catenary" SOP exists. Options:

1. **VEX sag (fast, deterministic)** — resample each span with `docurveuattr` on, then a point wrangle. A parabola is a good approximation of a catenary when sag is under ~10% of span:

```vex
// point wrangle after resample with curveu on; one primitive per span
float sag = 0.8;                       // metres at mid-span
float u = f@curveu;
@P.y -= sag * 4.0 * u * (1.0 - u);
```

2. **`labs::cable_generator::2.0`** — bundles of cables between surfaces or along curves with simulated hang (`inputtype`, `curveamountcable`, `mainscale`, `simtype`, `stretch`, sub-cables). Good for sci-fi greebles; heavier.
3. **Vellum** hair/string constraints with gravity — when the cable must collide or be animated (run_skill("dop-simulation")).

## Recipes

- **Pipe run**: points/`line` → `resample` (`treatpolysas` "subd" for bends, small `length`) → `sweep::2.0` ("tube", `radius`, `cols` 12–16, `endcaptype` "single", `computeuvs`) → `normal`. Flanges: `orientalongcurve` on a carved end point → `copytopoints::2.0` a short tube.
- **Railing / handrail**: path → `resample` (`length` = post spacing, e.g. 1.2 m) → `orientalongcurve` → `copytopoints::2.0` posts (box/tube with base at origin); handrail = same path, raised by post height, `sweep::2.0` with a rounded profile from input 2; optional middle rails at lower heights.
- **Fence**: path → `resample` (`length` = post spacing) → posts as above; planks = `sweep::2.0` "square" with `width` per rail, or `copytopoints::2.0` boards with `@P` offsets; vary heights with a random `pscale` on points.
- **Power lines**: pole positions (resample of a `line`, or scattered points) → poles via `copytopoints::2.0` → detail wrangle creates one 2-point polyline per consecutive pole pair at insulator height → `resample` (`length` 0.25, `docurveuattr`) → sag wrangle → `sweep::2.0` "tube" (`radius` ~0.015, `cols` 6).
- **Tapered vine / tentacle**: `resample` → `sweep::2.0` with `applyscale` and a `scaleramp` falling from 1 to 0, `fulltwists` for spiral texture.
- **Chain / rope with links**: `resample` (`length` = link pitch) → `orientalongcurve` with `applyroll`, `rollper` "edge", `incroll` 90 (alternate links) → `copytopoints::2.0` a torus link.

## Failure diagnosis

| Symptom | Cause / fix |
|---|---|
| Sweep twists or flips on a vertical segment | Up vector parallel to the tangent: set `upvectortype` to another axis, or give the curve an `up` attribute (`upvectortype` attrib) |
| Profile appears sideways or offset | Cross-section not built in XY around the origin; `xform` it there |
| Sweep shows nothing / one ring | Backbone has 1 point or is a closed polygon face: `resample`, `ends` (`closeu` open) |
| Pinched corners | Turn on `stretcharoundturns`, or round the corners first |
| Copies along curve point the wrong way | `N` is the tangent (Z) after `orientalongcurve`; don't overwrite `N` with `normal` before copying |
| `curveu` missing | Turn on `docurveuattr` on `resample`; Sweep only passes `curveu` through if the backbone had it (`computeuvs` writes vertex `uv`) |
| Texture stretched along length | `lengthweighteduvs` on, `normalizev` off, tune `uvscale` |

## Agent cautions

- Never try to set points on `curve::2.0` through parameters; generate curves procedurally and say so if the user wanted a hand-drawn path.
- Verify with `get_geometry_info`: point/primitive counts, that `curveu`/`N`/`up` exist, bounding box sizes in metres. Then `capture_viewport`.
- Keep the curve chain and the sweep separate (null `OUT_CURVE`) so the user can edit the path later.
- For UV refinement beyond Sweep's UVs see run_skill("uv-native"); for game export see run_skill("game-asset-pipeline").
