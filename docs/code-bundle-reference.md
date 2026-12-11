---
icon: material/code-braces
title: Code bundle reference
description: Reference for the scripts of a SwarmMed code bundle, the helper objects they receive and the sandbox they run in.
---

# Code bundle reference

This page is the reference for developers who write a project's code bundle. It
describes each script, the helper object it receives, how SwarmMed builds the training
job, and the sandbox in which the other scripts run. SwarmMedHub and the `swarmed` CLI
use the same bundle. For a step-by-step guide, see
[Bring your own task](bring-your-own-task.md). For ready-made bundles, see
[Templates](templates.md).

## :material-folder-outline: Bundle layout { #bundle-layout }

| File | Required | Runs in | Purpose |
|---|---|---|---|
| `training.py` | Yes | NVIDIA FLARE client at each site | The training loop |
| `requirements.txt` | No | Runtime image build | Packages `training.py` needs |
| `validation.py` | No | Sandbox | Data checks |
| `visualization.py` | No | Sandbox | Data plots |
| `results_visualization.py` | No | Sandbox | Plots of a training job's results |
| `explainability.py` | No | Sandbox | Per-case explanations of a job's model |

Other support files are kept relative to the project root and imported with the
training code.

Import a bundle in the web interface or with the CLI:

```bash
swarmed project create --code-dir PATH ...
swarmed project update --code-dir PATH ...
```

