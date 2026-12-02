---
name: ml-tools
description: 'Machine learning inside Houdini 21 — example-based ML nodes (ML Example, ML Attribute/Pose Generate, ML Pose Serialize, ROP ML Example Raw Output, ML Example Import), regression training with the ML Train Regression TOP (PyTorch in a managed venv, exports ONNX), inference with ML Regression Inference and the ONNX Inference SOP/COP, the ML Deformer (Armature Capture/Deform targets, PCA residuals, ML Deform SOP, APEX Add ML Deformer), ML Volume Upres, image model training, Neural Point Surface, Labs ml_cv synthetic data, and data-set generation with TOPs (Wedge, Geometry Import, ROP Fetch, Python venv/script). Only nodes that exist in Houdini 21.0 are listed; parameters are verified. Use for ML, machine learning, neural network, ONNX, inference, training, dataset, ML deformer, regression, PCA, upres, synthetic data tasks.'
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "21.0"
compatibility: 'Houdini 21.0. Training nodes run PyTorch in a Python virtual environment they create (first cook downloads packages); inference runs ONNX Runtime inside Houdini (CPU / CUDA / DirectML).'
---

# ML tools (Houdini 21)

Houdini covers the whole loop: **generate data (SOPs + TOPs) → write a data set → train (TOP) → infer (SOP/COP, ONNX)**. Two families:

- **Example-based nodes** (`ml_*`) — supervised regression on *labeled examples*: each example is a packed primitive holding an *input component* and a *target component* (both plain geometry with point attributes and/or volumes). No PyTorch script needed.
- **Low-level nodes** — `onnx` SOP/COP (run any ONNX model), `pca`, `linearsolver`, `rop_geometryraw` + `rawimport` (raw float files), `pythonvenv` + `pythonscript` TOPs (your own PyTorch script).

## Example-based node map

