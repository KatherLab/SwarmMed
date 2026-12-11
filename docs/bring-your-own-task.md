---
icon: material/package-variant
title: Bring your own task
description: Turn your own data and training script into a SwarmMed code bundle, step by step.
---

# Bring your own task

This page takes you from your own data and training script to a code bundle that trains
on SwarmMed. It is for developers who adapt an existing model. Every step has a worked
example in the [templates](templates.md). The
[code bundle reference](code-bundle-reference.md) documents each interface in full.

## :material-folder-table-outline: 1. Choose the data layout { #1-choose-the-data-layout }

Each site registers its files in its own SwarmMedHub. `training.py` reads them through
the platform's data adapter. Use one of the two layouts of the templates:

* **One site's files at the root** of its data. Use this in a real deployment, where
  each site registers only its own data.
* **One folder per FLARE site name** (`fl-client-1/`, `fl-client-2/`, ...). Use this on
  a local test network on one host, where every client sees the same project data and
  reads only the folder named after it.

Supporting both takes a few lines. Take the site name from
`nvflare.client.get_site_name()` and import `nvflare.client` after
`flare_adapter.init_flare()`. Use the keys that start with `<site>/` if there are any,
and fall back to the root ([Templates](templates.md#data-layout)).

!!! note "Allowed file types"
    Import skips files whose extension is not in `ALLOWED_EXTENSIONS`. The built-in
    default (`core/settings/base.py`) covers tables (CSV, TSV, Parquet), NumPy and HDF5
    arrays, DICOM, NIfTI, common image formats, WAV and FLAC audio, EDF and BDF
    recordings, WFDB records (`.hea`, `.dat`) and MATLAB files. `make env` writes the
    default into a new `.env`, and a site can change it there. An installation set up
    with an earlier version keeps its old list. Add
    `.wav,.flac,.edf,.bdf,.dat,.hea,.mat,.tsv` there to import these files.

## :material-database-cog-outline: 2. Prepare the data at each site { #2-prepare-the-data-at-each-site }

This step is optional. If the raw data need converting (resampling, cutting into
windows, extracting features), write a `prepare_data.py` that each site runs before it
imports its data.

* Split by patient, subject or recording, so that no one appears in two splits.
* Write a `site_info.json` with the source, the counts and the preprocessing.
* Use compact files (`.npz` or CSV). They make the import and the data checks fast.
* Keep the output outside the code folder. Everything in that folder is uploaded as code.

## :material-language-python: 3. Adapt `training.py` { #3-adapt-trainingpy }

The loop is the same for every kind of data. Wrap your existing model, data loading and
training step in the `flare_adapter` calls below.

```python
import torch

import flare_adapter

SWARM_ROUNDS = 10  # read by SwarmMed when the job is built


def main(project_id: str):
    flare_adapter.init_flare()
    site = site_name()  # your code, see step 1
    with flare_adapter.get_data_filesystem(project_id) as fs:
        train, val = load_site_data(fs, site)  # your code: fs.glob, fs.open, fs.read_bytes
    model = build_model()  # your code
    while True:
        global_model = flare_adapter.receive_model()
        if global_model is None:  # the job has ended
            break
        if global_model.params:  # round 0 has no weights yet
            model.load_state_dict(flare_adapter.get_pytorch_state_dict(global_model.params))
        metrics = evaluate(model, val)  # score the received model before training
        print(
            f"SWARMMED_METRIC site={site} round={global_model.current_round} split=val "
            + " ".join(f"{key}={value:.4f}" for key, value in metrics.items()),
            flush=True,
        )
        train_one_round(model, train)  # your code
        flare_adapter.send_model(
            params=model.state_dict(),
            metrics={key: float(value) for key, value in metrics.items()},
            meta={"NUM_STEPS_CURRENT_ROUND": len(train), "accuracy": float(metrics["accuracy"])},
        )


if __name__ == "__main__":
    main(project_id="default_project")
```

| Call or setting | What it does |
|---|---|
| `flare_adapter.init_flare()` | Initializes the NVIDIA FLARE client. Call it first. |
| `flare_adapter.get_data_filesystem(project_id)` | Returns a filesystem that streams the site's registered data. |
| `flare_adapter.receive_model()` | Returns the current global model, or `None` when the job has ended. |
| `flare_adapter.send_model(params, metrics, meta)` | Sends the updated weights, metrics and metadata for aggregation. |
| `meta["NUM_STEPS_CURRENT_ROUND"]` | The site's weight in the average. The templates use the number of training cases. A site without it gets weight 1. |
| `meta["accuracy"]` | The score used to select the best global model (see below). |
| `SWARM_ROUNDS = N` | The number of rounds. |
| `main(project_id="default_project")` | SwarmMed rewrites this call to the project's ID. Keep the line exactly as it is. |

SwarmMed copies `flare_adapter.py` next to `training.py` in every job, so you can import
it directly.

### Rounds

SwarmMed takes the number of rounds from `SWARMMEDHUB_SWARM_ROUNDS` if it is set, then
from `SWARM_ROUNDS` in `training.py`, and uses 10 if neither is set. The job carries this
number to every site (`config/swarmmed_run.json` in each app), so
`swarmed training resume` knows it at any site.

### Best model selection

NVIDIA FLARE's `SimpleIntimeModelSelector` chooses the best global model by the number
under the key `accuracy` in the `meta` passed to `send_model`. It does not look at
`metrics`. It uses the mean of the sites' values in a round, from round 1 on, and higher
is better. Put a score there that grows as the model improves, even if your task's main
metric is another one. A resumed run chooses its best model again from its first resumed
round on ([Server failover](server-failover.md#what-swarmmed-provides)).

!!! note "`best_FL_global_model.pt` needs the PyTorch persistor"
    The best model is kept as `best_FL_global_model.pt` only when the job uses NVIDIA
    FLARE's PyTorch persistor. SwarmMed chooses it when `training.py` imports torch,
    Lightning, Transformers, MONAI, TensorFlow or Keras. A NumPy-only job keeps only
    `server.npy`.

### Good practice

* Import the machine-learning library at the top of the file. SwarmMed detects the
  framework from the imports of `training.py` when it builds the job.
* Fix the seeds and limit the threads (`torch.set_num_threads`).
* Do not write to relative paths.
* Do not print the environment. It holds the secret the adapter uses to fetch the site's
  data manifest.
* Score the received model on the validation split before training, and print one
  `SWARMMED_METRIC` line per round. You can then follow the run in the client logs. Keep
  the test split for `evaluate.py` and the result scripts.

## :material-pin-outline: 4. Pin `requirements.txt` { #4-pin-requirementstxt }

List the packages `training.py` imports, pinned to the versions of the runtime image,
for example:

```text
numpy==2.4.3
scikit-learn==1.8.0
torch==2.10.0
```

NVIDIA FLARE and the adapter's own packages are already installed.

* Write one `name==version` per line. Lines with spaces, environment markers, URLs,
  options such as `--index-url`, local versions such as `+cpu` or a second version
  condition are ignored without a message.
* The runtime image always installs `nvflare==2.7.1`, `torch==2.10.0`, `numpy==2.4.3`,
  `pandas==2.3.3` and `scikit-learn==1.8.0`. Pinning one of them to another version
  makes the image build fail with a version conflict.

## :material-script-text-outline: 5. Add validation, visualization and explainability scripts { #5-add-validation-visualization-and-explainability-scripts }

`validation.py`, `visualization.py`, `results_visualization.py` and `explainability.py`
are optional. They run in the Hub's sandbox, a separate Docker daemon, against the site's
registered data. The [code bundle reference](code-bundle-reference.md) describes their
helper objects.

| Script | Purpose | Default limits |
|---|---|---|
| `validation.py` | Data checks | 1 CPU, 1 GB, 5 minutes |
| `visualization.py` | Up to four data plots | 1 CPU, 1 GB, 5 minutes |
| `results_visualization.py` | Up to four result plots | 1 CPU, 1 GB, 5 minutes |
| `explainability.py` | Per-case explanations | 2 CPUs, 2 GB, 15 minutes |

* Change the explainability limits with `SWARMMEDHUB_EXPLAIN_MEM_LIMIT`,
  `SWARMMEDHUB_EXPLAIN_CPUS` and `SWARMMEDHUB_EXPLAIN_TIMEOUT`. To explain a model that
  is too large for the sandbox, run the script at the site with
  `python -m swarmmed_explain.run_local` and import the result
  ([Explainability](explainability.md#explanations-computed-elsewhere)).
* The sandbox image has numpy, pandas, matplotlib, seaborn, scikit-learn, torch and a
  few other libraries. It does not install your `requirements.txt`
  ([Sandbox environment](code-bundle-reference.md#sandbox-environment)).

!!! warning "Explanations are patient data"
    Use the site's pseudonymous case IDs and keep direct identifiers out of a case's
    `details`. The [guidelines](explainability.md#guidelines-for-explanations) cover the
    choice of methods and cases.

## :material-test-tube: 6. Test on one host { #6-test-on-one-host }

Run the data scripts first. They need no network:

```bash
swarmed data validate  --user alice --project <PROJECT_UUID> --wait
swarmed data visualize --user alice --project <PROJECT_UUID> --wait
```

Then create a local test network with as many clients as you have site folders and run
the whole study on one host:

```bash
swarmed network create --user alice --project <PROJECT_UUID> --name "Local" --local-test --clients 3
```

The clients are named `fl-client-1` to `fl-client-N` and all read the same project data,
so give each its own folder. Networks created in the web interface with **Test in local
environment** have two clients. Read the `SWARMMED_METRIC` lines in the client logs, then
run the result scripts and the explanations on the finished job.

## :material-lan: 7. Move to several sites { #7-move-to-several-sites }

1. Each site installs SwarmMed and imports the same code bundle.
2. Each site imports only its own data, at the root or in a folder named after its site
   name in the network.
3. The coordinating site creates the network with the participants' addresses and passes
   the startup package to the other sites ([Networking](networking.md)).

!!! warning
    Agree on the points in the [threat model](threat-model.md) before you start. The
    coordinating server can read the model updates, and every site receives every
    participant's keys.