When the CLI runs in the application container (the usual case), `PATH` must lie inside
the repository directory ([CLI](cli.md#running-the-cli)).

!!! tip "Test locally"
    Validation and visualization scripts need no network. Run them from the **Data**
    page or with `swarmed data validate` and `swarmed data visualize`. To test a
    training script on one host, create a local test network, either with **Test in
    local environment** in the network settings or with
    `swarmed network create --local-test`. Then read the output on the logs page.

## :material-check-decagram-outline: Validation scripts { #validation-scripts }

A validation script checks the quality, format and integrity of the site's data before
training.

### `validation` object

The sandbox defines a global `validation` object:

| Method | Description |
|---|---|
| `add_check(name, status, message="", details=None)` | Records one check. `status` is `"ok"`, `"info"`, `"warning"` or `"error"`. `details` is an optional dict. |
| `get_data_path(relative_path="")` | Returns the URL from which a data file is streamed, or `None` if there is no such file. Without an argument it returns `"."`. Files are read from object storage on demand, not copied. |
| `open(relative_path, mode="r", **kwargs)` | Opens a data file for streaming. Raises `FileNotFoundError` if there is no such file. |
| `exists(relative_path)` | Returns whether a file exists. Directories are not entries of their own, so this returns `False` for them. Use `listdir()` instead. |
| `listdir(relative_path="")` | Lists the files under a directory, with paths relative to it, including files in subdirectories. Without an argument it lists every file of the project's data. |

The available packages are listed under [Sandbox environment](#sandbox-environment).

??? example "Example validation script"
    ```python title="validation.py" linenums="1"
    import pandas as pd

    # Initialize counters for the summary
    validation_results = {"critical_errors": 0, "warnings": 0, "info_checks": 0}


    def add_check_with_count(name, status, message, details=None):
        """Add a check and update counters."""
        validation.add_check(name, status, message, details or {})
        if status == "error":
            validation_results["critical_errors"] += 1
        elif status == "warning":
            validation_results["warnings"] += 1
        else:
            validation_results["info_checks"] += 1


    validation.add_check(
        "Validation Started", "ok", "Beginning biomedical data validation"
    )

    # 1. FOLDER AND FILE STRUCTURE
    data_folder = "biomed_data"

    try:
        # List files in the root or data directory
        root_items = validation.listdir(data_folder)

        # We expect multiple batch files (e.g., batch_1.csv, batch_2.csv)
        batch_files = [
            f for f in root_items if f.startswith("batch_") and f.endswith(".csv")
        ]

        if len(batch_files) > 0:
            add_check_with_count(
                "Batch Files", "ok", f"Found {len(batch_files)} data batch files"
            )
        else:
            add_check_with_count(
                "Batch Files",
                "error",
                f"No batch_*.csv files found in {data_folder}",
            )

        # 2. DATA CONTENT VALIDATION
        required_cols = [
            "patient_id",
            "age",
            "sex",
            "bmi",
            "biomarker_A",
            "biomarker_B",
            "diagnosis",
        ]
        total_patients = 0

        for file_name in batch_files:
            full_path = f"{data_folder}/{file_name}"
            try:
                with validation.open(full_path, "r") as f:
                    df = pd.read_csv(f)

                # Update counts
                total_patients += len(df)

                # Check 1: Schema
                missing = [c for c in required_cols if c not in df.columns]
                if missing:
                    add_check_with_count(
                        f"Schema: {file_name}",
                        "error",
                        f"Missing columns: {missing}",
                    )
                else:
                    add_check_with_count(
                        f"Schema: {file_name}", "ok", "All columns present"
                    )

                # Check 2: Age Validity
                if "age" in df.columns:
                    invalid_ages = df[(df["age"] < 0) | (df["age"] > 120)]
                    if len(invalid_ages) > 0:
                        add_check_with_count(
                            f"Age Quality: {file_name}",
                            "warning",
                            f"{len(invalid_ages)} rows with invalid age",
                        )
                    else:
                        add_check_with_count(
                            f"Age Quality: {file_name}", "ok", "Ages are valid"
                        )

                # Check 3: Null Values
                if df.isnull().values.any():
                    add_check_with_count(
                        f"Completeness: {file_name}",
                        "warning",
                        "File contains missing (NaN) values",
                    )
                else:
                    add_check_with_count(
                        f"Completeness: {file_name}",
                        "ok",
                        "No missing values found",
                    )

            except Exception as e:
                add_check_with_count(
                    f"Read Error: {file_name}",
                    "error",
                    f"Could not parse CSV: {str(e)}",
                )

        add_check_with_count(
            "Total Volume", "ok", f"Total dataset size: {total_patients} patients"
        )

    except Exception as e:
        add_check_with_count(
            "Directory Access",
            "error",
            f"Could not access '{data_folder}': {str(e)}",
        )

    # Summary
    validation.add_check(
        "Validation Summary",
        "ok",
        f"Completed: {validation_results['critical_errors']} errors, "
        + f"{validation_results['warnings']} warnings.",
    )
    ```

## :material-chart-scatter-plot: Visualization scripts { #visualization-scripts }

A visualization script plots the site's data.

### `visualization` object

| Method | Description |
|---|---|
| `save_plot(title="Untitled Plot")` | Saves the current Matplotlib figure. A run keeps at most **4 plots**. Further calls are ignored without an error. |
| `get_data_path(relative_path="")` | Returns the URL from which a data file is streamed. |
| `open(relative_path, mode="r", **kwargs)` | Opens a data file. |
| `exists(relative_path)` | Returns whether a file (not a directory) exists. |
| `listdir(relative_path="")` | Lists the files under a directory, including those in subdirectories. |

??? example "Example visualization script"
    ```python title="visualization.py" linenums="1"
    import matplotlib.pyplot as plt
    import pandas as pd
    import seaborn as sns

    # Define the directory where data generation script saved files
    data_folder = "biomed_data"

    try:
        # --- 1. Load and Aggregate Data ---
        df_list = []

        # Attempt to load batches 1 through 10
        for i in range(1, 11):
            file_path = f"{data_folder}/batch_{i}.csv"

            # specific check using the provided interface
            if visualization.exists(file_path):
                with visualization.open(file_path, "r") as f:
                    batch_df = pd.read_csv(f)
                    df_list.append(batch_df)

        if not df_list:
            print(
                f"No data found in {data_folder}. Please run the generation script first."
            )
        else:
            # Combine all batches
            df = pd.concat(df_list, ignore_index=True)
            print(f"Successfully loaded {len(df)} records for visualization.")

            # --- Set Seaborn Theme for Prettier Plots ---
            sns.set_theme(style="whitegrid", context="talk")

            # --- Plot 1: Age Distribution (Histogram with KDE) ---
            plt.figure(figsize=(10, 6))
            sns.histplot(
                data=df, x="age", kde=True, color="teal", bins=20, alpha=0.6
            )

            plt.title("Patient Age Distribution", fontsize=16, pad=20)
            plt.xlabel("Age (Years)")
            plt.ylabel("Count")

            visualization.save_plot("Age Distribution")

            # --- Plot 2: Diagnosis Balance (Count Plot) ---
            # Replacing Pie chart with a cleaner Bar plot which is standard in
            # scientific papers
            plt.figure(figsize=(8, 6))
            ax = sns.countplot(data=df, x="diagnosis", palette="viridis")

            plt.title(
                "Target Class Balance (0=Healthy, 1=Diagnosed)",
                fontsize=16,
                pad=20,
            )
            plt.xlabel("Diagnosis Group")
            plt.ylabel("Patient Count")
            plt.bar_label(ax.containers[0])  # Add numbers on top of bars

            visualization.save_plot("Diagnosis Balance")

            # --- Plot 3: Biomarker A vs Diagnosis (Violin Plot) ---
            # Violin plots are often "prettier" and more informative than boxplots
            # for bio-data
            plt.figure(figsize=(10, 6))
            sns.violinplot(
                data=df, x="diagnosis", y="biomarker_A", palette="Set2", split=True
            )

            plt.title("Biomarker A Distribution by Diagnosis", fontsize=16, pad=20)
            plt.xlabel("Diagnosis (0=Healthy, 1=Diagnosed)")
            plt.ylabel("Biomarker Level")

            visualization.save_plot("Biomarker A Separation")

            # --- Plot 4: Age vs BMI Scatter (Risk Analysis) ---
            plt.figure(figsize=(10, 6))
            sns.scatterplot(
                data=df,
                x="age",
                y="bmi",
                hue="diagnosis",
                style="diagnosis",
                palette="deep",
                alpha=0.7,
                s=80,  # larger dot size
            )

            plt.title("Age vs BMI: Risk Factor Clusters", fontsize=16, pad=20)
            plt.xlabel("Age")
            plt.ylabel("BMI")
            plt.legend(title="Diagnosis", loc="upper right")

            visualization.save_plot("Age vs BMI Scatter")

    except Exception as e:
        print(f"Error creating visualizations: {e}")
    ```

## :material-chart-areaspline: Results visualization scripts { #results-visualization-scripts }

A results visualization script analyzes the output of a training job. It runs in the
same sandbox and receives a `visualization` object with `open()`, `exists()`,
`listdir()` and `save_plot()` as above (at most 4 plots).

!!! note
    The results visualization object has **no** `get_data_path()`.

It adds two methods:

| Method | Description |
|---|---|
| `get_model(client_name="fl-client-1", model_filename="model.pt")` | Retrieves and parses the job's result file `results/<client_name>/<model_filename>`. Supports PyTorch (`.pt`, `.pth`, `.ckpt`), NumPy (`.npy`, `.npz`), pickle or joblib files and Keras (`.h5`, `.keras`). If that file does not exist, it uses the first model file it finds among the job's results. Pass the participant name and file name shown on the **Results** page. |
| `load_weights(model, client_name="fl-client-1", model_filename="model.pt")` | Loads the retrieved weights into a model instance (PyTorch, Keras or scikit-learn). PyTorch weights are loaded with `strict=False`, so parameters whose names do not match are skipped without an error. |

The global model that NVIDIA FLARE's PyTorch persistor writes is `FL_global_model.pt`.

??? example "Example results visualization script"
    ```python title="results_visualization.py" linenums="1"
    import os
    import matplotlib.pyplot as plt
    import pandas as pd
    import seaborn as sns
    import torch
    import torch.nn as nn
    from sklearn.metrics import (
        auc,
        average_precision_score,
        confusion_matrix,
        precision_recall_curve,
        roc_curve,
    )
    from sklearn.preprocessing import StandardScaler

    # --- 1. Define Model Architecture (Must match training.py) ---


    class BioMedNet(nn.Module):
        def __init__(self, input_dim):
            super().__init__()
            self.layer_1 = nn.Linear(input_dim, 64)
            self.batch_norm1 = nn.BatchNorm1d(64)
            self.layer_2 = nn.Linear(64, 32)
            self.batch_norm2 = nn.BatchNorm1d(32)
            self.layer_out = nn.Linear(32, 1)
            self.relu = nn.ReLU()
            self.dropout = nn.Dropout(p=0.3)

        def forward(self, x):
            x = self.layer_1(x)
            x = self.batch_norm1(x)
            x = self.relu(x)
            x = self.dropout(x)
            x = self.layer_2(x)
            x = self.batch_norm2(x)
            x = self.relu(x)
            x = self.dropout(x)
            x = self.layer_out(x)
            return x


    def main():
        print("--- Starting Model Performance Visualization ---")

        input_dim = 10  # Default for Biomed dataset
        X_tensor = None
        y_true = None
        y_probs = None

        # --- 2. Load Actual Data ---
        print("Loading data from project filesystem...")
        df_list = []
        for folder in ["biomed_data/", ""]:
            try:
                files = visualization.listdir(folder)
                csv_files = [f for f in files if f.endswith(".csv")]
                for csv_file in csv_files:
                    with visualization.open(
                        os.path.join(folder, csv_file), "r"
                    ) as f:
                        df_list.append(pd.read_csv(f))
                if df_list:
                    break
            except BaseException:
                pass

        if not df_list:
            raise RuntimeError(
                "No actual data found in project filesystem. Cannot proceed with visualization."
            )

        full_df = pd.concat(df_list, ignore_index=True)
        if "diagnosis" not in full_df.columns:
            raise KeyError("Target column 'diagnosis' not found in loaded data.")

        X = full_df.drop(
            columns=["patient_id", "diagnosis"], errors="ignore"
        ).values.astype("float32")
        y_true = full_df["diagnosis"].values.astype("float32").reshape(-1, 1)
        input_dim = X.shape[1]
        X_tensor = torch.tensor(StandardScaler().fit_transform(X))
        print(f"Successfully loaded and preprocessed {len(full_df)} rows.")

        # --- 3. Load Model ---
        model = BioMedNet(input_dim)
        print("Loading trained model weights...")
        # This will now raise an exception if loading fails
        visualization.load_weights(model, model_filename="FL_global_model.pt")
        model.eval()
        print("Model weights loaded successfully.")

        # --- 4. Generate Probabilities ---
        print("Running inference on actual data...")
        with torch.no_grad():
            y_probs = torch.sigmoid(model(X_tensor)).numpy()

        # --- 5. Generate Plots ---
        sns.set_theme(style="whitegrid")

        # Confusion Matrix
        plt.figure(figsize=(8, 6))
        cm = confusion_matrix(y_true, (y_probs > 0.5).astype(int))
        sns.heatmap(cm, annot=True, fmt="d", cmap="Blues", cbar=False)
        plt.title("Confusion Matrix")
        plt.tight_layout()
        visualization.save_plot("Confusion Matrix")

        # ROC Curve
        plt.figure(figsize=(8, 6))
        fpr, tpr, _ = roc_curve(y_true, y_probs)
        plt.plot(
            fpr, tpr, color="darkorange", lw=2, label=f"AUC = {auc(fpr, tpr):.2f}"
        )
        plt.plot([0, 1], [0, 1], color="navy", lw=2, linestyle="--")
        plt.title("ROC Curve")
        plt.legend(loc="lower right")
        plt.tight_layout()
        visualization.save_plot("ROC Curve")

        # Precision-Recall
        plt.figure(figsize=(8, 6))
        precision, recall, _ = precision_recall_curve(y_true, y_probs)
        plt.plot(
            recall,
            precision,
            color="teal",
            lw=2,
            label=f"AP = {average_precision_score(y_true, y_probs):.2f}",
        )
        plt.title("Precision-Recall Curve")
        plt.legend(loc="upper right")
        plt.tight_layout()
        visualization.save_plot("Precision-Recall")

        # Confidence Scores
        plt.figure(figsize=(8, 6))
        plt.hist(
            y_probs[y_true == 0], bins=15, alpha=0.5, label="Healthy", color="blue"
        )
        plt.hist(
            y_probs[y_true == 1],
            bins=15,
            alpha=0.5,
            label="Diagnosed",
            color="red",
        )
        plt.title("Confidence Distribution")
        plt.legend()
        plt.tight_layout()
        visualization.save_plot("Confidence Scores")

        print("--- Visualization Script Completed ---")


    if __name__ == "__main__":
        main()
    ```

## :material-magnify-scan: Explainability scripts { #explainability-scripts }

`explainability.py` explains a trained model's predictions case by case. It runs in the
sandbox like `results_visualization.py`. Its manifest holds the site's data and the
job's result files. The Hub shows the cases it adds on the **Results** page, where
project members review them ([Explainability](explainability.md#in-swarmmedhub)).

Upload it in its own field on the project form, or put it at the root of a
`--code-dir`. The web folder upload stores every `.py` file as training code, so do not
rely on it for this script.

### `explain` object

The sandbox defines a global `explain` before the script starts:

| Method | Description |
|---|---|
| `listdir(relative_path="")`, `exists(relative_path)`, `open(relative_path, mode="rb")` | Read the manifest's files. The site's data keeps its own paths. The job's result files are under `results/<participant>/<file>`. |
| `get_model(client_name="fl-client-1", model_filename="model.pt")` | Looks for `results/<client_name>/<model_filename>`, then that file name in any participant folder, then the global model (`FL_global_model.pt` first) in the client's folder and then in any folder, then any model file. PyTorch files are loaded with `weights_only=True`, and NVIDIA FLARE's checkpoint dict is unwrapped. |
| `load_weights(model, client_name="fl-client-1", model_filename="model.pt", *, strict=False)` | As for results visualization. |
| `add_case(case_id, *, label=None, prediction=None, score=None, target=None, outcome=None, details=None)` | Adds a case. See the rules below. |
| `add_panel(case_id, method, title=None)` | Saves the current Matplotlib figure as one panel of the case and closes it. A panel whose method is `raw` or `input` shows the model's input rather than a map, and stays visible in blinded review. |
| `add_summary(title)` | Saves the current figure as a run-level summary figure. |
| `set_info(methods=[...], target=..., notes=..., metrics={...})` | Run-level information shown above the cases. |

Rules for `add_case`:

* `case_id` is the site's pseudonymous ID, unique in the run, and must match
  `[A-Za-z0-9][A-Za-z0-9._:-]{0,127}`.
* `outcome` is `TP`, `FP`, `FN`, `TN`, `correct`, `incorrect` or `None`.
* `details` is a flat dict of at most 16 keys (`[A-Za-z0-9_.-]{1,64}`). Values are text
  of at most 256 characters, finite numbers, booleans or `None`, at most 4 KiB as JSON.
  It must not hold identifiers. Keys containing, in any case, `name`, `patient`,
  `birth`, `dob`, `mrn`, `address`, `phone`, `email`, `ssn`, `insurance` or
  `accession` are refused, including keys such as `filename`.

| Limit | Value |
|---|---|
| Cases per run | 24 |
| Panels per case | 4 |
| Summary figures per run | 4 |

Every call checks its values and raises `ValueError` when a rule is broken.

The script can import `swarmmed_explain`. It provides occlusion, integrated gradients,
gradient × input, saliency, Grad-CAM, feature ablation, permutation importance, case
selection, rank agreement and plotting helpers. Its README
(`swarmmed_explain/README.md`) documents the methods and has a complete example. Every
template under `examples/` has an `explainability.py`.

A script that raises an exception or exits with a non-zero code stores nothing. The last
64 KiB of its output are shown on the **Results** page.

To test a script on your own machine, or to explain a model that needs a GPU, run it
locally and import the bundle it writes:

```bash
python -m swarmmed_explain.run_local --script explainability.py \
  --data DATA_DIR --model FL_global_model.pt --out BUNDLE_DIR
swarmed results explain-import --user alice --project <PROJECT_UUID> --job <FLARE_JOB_UUID> --dir BUNDLE_DIR
```

### How the Hub runs an explainability script

`results.tasks.run_results_explanation_task` builds the manifest and calls
`data.sandbox.run_script_in_sandbox(..., run_type="explainability")`:

1. It writes the project's script as `explainability.py` into the run folder, next to
   the wrapper `script.py` (from `swarmmed_explain.helper.wrapper_source()`) and a copy
   of the `swarmmed_explain` package. The package is not built into the sandbox image.
2. It runs the container with the explainability limits, named
   `swarmmedhub-explain-<run UUID>` so that **Stop** can remove it.
3. Only if the script exited with code 0 within the time limit, it copies the bundle the
   script wrote (`explain/`) into a private folder with
   `swarmmed_explain.bundle.safe_copy_bundle`. The copy accepts fixed file names only,
   rejects symbolic links, FIFOs and hard links, enforces size caps and strict JSON, and
   decodes and re-encodes every PNG, which drops PNG text chunks.
4. It stores the cases, panels and summaries (`ExplanationRun`, `ExplanationCase`,
   `ExplanationPanel` and `ExplanationSummary` in `apps/results/models.py`). The images
   go to `<project>/plots/explanations/<run UUID>/` in the Hub's object storage.

Reviews (`ExplanationReview`) are append-only rows. `ExplanationReader` keeps each
reviewer's blinded mode per run and whether the run's model output was already shown to
them. The services shared by the web interface and the CLI are in
`apps/results/explanations.py`. The views are in `apps/results/explain_views.py`.

## :material-school-outline: Training scripts (NVFlare) { #training-scripts-nvflare }

Training code runs inside NVIDIA FLARE at every site. SwarmMedHub and `swarmed` use the
same training contract. SwarmMed copies the `flare_adapter.py` module into every job
next to `training.py`, so the script can `import flare_adapter`.

### `flare_adapter` module

| Function | Description |
|---|---|
| `init_flare()` | Initializes the FLARE client. Call it first. |
| `get_data_filesystem(project_id)` | Returns a filesystem `fs` that streams the site's data. Use it as a context manager. `fs.open(path)` streams a file from object storage, `fs.ls(path)` lists a directory, `fs.glob(pattern)` finds files. `fs.exists`, `fs.read_bytes` and `fs.read_text` are also available. |
| `receive_model()` | Returns the latest global model, or `None` when the job has ended. |
| `send_model(params, metrics=None, meta=None)` | Sends updated parameters, metrics and metadata back for aggregation. |
| `get_pytorch_state_dict(params)` | Converts received parameters for PyTorch's `load_state_dict()`. |
| `get_weights_list(params)` | Converts received parameters for Keras' `set_weights()`. |

### How the job is built

When training starts, SwarmMedHub builds an NVIDIA FLARE job from the project's stored
code, and every site runs its `training.py`.

| Aspect | Behaviour |
|---|---|
| `training.py` | Required. If the stored code has none, for example while the object store is unavailable, the job is not submitted. |
| Rounds | `SWARMMEDHUB_SWARM_ROUNDS` in the environment of the process that submits the job, if set. Otherwise the first `SWARM_ROUNDS = <n>` in `training.py`. Otherwise 10. |
| Project identifier | The call `main(project_id="default_project")` is rewritten to the project's identifier, which `get_data_filesystem()` uses to find the project's data. |
| Aggregator | NVIDIA FLARE's `InTimeAccumulateWeightedAggregator`. Each site's update is weighted by `meta={"NUM_STEPS_CURRENT_ROUND": steps}`, or by 1 if that key is missing. |
| Model selector | NVIDIA FLARE's `SimpleIntimeModelSelector` keeps the global model with the highest mean of `meta["accuracy"]` across sites ([Bring your own task](bring-your-own-task.md#best-model-selection)). |
| Model persistor | Chosen from the imports of `training.py`. Jobs that import PyTorch, PyTorch Lightning, Transformers, MONAI, TensorFlow or Keras use the PyTorch persistor, which writes `FL_global_model.pt` and `best_FL_global_model.pt`. Other jobs use the NumPy persistor, which writes `server.npy` ([SwarmMed and NVIDIA FLARE](swarmmed-and-nvidia-flare.md#division-of-responsibility)). |

!!! danger "List every package in `requirements.txt`"
    By default the FL server and clients run in an image that SwarmMed builds for each
    network from `python:3.12-slim`, its own baseline packages (including
    `nvflare==2.7.1` and `torch`) and the project's `requirements.txt`. List every
    library your training script uses there. If a prebuilt image is configured with
    `SWARMMEDHUB_FLARE_IMAGE` and `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true`, nothing is
    installed from `requirements.txt`, and the image must already contain every package
    ([Runtime backend](runtime-backend.md#nvflare-version)).

    Write one `name==version` per line. Other lines, for example with spaces,
    environment markers, URLs, options such as `--index-url`, local versions such as
    `+cpu` or a second version condition, are ignored without a message. The baseline
    always installs `nvflare==2.7.1`, `torch==2.10.0`, `numpy==2.4.3`, `pandas==2.3.3`
    and `scikit-learn==1.8.0`. Do not pin these packages to other versions, or the
    image build fails with a version conflict.

The example below is `examples/pytorch/training.py`. It sends no `accuracy` in `meta`,
so no best model is kept, and it prints no `SWARMMED_METRIC` lines. The
[templates](templates.md) show both.

??? example "Example training script"
    ```python title="training.py" linenums="1"
    import flare_adapter
    import pandas as pd
    import torch
    import torch.nn as nn
    import torch.optim as optim
    from dotenv import find_dotenv, load_dotenv
    from sklearn.preprocessing import StandardScaler
    from torch.utils.data import DataLoader, Dataset

    # Load environment variables from .env file
    load_dotenv(find_dotenv())

    SWARM_ROUNDS = 5

    # --- 1. Dataset Class (Streaming via Adapter) ---


    class BiomedTabularDataset(Dataset):
        def __init__(self, fs):
            """Initializes the dataset by streaming CSV files directly from the virtual filesystem."""
            file_list = fs.glob("*.csv")

            if not file_list:
                raise RuntimeError("No CSV files found in the project data.")

            print(f"Found {len(file_list)} CSV files. Streaming data...")
            
            # Stream files directly from fsspec into pandas
            df_list = []
            for f_path in file_list:
                print(f"BiomedTabularDataset: Loading {f_path}...")
                try:
                    with fs.open(f_path) as f:
                        df = pd.read_csv(f)
                        print(f"BiomedTabularDataset: Successfully loaded {f_path} ({len(df)} rows).")
                        df_list.append(df)
                except Exception as e:
                    print(f"BiomedTabularDataset: Error loading {f_path}: {e}")
                    raise
            
            self.full_df = pd.concat(df_list, ignore_index=True)
            print(f"BiomedTabularDataset: Total rows loaded: {len(self.full_df)}")

            self.X = self.full_df.drop(
                columns=["patient_id", "diagnosis"]
            ).values.astype("float32")
            self.y = (
                self.full_df["diagnosis"].values.astype("float32").reshape(-1, 1)
            )

            self.scaler = StandardScaler()
            self.X = self.scaler.fit_transform(self.X)

        def __len__(self):
            return len(self.full_df)

        def __getitem__(self, idx):
            return torch.tensor(self.X[idx]), torch.tensor(self.y[idx])


    # --- 2. Model Definition (Standard PyTorch) ---


    class BioMedNet(nn.Module):
        def __init__(self, input_dim):
            super().__init__()
            self.layer_1 = nn.Linear(input_dim, 64)
            self.batch_norm1 = nn.BatchNorm1d(64)
            self.layer_2 = nn.Linear(64, 32)
            self.batch_norm2 = nn.BatchNorm1d(32)
            self.layer_out = nn.Linear(32, 1)
            self.relu = nn.ReLU()
            self.dropout = nn.Dropout(p=0.3)

        def forward(self, x):
            x = self.layer_1(x)
            x = self.batch_norm1(x)
            x = self.relu(x)
            x = self.dropout(x)
            x = self.layer_2(x)
            x = self.batch_norm2(x)
            x = self.relu(x)
            x = self.dropout(x)
            x = self.layer_out(x)
            return x


    # --- 3. Main Training Function with Adapter API ---


    def main(project_id: str):
        # A. Initialize NVFlare
        flare_adapter.init_flare()

        # B. Use the adapter to get a virtual streaming filesystem
        with flare_adapter.get_data_filesystem(project_id) as fs:
            batch_size = 32
            lr = 0.001
            epochs_per_round = 5

            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

            # Load Data using the streaming filesystem
            try:
                dataset = BiomedTabularDataset(fs)
                train_loader = DataLoader(
                    dataset, batch_size=batch_size, shuffle=True
                )
                input_dim = dataset.X.shape[1]
            except Exception as e:
                import traceback
                print(f"Data loading error: {e}")
                traceback.print_exc()
                return

            # Initialize Model
            model = BioMedNet(input_dim).to(device)
            criterion = nn.BCEWithLogitsLoss()
            optimizer = optim.Adam(model.parameters(), lr=lr)

            # C. NVFlare Loop
            print("Starting NVFlare training loop...")
            while True:
                # 1. Receive the Global Model via Adapter
                input_model = flare_adapter.receive_model()

                if input_model is None:
                    print("Training finished or aborted.")
                    break

                # Load parameters into the local model
                if input_model.params:
                    state_dict = flare_adapter.get_pytorch_state_dict(
                        input_model.params
                    )
                    model.load_state_dict(state_dict)
                    print(f"Round {input_model.current_round}: Global model loaded.")
                else:
                    print(f"Round {input_model.current_round}: Starting from scratch.")

                # 2. Local Training Steps
                model.train()
                total_loss = 0.0
                steps = 0
                for _epoch in range(epochs_per_round):
                    for inputs, targets in train_loader:
                        inputs, targets = inputs.to(device), targets.to(device)
                        optimizer.zero_grad()
                        outputs = model(inputs)
                        loss = criterion(outputs, targets)
                        loss.backward()
                        optimizer.step()
                        total_loss += loss.item()
                        steps += 1
                
                avg_loss = total_loss / steps if steps > 0 else 0
                print(f"Round {input_model.current_round} complete. Avg Loss: {avg_loss:.4f}")

                # 3. Send Results Back to Server via Adapter
                flare_adapter.send_model(
                    params=model.state_dict(),
                    metrics={"loss": avg_loss},
                    meta={"NUM_STEPS_CURRENT_ROUND": steps}
                )


    if __name__ == "__main__":
        main(project_id="default_project")
    ```

## :material-cube-outline: Sandbox environment { #sandbox-environment }

Validation, visualization, results visualization and explainability scripts run in
short-lived containers of the `swarmmedhub-sandbox` image on the separate `sandbox-dind`
Docker daemon. Each container runs as an unprivileged user. The sandbox network is
isolated from the platform's internal network (`db_network`), so scripts cannot reach
the host Docker daemon proxy (`docker-proxy`), PostgreSQL or Redis
([Security controls](security-controls.md#script-sandbox)).

### Resource limits

| Script type | CPU | Memory | Time |
|---|---|---|---|
| Validation, visualization, results visualization | 1 | 1 GB | 300 s |
| Explainability | `SWARMMEDHUB_EXPLAIN_CPUS` (default `2`, 0.5 to 16) | `SWARMMEDHUB_EXPLAIN_MEM_LIMIT` (default `2g`, 256m to 64g) | `SWARMMEDHUB_EXPLAIN_TIMEOUT` in seconds (default `900`, 60 to 3000) |

* The explainability variables are read from the environment of the Celery worker.
  Invalid values fall back to the defaults with a warning.
* The timeout is capped at 3000 s because the data URLs in the manifest expire after an
  hour.
* `sandbox-dind` itself is limited to 4 GB of memory in `docker-compose.yml`. A
  `SWARMMEDHUB_EXPLAIN_MEM_LIMIT` above about `4g` has no effect unless that limit is
  raised too.

### Installed packages

| Category | Packages |
| :--- | :--- |
| Data science | `numpy`, `pandas`, `scikit-learn`, `scipy` |
| Deep learning | `torch`, `tensorflow`, `keras`, `pytorch-lightning` |
| Vision and NLP | `monai`, `transformers`, `datasets` |
| Plotting | `matplotlib`, `seaborn` |

The sandbox does not install the project's `requirements.txt`.

### Customize the sandbox

Administrators can add packages:

1. Edit `Dockerfile.sandbox` if you need system packages.
2. Add the Python packages to the `sandbox` extra in `pyproject.toml`.
3. Remove the existing image from the sandbox daemon:

    ```bash
    docker exec sandbox-dind docker rmi swarmmedhub-sandbox
    ```

The next script run builds the image again from `Dockerfile.sandbox`. The image is built
automatically the first time a script runs and is not rebuilt while it exists. There is
no Makefile target for it.
