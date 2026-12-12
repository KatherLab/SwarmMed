---
icon: material/puzzle-outline
title: Templates
description: Ready-to-run project folders for six kinds of biomedical data, and how to prepare their data and run them.
---

# Templates

A template is a folder in `examples/` that you can use unchanged as a project's code
directory (`swarmed project create --code-dir`). Each one is set up for a public
dataset, so you can run SwarmMed on real data first and then adapt the code to your
own. This page lists the templates, what they contain and how to run them. To write a
bundle from scratch, see [Bring your own task](bring-your-own-task.md). The
[code bundle reference](code-bundle-reference.md) documents each script's interface.

## :material-view-grid-outline: Catalogue { #catalogue }

All six templates train a small PyTorch model on CPUs. Each template's README gives the
task, the per-site results, the run times and the limitations.

| Template | Data and task | Dataset (licence) | Model | Tested |
|---|---|---|---|---|
| [`tabular_heart_disease`](https://github.com/KatherLab/SwarmMed/tree/main/examples/tabular_heart_disease) | Clinical variables. Coronary artery disease present or absent | [UCI Heart Disease](https://archive.ics.uci.edu/dataset/45/heart+disease), 4 hospitals (CC BY 4.0) | MLP, 545 parameters | Simulator, local test network |
| [`ehr_eicu_mortality`](https://github.com/KatherLab/SwarmMed/tree/main/examples/ehr_eicu_mortality) | First 24 hours of an ICU stay. In-hospital death | [eICU-CRD Demo 2.0.1](https://physionet.org/content/eicu-crd-demo/2.0.1/), 3 US regions (ODbL 1.0) | MLP, 1,377 parameters | Simulator, local test network |
| [`ecg_ptbxl`](https://github.com/KatherLab/SwarmMed/tree/main/examples/ecg_ptbxl) | 12-lead ECG at 100 Hz. Normal or abnormal | [PTB-XL 1.0.3](https://physionet.org/content/ptb-xl/1.0.3/), sites by recording site (CC BY 4.0) | 1-D CNN, 79,169 parameters | Simulator, local test network, [three hospitals](deployment-across-three-hospitals.md) |
| [`multimodal_ptbxl`](https://github.com/KatherLab/SwarmMed/tree/main/examples/multimodal_ptbxl) | ECG plus age, sex, height and weight. Normal or abnormal | PTB-XL 1.0.3, as above (CC BY 4.0) | 1-D CNN with a metadata branch, 79,297 parameters | Simulator, local test network |
| [`audio_heart_sounds`](https://github.com/KatherLab/SwarmMed/tree/main/examples/audio_heart_sounds) | Heart sound recordings as log-mel spectrograms. Abnormal or normal | [PhysioNet/CinC Challenge 2016](https://physionet.org/content/challenge-2016/1.0.0/), 4 source databases (ODC-By 1.0) | 2-D CNN, 60,641 parameters | Simulator, local test network |
| [`eeg_sleep_staging`](https://github.com/KatherLab/SwarmMed/tree/main/examples/eeg_sleep_staging) | Two EEG channels in 30-s epochs. Five sleep stages | [Sleep-EDF Expanded 1.0.0](https://physionet.org/content/sleep-edfx/1.0.0/), 36 subjects in 4 groups of 9 (ODC-By 1.0) | 1-D CNN, 52,997 parameters | Simulator, local test network |

**Tested** means the template trained to completion in these settings:

* **Simulator:** NVIDIA FLARE's simulator with the job SwarmMed builds for the project,
  one simulated site per data folder, on one host.
* **Local test network:** a SwarmMed local test network on a fresh installation, all
  sites as containers on one host, driven through the CLI commands in the README. All
  sandbox scripts (`validation.py`, `visualization.py`, `results_visualization.py` and
  `explainability.py`) ran in that Hub's sandbox.
* **Three hospitals:** `ecg_ptbxl` also trained across three hospitals, each on its own
  server and institutional network, three times with different seeds. See
  [its README](https://github.com/KatherLab/SwarmMed/blob/main/examples/ecg_ptbxl/README.md#what-was-run)
  and [Deployment across three hospitals](deployment-across-three-hospitals.md).

!!! note "What the results show"
    Apart from the three-hospital runs, each result comes from one run with one seed
    and one data split. The runs show that training completes with natural or
    subject-level site splits. They do not measure how well the models perform. The
    `audio_heart_sounds` result is driven by one source whose label is confounded with
    the recording conditions. See the template's README.

!!! warning "eICU licence"
    The eICU-CRD Demo is licensed under ODbL 1.0, which is share-alike. Never publish
    the prepared files.

### Framework examples

The [`examples/` folder](https://github.com/KatherLab/SwarmMed/tree/main/examples)
also holds framework examples: `pytorch`, `pytorch-lightning`, `tensorflow`, `keras`,
`scikit-learn`, `huggingface` and `monai`. Each has a `training.py` and a `res_viz.py`
for synthetic data.

!!! warning
    Only the PyTorch example has been run end to end with SwarmMed, in the
    [scalability benchmark](scalability-benchmark.md). The others are provided but not
    validated.

`examples/breast_mri` holds the site scripts of the
[breast MRI worked example](breast-mri-worked-example.md) (data checks, data plots, an
example training script and a results plot). It is not a template. Rename the scripts
before use. The worked example itself was trained with
`experiments/duke_mst_cli/training.py`.

## :material-folder-outline: What a template contains { #what-a-template-contains }

| File | Role |
|---|---|
| `training.py` | Required. The training loop through `flare_adapter`. It receives the global model, scores it on the site's validation split, trains it on the site's training split and sends the weights back. Uses only packages of the runtime image (numpy, pandas, scikit-learn, scipy, torch). |
| `requirements.txt` | The packages `training.py` needs, pinned to the runtime image's versions. |
| `validation.py` | Data checks, run in the Hub's sandbox. |
| `visualization.py` | Up to four data plots, run in the sandbox. |
| `results_visualization.py` | Up to four result plots, run in the sandbox. |
| `explainability.py` | Per-case explanations, reviewed on the **Results** page ([Explainability](explainability.md)). |
| `prepare_data.py` | Run at a site before import. Downloads the public dataset if asked and converts it into the [data layout](#data-layout). Needs only numpy, pandas, scipy and the standard library. |
| `evaluate.py` | Run at a site. Scores a saved global model on the site's test split. |
| `README.md` | Task, dataset (citation, licence, URL), model, data layout, how to run it, what was run with what result, and limitations. |

`--code-dir` uploads `prepare_data.py`, `evaluate.py` and the README as training code
too. The platform ignores them.

!!! warning
    Keep prepared data outside the template folder. Every file in that folder is
    uploaded as code.

## :material-database-cog-outline: Prepare the data { #prepare-the-data }

Run `prepare_data.py` at each site before you import data. It needs Python 3.11 or
later with numpy, pandas and scipy.

| Option | Meaning |
|---|---|
| `--download` | Download the public dataset into `--raw-dir` first. |
| `--raw-dir DIR` | Folder with the raw dataset. |
| `--out DIR` | Output folder. |
| `--layout local-test` | Default. Write one `fl-client-k/` folder per site, for a local test network. |
| `--layout single --site-index K` | Write only site K's files, for a real deployment. |

Some templates have extra options, for example `--seed`, `--num-sites` or `--workers`.
Run `python examples/<template>/prepare_data.py --help` or see the README.

```bash
# all sites, for a local test network
python examples/tabular_heart_disease/prepare_data.py --download \
  --raw-dir tmp/heart_disease/raw --out tmp/heart_disease/local-test

# one site, for a real deployment
python examples/tabular_heart_disease/prepare_data.py \
  --raw-dir tmp/heart_disease/raw --out tmp/heart_disease/site-2 \
  --layout single --site-index 2
```

## :material-folder-table-outline: Data layout { #data-layout }

A project's registered data uses one of two layouts:

* **One site's files at the root** (`train.npz`, `val.npz`, `test.npz`,
  `site_info.json`). Use this in a real deployment, where each site registers only its
  own data.
* **One folder per FLARE site name** (`fl-client-1/`, `fl-client-2/`, ...). Each client
  reads only the folder named after it. Use this on a local test network, where all
  simulated sites see the same project data.

`training.py` takes the site name from NVIDIA FLARE (`nvflare.client.get_site_name()`,
with `SWARMMED_SITE_NAME` as fallback). It reads the keys that start with `<site>/` and
falls back to files at the root. If neither exists, it stops with an error that lists
the folders it found. `site_info.json` records the source, the counts, the label map
and the preprocessing.

## :material-chart-line: Metrics in the logs { #metrics-in-the-logs }

In each round, every site scores the global model it received on its validation split
before it trains. It sends these metrics with its weights and prints one line. You can
read a run's learning curve from the client logs:

```text
SWARMMED_METRIC site=fl-client-1 round=9 split=val auroc=0.9329 auprc=0.9333 accuracy=0.8525 ...
```

## :material-play-circle-outline: Run a template { #run-a-template }

Each README gives the exact commands. The examples below use the tabular template.

### Command line

When the CLI runs in the application container (the usual case), the repository is
`/app`, so the code and the data must lie inside the repository. Its `tmp/` folder is
ignored by git. Run the commands from the repository root
([CLI](cli.md#running-the-cli)).

```bash
swarmed project create --user alice --title "Heart disease" \
  --code-dir examples/tabular_heart_disease
swarmed data import --user alice --project <PROJECT_UUID> tmp/heart_disease/local-test/fl-client-*
swarmed data validate  --user alice --project <PROJECT_UUID> --wait
swarmed data visualize --user alice --project <PROJECT_UUID> --wait
swarmed network create --user alice --project <PROJECT_UUID> --name "Heart local" --local-test --clients 4
swarmed network start  --user alice <NETWORK_UUID> --wait
swarmed training start --user alice --network <NETWORK_UUID>
swarmed training watch --user alice <JOB_UUID>
swarmed results sync   --user alice --project <PROJECT_UUID>
swarmed results visualize --user alice --project <PROJECT_UUID> --job <JOB_UUID> --wait
swarmed results explain   --user alice --project <PROJECT_UUID> --job <JOB_UUID> --wait
swarmed network stop   --user alice <NETWORK_UUID> --wait
```

* Import the `fl-client-k` folders themselves and do not use `--dest`. Each folder is
  stored under its own name (`fl-client-1/train.npz`), which is where the clients look.
* Do not import their parent folder. That puts a prefix in front of every key
  (`local-test/fl-client-1/train.npz`), and the clients find no data.
* For one site's data, import the files themselves (`tmp/heart_disease/site-2/*`). They
  are stored at the data root.
* `swarmed results explanations` lists the explained cases and their reviews.

### Web interface

1. **New project:** under **Training Code**, choose **Select individual files** and
   select the template's `training.py`. Put `requirements.txt`, `validation.py`,
   `visualization.py`, `results_visualization.py` and `explainability.py` into their
   own fields (**Requirements File**, **Data Validation Script** and so on). The Hub
   refuses training code without a `training.py` at its root.
2. **Data** > **Import Data:** leave **Destination folder** at the root and select one
   `fl-client-k` folder at a time. The page stores the files below the folder's name
   (`fl-client-1/train.npz`), as the clients expect.
3. On the **Data** page, run the validation and the visualization.
4. Create a network with **Test in local environment**, start it and start the training.
5. On the **Results** page, select the job, click **Run Visualization**, then click
   **Run Explainability** in the **Explainability** section.

!!! note
    **Select project folder** uploads only the `.py` files and stores all of them as
    training code. You still have to put the other scripts and `requirements.txt` into
    their own fields.

!!! note
    A network created with **Test in local environment** has two clients, `fl-client-1`
    and `fl-client-2`, so only the first two folders are used. To use every site, create
    the network with the CLI's `--clients`.

For one site's data in a real deployment, the files must lie at the data root or in a
folder named after the site's name in the network. The web import always keeps the
folder's name. Either name the folder after the site or import the files with the CLI.