| Stage | Node | Notes |
|---|---|---|
| Random inputs | `ml_attribgenerate` | Copies of a prototype with chosen point attributes randomised → packed unlabeled examples |
| Random poses | `ml_posegenerate` | Prototype skeleton (with joint limits) → `samplecount` random poses (`randomseed`, `jointgroup`) |
| Pose ↔ numbers | `ml_poseserialize` / `ml_posedeserialize` | Joint transforms ↔ one float point attribute (`serialattribute`, default `value`); `mode` subskeleton / alllocal; ML Deform expects subskeleton + `subskeletonincludeworldrotation` on |
| Build example | `ml_example` | 1 input component, 2 target component (omit for unlabeled) → one packed example; `inputvalidityattribute` / `targetvalidityattribute` reject outliers |
| Inspect / split | `ml_exampledecompose`, `ml_extractexample`, `ml_examplepartition` (`maximumpartsize`) | Decompose = reverse of ML Example |
| Write data set | `rop_ml_exampleraw` (ROP ML Example Raw Output) | `soppath`, `sopoutput` (default `$HIP/ml/data_set/data_set.raw`), multiparms `inputs` / `targets` with `inputtype#` (point / volume), `inputpointattribute#`, `inputvolumename#`; `execute` |
| Read data set | `ml_exampleimport` | `file`; same contribution multiparms |
| Train | `ml_trainregression` (TOP) | see below |
| Infer | `ml_regressioninference` | `modelfile` (default `$HIP/ml/models/model.onnx`), `batch` (single / multiplepacked), `provider`, multiparms `inputs` / `outputs` (must match the ROP's contributions, tuple sizes and volume resolutions) |
| Baselines | `ml_regressionproximity`, `ml_regressionlinear`, `ml_regressionkernel` (SOP; `ml_regressionkernel` also as TOP) | Nearest-neighbour / linear / kernel regression from labeled examples on input 1 — use to sanity-check a setup before training |

Typical data-set SOP chain: generate inputs → *For-Each over packed primitives* (`block_begin` / `block_end`) running the expensive procedural or sim per example → `ml_example` → (optionally `pca` to shrink targets) → `rop_ml_exampleraw`.

## ML Train Regression (TOP)

Fully connected feed-forward net, tanh hidden layers, MSE loss, Adam etc. Key parms:

| Parm | Default | Meaning |
|---|---|---|
| `datasetfolder` / `datasetbasename` | `$HIP/ml/data_set` / "data_set" | Where the `.raw` from the ROP lives |
| `modelsfolder` / `modelbasename` | `$HIP/ml/models` / `model` | Output `.onnx` |
| `uniformhiddenlayers` / `uniformhiddenwidth` | 1 / 256 | Depth and width (0 layers = linear model) |
| `learningrate`, `maxbatchsize`, `weightdecay` | 0.001, 256, 1e-6 | Optimiser settings |
| `enablevalidation`, `trainingdataproportion` / `validationdataproportion` | on, 80 / 20 | Validation split |
| `enableearlystopping`, `patience` | on, 16 | Regularisation |
| `limitepochs` + `maxepochs` | off, 64 | Hard epoch cap |
| `venvpath`, `usecpuexclusively` | per-Houdini-version venv under `$HIP/ml/`, off | Managed venv (PyTorch install on first cook); CPU-only switch |

Cook it from a TOP network (or with `run_rop`/background job — training blocks for minutes). Use `top/wedge` upstream to sweep hyperparameters or random seeds. Progress is shown in the *PDG ML Training Monitor* pane. Training scripts live in `$HHP/hutil/ml/regression` — a template for custom scripts.

## ONNX inference (any model)

**SOP `onnx`** (ONNX Inference): `modelfile`, press `setupshapes` (reads input/output names and shapes from the model), `provider` (Automatic / CPU / CUDA / DirectML), `domaxbatch` + `maxbatch`, `keepinput`. Multiparms `inputs` / `outputs`: `input_name#`, `input_shape#` (−1 = dynamic axis), `input_type#` (volume / detail / point / prim), `input_data#` (attribute or volume names, e.g. `P Cd` collated per point), `input_volorder#`, `input_channelfirst#`; outputs mirror these (`output_type#` volume / detail / point).

**COP `onnx`**: image models on Copernicus layers — Model tab (`modelfile`, `setupshapes`, `provider`) and Input & Output tab (model tensor names/shapes, layer mapping, optional resampling to the model's expected size). See copernicus skill for wiring layers.

Models must take/return plain tensors. CUDA needs NVIDIA's CUDA + cuDNN install; otherwise Automatic falls back to DirectML (Windows) or CPU.

## ML Deformer (character skin correction)

Learns the residual between linear blend skinning and a quasistatic tissue sim, per pose.

1. **Recipe**: `sidefx::recipe::ml::traindeformer` (Tab → ML Train Deformer) builds the whole network with Capybara and Tube examples. In a GUI session: `hou.data.applyTabToolRecipe("sidefx::recipe::ml::traindeformer", parent=hou.node("/obj/ml"))`. Hook your character in like the examples and cook the output node.
2. **Poses**: `ml_posegenerate` from joint limits (ranges from representative animation) → `ml_poseserialize`.
3. **Targets**: `armaturecapture` (1 skin, 2 capture pose, 3 animated pose, 4 armature geometry) + `armaturedeform` (1 skin, 2 proxy to simulate, 3 capture pose, 4 animated pose; `solvetype` quasistatic) give the "true" deformed skin for each pose.
4. **Encode**: residual (sim − LBS) per pose, compressed with `pca`; examples = serialized pose → PCA weights. Train with `ml_trainregression`.
5. **Use**: `ml_deform` — inputs 1 skin, 2 capture pose, 3 animated pose, 4 residual blend shapes (packed; first is applied with weight 1); parms `modelfile`, `jointgroup` (same group used for serialization), `enforcejointlimits` + `jointlimits`. In APEX rigs use `apex::addmldeformer` (1 character stream, 2 blend shapes; `blendshapessource` packedresidual / direct).

## Volumes, images, points

- `ml_volumeupres` — runs a pyro upres model (e.g. from `sidefx::recipe::ml::trainvolumeupres`; the Sparse Billowy Smoke shelf tool uses a bundled one). `ml_volumetileinference` runs any volume ONNX model tile-by-tile without seams (`tilesize`, `padding`); `ml_volumetilecomponent` crops training tiles.
- `sidefx::recipe::ml::trainterrain` — terrain-from-sketch training example.
- Images: `ml_trainstyletransfer` (TOP, exports ONNX for the COP), `ml_preprocessoidn` + `ml_trainoidn` (train a custom OIDN denoiser).
- `neuralpointsurface` — pretrained point-cloud → VDB surfacing (`model` balanced / smooth / liquid / granular / custom + `onnxmodelpath`).
- Labs computer-vision synthetic data: `labs::ml_cv_rop_synthetic_data::1.0` (TOP), `labs::ml_cv_synthetics_karma_rop::1.0` / `labs::ml_cv_dome_camera::1.0` (LOP), `labs::ml_cv_label_metadata::1.0`, `labs::ml_cv_keypoint_metadata::1.0`, `labs::ml_cv_rop_annotation_output::1.0` (SOP) — randomised renders + labels/keypoints for training detectors.

## Data-set generation with TOPs

- One work item per example: `top/geometryimport` over a SOP whose primitives enumerate the samples (set *Generate When* to "All Upstream Items are Cooked" if that SOP is produced upstream), or `top/wedge` (`wedgecount`, wedge attributes) for parameter sweeps. Reference the work-item attribute (`@wedgeindex` from Wedge, written when `createwedgeindex` is on) in SOP expressions to pick the sample.
- `top/ropfetch` cooks the per-example SOP/ROP (frame-dependent sims need one work item each); a second `top/ropfetch` on `rop_ml_exampleraw` merges into one data set.
- Then `ml_trainregression`; custom training: `top/pythonvenv` (packages / requirements) → `top/pythonscript` running your PyTorch script that exports ONNX.
- On a farm (HQueue) set the scheduler's Python to *From HFS*.

## Agent cautions

- Training and data generation are long-running: launch via background jobs, report progress, never block the main thread for minutes.
- Check shapes before blaming the model: `get_geometry_info` on examples (packed prim count = examples; attribute tuple sizes), and `setupshapes` on `onnx`.
- Keep train-time and inference-time settings identical (joint group, serialization mode, PCA basis, attribute names, volume resolution) — mismatches silently produce garbage.
- Hidden helper types (`ml_exampleoutput`, `ml_exampleserializepacked`, *core* variants) are internal; build with the visible nodes above.
