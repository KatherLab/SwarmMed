---
icon: material/magnify-scan
title: Explainability
description: Compute, review and interpret per-case explanations of a swarm-trained model at each site.
---

# Explainability

A swarm-trained model arrives at a site as a set of weights. Before a site relies on
it, the site needs to see why the model predicts what it predicts on its own cases.
This page explains how SwarmMed computes per-case explanations, how project members
review them, which methods are available and how to use them well. It is for
researchers who review explanations and developers who write `explainability.py`.

Explanations are computed at each site, on the final global model and the site's own
data. Nothing is sent to other sites or to the coordinating server. Explanations leave
the site only if the site exports them itself, for example by downloading a bundle.

!!! warning "Not clinically validated"
    Explanations support a review. They do not show that a prediction is correct, and
    the methods here have not been clinically validated. See
    [What maps cannot show](#what-maps-cannot-show).

There are two ways to produce explanations:

* **In SwarmMedHub.** The Hub runs the project's `explainability.py` in its sandbox and
  shows the cases for review ([In SwarmMedHub](#in-swarmmedhub)).
* **Locally at the site.** For models that need a GPU or more resources than the
  sandbox allows, run the same script with `python -m swarmmed_explain.run_local` and
  import the result ([Explanations computed elsewhere](#explanations-computed-elsewhere)).

The breast MRI worked example also has stand-alone scripts for attribution maps and
similar-case retrieval ([Breast MRI scripts](#breast-mri-scripts)).

## :material-application-outline: In SwarmMedHub { #in-swarmmedhub }

A project can include an `explainability.py`. The Hub runs it in its script sandbox on
a site's data and a job's model, like `results_visualization.py`. It shows the
explained cases on the **Results** page, where project members review them.

### How it works

1. **Add the script.** Upload `explainability.py` in the **Explainability Script** field
   of the project form, or put it at the root of a code directory
   (`swarmed project create|update --code-dir`). It is stored apart from the training
   code and never sent to the sites' training jobs. A web folder upload stores every
   `.py` file as training code, so use the field.
2. **Start a run.** On the **Results** page, select a job and click **Run
   Explainability** in the **Explainability** section, or run `swarmed results explain`.
3. **The worker runs the script.** The Celery worker runs it in the sandbox. The run
   folder holds the script, a wrapper and a copy of the `swarmmed_explain` package. The
   manifest lists the site's data files and the job's result files
   (`results/<participant>/<file>`).
4. **The output is checked.** Nothing is stored unless the script exits normally within
   the time limit and its output passes the bundle checks: fixed file names only, no
   symbolic links or other special files, size limits, strict JSON, and every PNG
   decoded and re-encoded (which drops any text stored in the PNG). Otherwise the run is
   marked as failed with the reason and the end of the script's output.
5. **The cases are stored in random order.** The order is drawn from the operating
   system's random source when the run is stored, so a case's position says nothing
   about its outcome. The gallery, the bundle download and the CLI all use that order.
6. **The section shows the run.** You see the run's methods, target, notes and metrics,
   the run-level figures and a gallery of the cases. Select a case to see its panels
   side by side, its details, the review form and each reviewer's latest review.

![Explainability section with run information, run-level figures and the case gallery](assets/usage/explainability_light.png#only-light)
![Explainability section with run information, run-level figures and the case gallery](assets/usage/explainability_dark.png#only-dark)

*The Explainability section for the ECG template on
[PTB-XL](https://physionet.org/content/ptb-xl/1.0.3/) (CC BY 4.0): run information,
three run-level figures and a gallery of eight cases in random order.*

#### Manage runs

| Action | Who can do it | Effect |
|---|---|---|
| Start a run | Project author and members | Cancels pending or running runs of the same job that you may stop. Refused while another member's run of the job is pending or running, unless you are the project author. |
| **Stop** | The user who started the run, the project author | Marks the run cancelled and removes its sandbox container. The worker stores nothing and removes the run's temporary folders. |
| **Download bundle** | Project author and members, and users with emergency (break-glass) access | Saves the run as a zip archive in the bundle format. |
| **Delete** | The user who started or imported the run, the project author | Removes the run, its images and its reviews. Once other users have reviewed the run, only the project author can delete it. |

### The script contract

The sandbox defines a global `explain` object before the script runs:

```python
explain.open(path, mode="rb") / explain.exists(path) / explain.listdir(path)
explain.get_model(client_name="fl-client-1", model_filename="model.pt")
explain.load_weights(model, client_name="fl-client-1", model_filename="model.pt")
explain.add_case(case_id, *, label=None, prediction=None, score=None, target=None,
                 outcome=None, details=None)
explain.add_panel(case_id, method, title=None)  # saves the current matplotlib figure
explain.add_summary(title)                      # saves it as a run-level figure
explain.set_info(methods=[...], target=..., notes=..., metrics={...})
```

* A run holds at most 24 cases, 4 panels per case and 4 run-level figures. Each call
  checks its values and raises `ValueError` when one breaks a rule.
* `case_id` is the site's pseudonymous ID (letters, digits and `. _ : -`, at most 128
  characters), unique in the run.
* `outcome` is `TP`, `FP`, `FN`, `TN`, `correct`, `incorrect` or `None`.
* `details` is a flat dict of at most 16 keys with text (at most 256 characters),
  numbers, booleans or `None`, at most 4 KiB as JSON. Keys containing words such as
  `name`, `patient`, `birth` or `mrn`, in any case, are refused. That includes keys such
  as `filename`.
* A panel whose method is `raw` or `input` shows the model's input rather than a map.
  It stays visible in blinded review ([Reviewing cases](#reviewing-cases)). Add one to
  every case so that reviewers can make their own read. The templates add it first.

The [code bundle reference](code-bundle-reference.md#explainability-scripts) lists the
full interface. `swarmmed_explain/README.md` has a complete example, and every template
in `examples/` has an `explainability.py`.

### Reviewing cases

![One case with its input panel, method panels, details and review form](assets/usage/explainability_case_light.png#only-light)
![One case with its input panel, method panels, details and review form](assets/usage/explainability_case_dark.png#only-dark)

*A PTB-XL record (CC BY 4.0) with one case opened: label, prediction, score and
outcome, the input panel (the 12-lead record) followed by the method panels, the case
details and the review form.*

A review has a verdict, **agree**, **disagree** or **unsure**, and an optional note of
at most 2,000 characters.

* Reviews are never changed. Saving again adds a new review. The page shows each
  reviewer's latest one, and `swarmed results explanations --reviews` lists all of them.
* The project author and members can review. Users with emergency (break-glass) access
  can view and download, but not start runs or review.
* The reviewer is always the logged-in user.

#### Blinded review

Blinded review is a per-reviewer switch, kept per run. A reviewer who opens a project's
explanations for the first time starts in blinded mode. Later runs of the project start
in the mode the reviewer last chose.

In blinded mode, a case the reviewer has not yet reviewed shows only its case ID, its
label and its input panels (method `raw` or `input`). Everything that comes from the
model stays hidden until the reviewer saves a read of that case: prediction, score,
outcome, target, details, all other panels and other reviewers' reviews. The Hub leaves
these out of what it sends to the browser and does not serve the image of a hidden
panel. The run-level figures and the script output stay hidden until every case has been
read.

A blinded read records whether the reviewer agrees with the case's label and, in the
note, their own read (for example the finding and where it is). After it is saved, the
model output of that case appears, and a further review records the verdict on the model
output and its explanation.

!!! warning "Run information is always visible"
    The run information from `set_info` (methods, target, notes and metrics such as a
    test AUROC) is shown from the start. It must not hold anything about single cases.

Once the run's model output has been shown to a reviewer, the run counts as seen for
that reviewer. This happens when the reviewer:

* switches blinded review off,
* downloads the bundle,
* lists or exports the run with the CLI, or
* opens the run while not in blinded mode.

From then on all cases of the run are shown, even if blinded review is switched on
again. The page says that the output was already shown, and the reviewer's further
reviews of that run are stored as made after seeing the output. The page asks for
confirmation before it switches blinded review off or downloads the bundle of a run that
is being read blinded.

The Hub sets each review's `blinded` flag itself. It is set only if blinded mode was on,
the run had not been seen by the reviewer, and the reviewer had not reviewed the case
before.

![Blinded review before the reviewer has saved a read](assets/usage/explainability_blinded_light.png#only-light)
![Blinded review before the reviewer has saved a read](assets/usage/explainability_blinded_dark.png#only-dark)

*Blinded review of a PTB-XL record (CC BY 4.0) before a read is saved. Each case shows
its ID, its label and the input panel. The rest is hidden until the reviewer saves a
read.*

### Explanations computed elsewhere

A model that is too large or too slow for the sandbox can be explained at the site with
`swarmmed_explain.run_local`. It runs the same script and writes the same bundle,
without the sandbox limits and with GPU access:

```bash
python -m swarmmed_explain.run_local --script explainability.py \
  --data DATA_DIR --model FL_global_model.pt --out BUNDLE_DIR
```

Use `--results RESULTS_DIR` instead of `--model` to provide a job's result folders (one
folder per participant). `--threads` and `--timeout` approximate the sandbox's CPU and
time limits. Unlike the sandbox, `run_local` does not limit memory or network access.

The breast MRI scripts' output can be converted into a bundle:

```bash
python experiments/duke_mst_cli/explain/export_hub_bundle.py \
  --input <run_explainability output folder> --out <bundle folder>
```

The converter copies only the selected cases' per-method PNGs (`raw`, `gradcam`,
`gradcam++`, `oca`), the two composite figures and derived metadata (labels,
prediction, probability of malignancy, outcome, cohort, the AUROC check). It never
copies the attribution arrays, the per-cohort prediction tables or the logs.

Import either bundle with `swarmed results explain-import`. It checks the bundle like
sandbox output.

### Command line

```bash
swarmed results explain --project <PROJECT_UUID> --job <JOB_UUID> --wait
swarmed results explanations --project <PROJECT_UUID> --job <JOB_UUID> [--out DIR]
swarmed results explain-import --project <PROJECT_UUID> --job <FLARE_JOB_UUID> --dir DIR
```

| Command | Purpose |
|---|---|
| `results explain` | Start an explainability run for a job. |
| `results explanations` | List the explained cases and their reviews, or export them with `--out`. |
| `results explain-import` | Import a bundle computed outside the sandbox. |

See the [CLI reference](cli.md#10-explain-the-models-predictions) for all options.

### Limits

Explainability runs have their own sandbox limits, set in `.env` for the Celery worker:

| Variable | Default | Notes |
|---|---|---|
| `SWARMMEDHUB_EXPLAIN_MEM_LIMIT` | `2g` | The sandbox daemon (`sandbox-dind`) is limited to 4 GB, so higher values have no effect. |
| `SWARMMEDHUB_EXPLAIN_CPUS` | `2` | 0.5 to 16. The script's threads follow this limit. |
| `SWARMMEDHUB_EXPLAIN_TIMEOUT` | `900` | Seconds, 60 to 3000. |

Validation and visualization scripts keep 1 CPU, 1 GB and 300 s. A run holds at most
24 cases, 4 panels per case and 4 run-level figures.

### Privacy

Explanations, reviews and case embeddings are derived from patient data. A panel shows
a case's own signal, image slices or feature values. A review describes the case. An
embedding is a derived representation of the patient's data. Treat all of them as
patient data. They stay at the site:

* The script runs in the site's own Hub, on that site's data, in the sandbox. Sandbox
  containers cannot reach the platform's database or Docker proxy.
* The images are stored in the Hub's own object storage under
  `<project>/plots/explanations/`, encrypted at rest like other stored files. They are
  not result files, so the results listing and **Export All** do not include them.
  Hub backups that include object storage do include them.
* Reviews stay in the site's database. Notes are encrypted at rest. A user's own runs
  and reviews are part of their personal data export, without the cases' IDs.
* Deleting a run removes its images and reviews. Deleting a training job or the project
  does the same.

!!! warning
    Use pseudonymous case IDs and keep identifiers out of `details`. The checks on
    `case_id` and `details` guard against mistakes. They are not an anonymisation step.
    Pictures can show identifying content that no check detects. A downloaded bundle or
    a CLI export is as sensitive as the data it was made from. Sharing explanations or
    case embeddings with other sites needs its own legal basis.

## :material-flask-outline: Methods { #methods }

The `swarmmed_explain` package is copied into every sandbox run, so `explainability.py`
can import it.

| Method or helper | Function | Needs gradients |
|---|---|---|
| Occlusion | `occlusion` | No |
| Feature ablation | `feature_ablation` | No |
| Permutation importance (run-level) | `permutation_importance` | No |
| Integrated gradients | `integrated_gradients` | Yes |
| Gradient × input | `gradient_x_input` | Yes |
| Saliency | `saliency` | Yes |
| Grad-CAM | `grad_cam` | Yes |
| Rank agreement between two maps | `rank_agreement` | No |
| Case selection by outcome | `select_cases` | No |
| Plots for images, volumes, signals, spectrograms and feature bars | `plot_image`, `plot_volume`, `plot_signal`, `plot_spectrogram`, `plot_feature_bars` | No |

Grad-CAM++ is not part of `swarmmed_explain`. It is used only by the breast MRI scripts
in `experiments/duke_mst_cli/explain/` (`vit_cam.py`, through the `grad-cam` package).

## :material-lightbulb-on-outline: Guidelines for explanations { #guidelines-for-explanations }

These guidelines hold for any `explainability.py`, whatever the data. They describe what
`swarmmed_explain` implements and how the templates in `examples/` use it. The Hub does
not enforce them.

### Choosing methods for the data

| Data | Per-case methods | Used in |
|---|---|---|
| Tabular data, EHR | Feature ablation (one variable at a time set to a reference value) and integrated gradients, drawn as bars. Permutation importance[^perm] on the test split as a run-level figure | `tabular_heart_disease`, `ehr_eicu_mortality` |
| Multichannel signals (ECG, EEG) | Integrated gradients and occlusion of short windows of each lead or channel, drawn behind the signal | `ecg_ptbxl`, `eeg_sleep_staging` |
| Spectrograms (heart sounds) | Occlusion of time-frequency patches and integrated gradients | `audio_heart_sounds` |
| Signal plus metadata | The signal methods with the metadata held fixed, plus integrated gradients and group ablation for the metadata with the signal held fixed | `multimodal_ptbxl` |
| Images and volumes | Grad-CAM[^gradcam] on a convolutional layer, occlusion of patches, integrated gradients | No template yet. The [breast MRI scripts](#attribution-maps) use Grad-CAM, Grad-CAM++[^gradcampp] and occlusion |

* **Occlusion and feature ablation**[^occlusion] need no gradients and work with any
  model. They measure how much the output drops when part of the input is replaced by a
  reference. They cost one forward pass per window or feature.
* **Integrated gradients**[^ig] needs a differentiable model. Its attributions add up to
  the difference between the output for the case and for the reference, which gives a
  check (below).
* **Gradient × input**[^gxi] and **saliency**[^saliency] need one backward pass and are a
  quick first look. Saliency shows sensitivity, not contribution.
* **The reference decides the question.** Occlusion, feature ablation and integrated
  gradients explain the difference from a reference input. Common references are zeros
  (a flat line for a standardised signal, silence for audio, black for an image) or the
  training mean or median for a table row. Choose one that means "nothing remarkable"
  for your data and name it in `set_info(notes=...)`.
* **Name the explained output** with `set_info(target=...)`. The binary templates
  explain the logit of the positive class. The sleep staging template explains the
  predicted stage. The breast MRI maps explain the malignant class whatever the
  prediction.

### Choosing cases

* Select by outcome, errors included. `select_cases` takes the most confident true
  positives, false positives, false negatives and true negatives of a binary task, or
  the most confident correct and incorrect cases of a multiclass task.
* The binary templates take two cases per outcome. The sleep staging template takes four
  correct and four incorrect epochs, each of a different reference stage. That is 8 cases at most, from the test split, never
  from the training data.
* Confident errors are often the most informative cases. They show what the model relies
  on when it is wrong.
* The most confident cases are extremes and say nothing about cases near the decision
  threshold. Add such cases yourself if the review needs them (at most 24 per run).

### Checking the explanations

* **Completeness.** For integrated gradients, `swarmmed_explain` returns
  `completeness_gap`: the sum of the attributions minus the output difference between
  the case and the reference. Every template stores it with each case. A gap that is not
  small compared with that difference means too few integration steps.
* **Agreement between two methods.** `rank_agreement` gives the Spearman correlation and
  the top-k overlap of two maps of the same case. Every template records it. When two
  methods disagree, treat the prediction as unexplained rather than picking the map that
  looks best.

!!! note "What `swarmmed_explain` does not do"
    It has no model or label randomisation test[^sanity], which shows whether a map
    changes when the trained weights are replaced by random ones. Some methods give
    convincing maps for an untrained model. It does not compare maps with annotated
    regions or measure how faithful a map is. A site that needs such checks has to run
    them itself.

### Reviewing: blinded first, then reveal

* Record your own read before you see the model's output. With blinded review on (the
  default the first time you open a project's explanations), the Hub hides a case's
  model output until you save a read ([Blinded review](#blinded-review)). A read made
  after seeing a map is anchored by it.
* Give blinded reviewers something to read. A panel with the method `raw` or `input`
  shows the case's input and stays visible while the rest is hidden.
* Record disagreements. They are the most useful result of a review for the consortium.

A workable review of each case covers:

1. the prediction and its probability,
2. the explanations side by side,
3. for the breast MRI example, the five most similar reference cases with their
   outcomes ([Similar-case retrieval](#similar-case-retrieval)),
4. the reviewer's own read, recorded before seeing the model output.

### What maps cannot show

* A map shows what the model's output is sensitive to, for the chosen reference and
  window. It does not show that the prediction is right or how the model reasons. A map
  that looks plausible does not make a prediction correct, and an odd one does not make
  it wrong. Explanations support a review. They do not justify a prediction[^ghassemi].
* Maps do not reveal confounding. If the label goes together with the site, the device
  or the population, the model can learn those, and its maps still highlight parts of
  the input. In the `audio_heart_sounds` template, the healthy volunteers and the
  patients of one source were recorded with different devices in different places. The
  model separates them perfectly there (AUROC 1.000) but is much weaker at the other
  sources. Confounding of this kind shows in per-site results and in how the data were
  collected, not in the map of a single case.
* Each plot scales its colours to the case's own attributions, so colour intensity
  cannot be compared between cases.

## :material-script-text-outline: Breast MRI scripts { #breast-mri-scripts }

The scripts in `experiments/duke_mst_cli/explain/` explain the
[breast MRI worked example](breast-mri-worked-example.md)'s MST model only. They run
outside the Hub, need the MediSwarm model code and a CUDA GPU, and send nothing to other
sites.

### Attribution maps

`run_explainability.py` computes three maps, because no single method is trustworthy
on its own:

| Method | What it shows | Why it is included |
|---|---|---|
| **Grad-CAM** | Where the hooked layer's activations, weighted by the gradient of the malignant-class logit, are large, projected back onto the image | The familiar baseline |
| **Grad-CAM++** | The same, with better behaviour when several regions contribute | Multi-focal disease |
| **Occlusion (OCA)** | How much the predicted probability of malignancy drops when a patch is replaced by its own mean | Uses no gradients, so it is an independent check on the other two |

* All three explain the malignant class (class 2 of no lesion, benign, malignant) for
  every case, whatever the model predicted. For a case called benign or no lesion, a map
  shows what pushes the model towards malignancy, not why it chose the other class.
* Each map is scaled to [0, 1] per case, so brightness cannot be compared between cases.
  A case with a malignancy probability of 0.01 can get as bright a map as one with 0.99.
* MST's slice encoder is a vision transformer (DINOv2 ViT-S/14). The gradient methods
  attach to the layer normalisation before self-attention (`norm1`) in the last block of
  that per-slice encoder (`model.mst.backbone.blocks[-1].norm1`). `--cam-last-n-blocks N`
  averages the last N blocks. The 16 × 16 grid of patch tokens is reshaped and upsampled
  to the slice resolution.
* Occlusion slides a 16 × 16-pixel patch (stride 8) over every fourth slice by default
  (`--occlusion-slice-stride 4`), records the drop in the probability of malignancy and
  copies each swept slice's scores to its unswept neighbours.

#### Run it

The script imports MediSwarm's MST model and dataset code. It finds that code under
`/MediSwarm` inside the MediSwarm training image, or through `MEDISWARM_PROJECT_ROOT`
pointing at a MediSwarm checkout.

* Use the MediSwarm version the model was trained with. The loader silently skips
  checkpoint weights that do not fit the model, so the AUROC check below is the only
  guard against a mismatch.
* Inside the MediSwarm image, only `grad-cam` needs to be added. Elsewhere, install
  `experiments/duke_mst_cli/requirements.txt` and
  `experiments/duke_mst_cli/explain/requirements.txt`.
* MST loads its DINOv2 backbone through `torch.hub`, so the first run needs internet
  access or a populated `TORCH_HOME` cache.

```bash
cd experiments/duke_mst_cli
MEDISWARM_PROJECT_ROOT=/path/to/MediSwarm python explain/run_explainability.py \
    --checkpoint /path/to/FL_global_model.pt \
    --ref-json-dir /path/to/eval_jsons_for_this_checkpoint \
    --duke-root  /mnt/data/DUKE_iid \
    --odelia-root /mnt/data/medswarmdata \
    --output-dir results/explainability \
    --cohorts duke MHA
```

| Option | Default | Meaning |
|---|---|---|
| `--cases-per-outcome` | 2 | Most confident cases per outcome (TP, FP, FN, TN) per cohort. Positive means malignant. |
| `--ref-json-dir` | `results/duke_mst_cli/repetition_1` | The `--output-json` files of `evaluate_global_model.py` for this checkpoint. Always pass it explicitly. |
| `--auroc-tolerance` | 0.01 | Abort if a cohort's recomputed AUROC differs from the recorded one by more than this. |
| `--skip-occlusion` | off | Gradient-only pass. Occlusion dominates the run time (minutes per case on one GPU). |
| `--site-institution`, `--split` | | Explain a training site's own cases, for example `--site-institution node_A --split val --cohorts site`. |

!!! warning "AUROC check"
    The script recomputes each cohort's AUROC and compares it with `<cohort>_eval.json`
    under `--ref-json-dir`. If the file is missing, the check is skipped with only a
    warning. Only the AUROC is compared, not the checkpoint checksum, so a different
    checkpoint whose AUROC lies within the tolerance is not detected. A site's own split
    has no recorded AUROC, so the check is skipped there, and the split must contain
    malignant and other cases.

The output contains per-case attribution maps (`.npy` and PNG), a per-cohort prediction
table, `selected_cases.csv`, `metrics_check.json` with the AUROC check, two composite
figures and a `report.md`. The report's title, checkpoint MD5 and "Method notes" are
fixed text, so do not rely on them for provenance.

### Similar-case retrieval

Clinicians often ask "what similar cases have we seen, and how did they turn out?".
`explain/case_retrieval.py` answers that with the aggregated model as the similarity
measure:

1. **Embedding.** The embedding of an exam is the input to the model's final linear
   (classification) layer, captured during an ordinary forward pass.
2. **Reference set.** The site embeds a labelled split of its own data once (for example
   its training split) and saves the embeddings to a local `.npz` file.
3. **Query.** A query exam is embedded the same way and compared with every reference
   exam by cosine similarity. The script returns the five most similar reference exams by
   default (`--top-k`), excluding the query itself if it is in the reference set.

For each query, the output lists the neighbours' IDs, their similarity and their known
labels, and the fraction of neighbours with the positive label (malignant by default,
`--positive-class`). It does not include the model's predictions for the neighbours.

```bash
# once: embed the site's reference set (labels known)
python explain/case_retrieval.py build \
    --checkpoint /path/to/FL_global_model.pt \
    --data-root /mnt/data/DUKE_iid --institution node_A --split train \
    --out reference_embeddings.npz

# per query
python explain/case_retrieval.py query \
    --checkpoint /path/to/FL_global_model.pt \
    --data-root /mnt/data/DUKE_iid --institution test --split test \
    --reference reference_embeddings.npz \
    --uid Breast_MRI_002_left --top-k 5 --output-json retrieval.json
```

The script loads the model like the attribution script, so it has the same
requirements, including a CUDA GPU. It is not integrated into SwarmMedHub.

!!! warning "Retrieval stays inside one site"
    An embedding is a derived representation of a patient's images and must be treated
    as patient data. Retrieval across sites would mean exchanging embeddings, which
    needs its own legal basis and privacy analysis. The implementation is single-site by
    design: the cache is written locally and never leaves the host. Treat cross-site
    retrieval as a separate study with its own approval.

## :material-check-circle-outline: Tested with { #tested-with }

* **SwarmMedHub integration:** the project's test suite covers the models, bundle
  ingestion (including malicious bundles), the random case order, the worker task,
  stopping a run, the views (access checks, escaping, blinded review), the CLI and the
  migrations. The **Results** page section, including blinded review, was exercised in a
  headless browser.
* **Templates:** the `explainability.py` of each of the six [templates](templates.md)
  ran in the sandbox of a fresh SwarmMedHub installation, on the model trained there,
  through `swarmed results explain`. Each run took seconds on CPU.
* **ECG template across three hospitals:** at each of the three hospitals of
  [Deployment across three hospitals](deployment-across-three-hospitals.md), the
  `explainability.py` of `ecg_ptbxl` ran outside SwarmMedHub on the final model of the
  first run and the hospital's test split. The three bundles were imported into the
  coordinating SwarmMedHub with `swarmed results explain-import` for blinded review.
* **Breast MRI attribution maps:** run on one aggregated model of the
  [breast MRI worked example](breast-mri-worked-example.md), on the internal and one
  external cohort. The recomputed cohort AUROCs matched the recorded ones. The converter
  and `explain-import` accepted the resulting bundle. The scripts also ran at each of
  the three hospitals of the breast MRI deployment, on eight validation breasts per
  hospital, on the hospital's GPU outside the Hub's sandbox. The bundles were imported
  into the coordinating SwarmMedHub with the CLI. The maps were not reviewed
  clinically.
* **Similar-case retrieval:** provided but not yet run on study data, at a single site
  or across sites.

[^occlusion]: Zeiler MD, Fergus R. Visualizing and understanding convolutional networks. ECCV 2014. <https://arxiv.org/abs/1311.2901>
[^ig]: Sundararajan M, Taly A, Yan Q. Axiomatic attribution for deep networks. ICML 2017. <https://arxiv.org/abs/1703.01365>
[^gxi]: Shrikumar A, Greenside P, Shcherbina A, Kundaje A. Not just a black box: learning important features through propagating activation differences. 2016. <https://arxiv.org/abs/1605.01713>
[^saliency]: Simonyan K, Vedaldi A, Zisserman A. Deep inside convolutional networks: visualising image classification models and saliency maps. ICLR Workshop 2014. <https://arxiv.org/abs/1312.6034>
[^gradcam]: Selvaraju RR, Cogswell M, Das A, Vedantam R, Parikh D, Batra D. Grad-CAM: visual explanations from deep networks via gradient-based localization. ICCV 2017. <https://arxiv.org/abs/1610.02391>
[^gradcampp]: Chattopadhay A, Sarkar A, Howlader P, Balasubramanian VN. Grad-CAM++: generalized gradient-based visual explanations for deep convolutional networks. WACV 2018. <https://arxiv.org/abs/1710.11063>
[^perm]: Breiman L. Random forests. Machine Learning 45, 5-32 (2001), <https://doi.org/10.1023/A:1010933404324>. For the model-agnostic form, Fisher A, Rudin C, Dominici F. All models are wrong, but many are useful: learning a variable's importance by studying an entire class of prediction models simultaneously. JMLR 20(177), 2019, <https://arxiv.org/abs/1801.01489>.
[^sanity]: Adebayo J, Gilmer J, Muelly M, Goodfellow I, Hardt M, Kim B. Sanity checks for saliency maps. NeurIPS 2018. <https://arxiv.org/abs/1810.03292>
[^ghassemi]: Ghassemi M, Oakden-Rayner L, Beam AL. The false hope of current approaches to explainable artificial intelligence in health care. Lancet Digital Health 3(11), e745-e750 (2021). <https://doi.org/10.1016/S2589-7500(21)00208-9>
