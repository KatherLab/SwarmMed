---
icon: material/application-outline
title: Web interface
description: How to use the SwarmMedHub web interface, page by page, from creating users and projects to training, results and explanations.
---

# Web interface

This page explains how to use the SwarmMedHub web interface, page by page. It is for administrators who manage accounts and for researchers who run studies. Open the interface at `https://<host>:5085`, where `<host>` is a name or address of the SwarmMedHub host listed in `DJANGO_ALLOWED_HOSTS` ([Installation](installation.md)).

The same workflow is available on the command line. The [CLI](cli.md) guide gives the command for each step below.

## :material-account-group-outline: Roles { #roles }

Each user has one of three roles: `admin`, `developer` or `user`.

| Role | Can manage users | Can open the **Logs** page |
|---|---|---|
| `admin` | Yes | Yes |
| `developer` | No | Yes |
| `user` | No | No |

Superusers and users with active emergency access pass both checks. Everything else, from creating projects to starting training, needs only an account and, inside a project, membership of that project ([Security controls](security-controls.md#access-control-rbac)).

!!! note "Where admins find the Users page"
    The **Users** link in the sidebar is shown to superusers only. An `admin` who is not a superuser reaches the page through the **Users** breadcrumb on **User Settings**.

## :material-view-dashboard-outline: Dashboard { #dashboard }

After you sign in, the dashboard summarises your current project, data, network and training. A running job that has stopped making progress shows a **Stalled** badge here ([Start training](#10-start-training)).

## :material-account-cog-outline: Manage users (admins) { #manage-users-admins }

### Create users

1. Open the **Users** page.
2. Click **Add New User**.
3. Fill in the form:

    | Field | Value |
    |---|---|
    | **Username** | A unique user name |
    | **First name**, **Last name** | The user's name |
    | **Email address** | The user's email address |
    | **Password**, **Password confirmation** | A secure password |
    | **Role** | `admin`, `developer` or `user` |

4. Click **Add user**.
5. Share the login credentials with the new user over a secure channel.

??? example "Screenshot: create user form"
    ![Create User](assets/usage/users_new_dark.png#only-dark)
    ![Create User](assets/usage/users_new_light.png#only-light)

### Edit or delete users

1. Open the **Users** page and find the user in the list.
2. To change the user's details, click **Update**, make your changes and click **Update** again.
3. To delete the user, click **Delete** and confirm.

??? example "Screenshot: users page"
    ![User Page](assets/usage/users_dark.png#only-dark)
    ![User Page](assets/usage/users_light.png#only-light)

### Reset a password or grant emergency access

* To set a new password for a user, click **Password** next to the user.
* To grant emergency (break-glass) access, click **Emergency**, enter a justification
  and a duration of 1 to 24 hours (default 4), and click **Grant Access**. **Revoke
  Access** ends it early. Expired grants are cleared automatically.

### Lift a login lockout

After five failed logins, a username is locked out for one hour from the client address the attempts came from. The same user can still log in from other addresses. To lift a lockout earlier, run on the SwarmMedHub host:

```bash
docker exec -w /app swarmmedhub python3 manage.py axes_reset_username <username>
```

## :material-text-box-search-outline: View logs (developers and admins) { #view-logs-developers-and-admins }

1. Open the **Logs** page from the sidebar.
2. Read the sections for Project, Data, Network, Training and Results.
3. Click **Refresh** to update them.

??? example "Screenshot: logs page"
    ![Logs Page](assets/usage/logs_dark.png#only-dark)
    ![Logs Page](assets/usage/logs_light.png#only-light)

## :material-play-circle-outline: Run a study { #run-a-study }

The steps below take a study from an empty project to reviewed explanations. Every signed-in user can do them.

!!! info "Project code bundle"
    SwarmMedHub and `swarmed` use the same project code bundle. The required entrypoint is `training.py` at the root. `requirements.txt`, `validation.py`, `visualization.py`, `results_visualization.py` and `explainability.py` are optional. To start from a template for your kind of data, see [Templates](templates.md). The [Code bundle reference](code-bundle-reference.md) describes each script.

### 1. Create a project

A project is the workspace for one study. It holds the code, the data and the networks.

1. Open the **Project** page from the sidebar.
2. Click **Add New Project**.
3. Fill in the details:
    - **Title:** a descriptive name.
    - **Members:** the members' user IDs. Each user finds their ID as **User ID** on the **User Settings** page.
    - **Description:** a short description.
4. Import the training code. Use **Select project folder** for the folder that holds `training.py`, or **Select individual files** for `training.py` and the Python modules it imports.
5. Import `requirements.txt` (optional).
6. Import `validation.py` (optional).
7. Import `visualization.py` (optional).
8. Import `results_visualization.py` (optional).
9. Import `explainability.py` (optional, see [Explainability](explainability.md#in-swarmmedhub)).
10. Click **Save Project**.

How the training code upload in step 4 works:

- A folder's files are stored relative to the selected folder, without the folder's own name. Its `training.py` is therefore at the root, where training looks for it. Subfolders are kept.
- An upload without a root-level `training.py` is refused.
- Only `.py` files are taken, and all of them are stored as training code. This includes a folder's `validation.py`, `explainability.py` and other optional scripts. Import those in their own fields (steps 6 to 9).

To start from a template, take the files from one `examples/<template>/` folder. Use its `training.py` in step 4 and put each other script and its `requirements.txt` in its own field ([Templates](templates.md)).

Only the project's creator can edit, archive or delete the project.

!!! warning "All sites need the same project code"
    Every network participant must use the same project code. Share it with all participants.

!!! danger "The main script must be named `training.py`"
    `training.py` is the script that runs when you start training. If the project's stored code has no `training.py` when training starts, for example while the object store is unavailable, SwarmMedHub does not submit the job.

??? example "Screenshot: project page"
    ![Project Page](assets/usage/project_dark.png#only-dark)
    ![Project Page](assets/usage/project_light.png#only-light)

??? example "Screenshot: create project page"
    ![Create Project](assets/usage/project_new_dark.png#only-dark)
    ![Create Project](assets/usage/project_new_light.png#only-light)

### 2. Select your current project

You must select a project before you import data or create a network.

1. Open the **Project** page.
2. Find the project in the list.
3. Click **Set** next to its name.

### 3. Import data

1. Open the **Data** page.
2. Click **Import Data**.
3. Select the **Destination folder**.
4. Select the data folder on your computer.
5. Click **Import**.

Every file is stored below the folder's name inside the destination folder, for example `fl-client-1/train.npz`. The data must have the layout your training code expects. Each template's README describes the layout its training script reads. Files whose extension is not in `ALLOWED_EXTENSIONS` are skipped.

??? example "Screenshot: data page"
    ![Data Page](assets/usage/data_dark.png#only-dark)
    ![Data Page](assets/usage/data_light.png#only-light)

??? example "Screenshot: data import page"
    ![Data Import](assets/usage/data_new_dark.png#only-dark)
    ![Data Import](assets/usage/data_new_light.png#only-light)

### 4. View files

1. Open the **Data** page.
2. Click **View Files**.
3. **Export**, **Rename** or **Delete** the imported files.

Export works on single files only. Folders cannot be exported.

??? example "Screenshot: files page"
    ![Files Page](assets/usage/files_dark.png#only-dark)
    ![Files Page](assets/usage/files_light.png#only-light)

### 5. Validate the data (optional)

If the project has a validation script, run it to check that the data are suitable for training.

1. Open the **Data** page.
2. Click **Start Validation**.
3. Wait for the run to finish. Developers and admins can follow it on the **Logs** page.
4. Read the results on the **Data** page.

??? example "Screenshot: data validation results"
    ![Data Validation](assets/usage/data_val_dark.png#only-dark)
    ![Data Validation](assets/usage/data_val_light.png#only-light)

### 6. Plot the data (optional)

If the project has a visualization script, run it to plot the data.

1. Open the **Data** page.
2. Click **Generate Plots**.
3. Wait for the run to finish. Developers and admins can follow it on the **Logs** page.
4. View the plots on the **Data** page.

??? example "Screenshot: data visualization"
    ![Data Visualization](assets/usage/data_viz_dark.png#only-dark)
    ![Data Visualization](assets/usage/data_viz_light.png#only-light)

### 7. Create a network

A network defines the participants of a study and how they connect.

1. Open the **Network** page.
2. Click **Add New Network**.
3. Enter a **Title** and a **Description**.
4. Select the **Creation Method**:

    | Method | Use it when |
    |---|---|
    | **Create New Startup Package** | Your site coordinates the study. SwarmMedHub provisions the network: it generates the certificates and keys and a startup kit for every participant. |
    | **Import Startup Package** | Another site created the network and sent you its startup package. |
    | **Test in local environment** | You want to test on one computer. The FL server and two training clients run on this host. |

5. For **Create New Startup Package**, add each participant under **Add Client** and click **Add Client**:
    - First field (placeholder `client-1`): a unique name for the participant. Use the **Hostname** shown on the participant's Network page.
    - Second field (placeholder `100.64.0.11`): the IPv4 address of the participant's machine. It must stay assigned to that machine for the study. The participant's Network page shows the machine's overlay address (NetBird or Tailscale). A participant without a valid IPv4 address gets no startup kit.
6. For **Import Startup Package**, select the package file. In **Expected fingerprint**, enter the network fingerprint that the coordinating site read out to you. A package with another fingerprint, or without one, is not imported. If you leave the field empty, compare the fingerprint shown after the import with every other site.
7. Click **Create Network**.

**FL server address.** Leave the field empty to use this host's overlay address (NetBird or Tailscale). With `SWARMMEDHUB_OVERLAY=none`, the default is the first usable address in `SWARMMEDHUB_LOCAL_ADDRESSES`. You can also enter another IPv4 address that every site can reach. With the field empty, the network is not created if the overlay is not connected or the overlay helper has stopped reporting ([Networking](networking.md#addressing)).

The web interface always adds this host as a training site. To run the FL server on a host that does not train, create the network with the [CLI](cli.md#5-create-or-import-a-network) and `--no-local-client`.

Networks cannot be edited, because the participants and their addresses are written into the startup kits. To change a network, create a new one.

!!! warning "One site creates the startup package"
    Only one site creates the network with **Create New Startup Package**. It exports the package and gives it to the other sites, who choose **Import Startup Package**. After the export (reload the Network page once the download has finished), and at every site after the import, the Network page shows the network fingerprint. All sites compare it by phone or video call before the network starts ([Verifying the startup package](networking.md#verifying-the-startup-package)).

!!! danger "The startup package is the study's master credential"
    The package contains every participant's private key, the FL server's private key and, for each site, an admin identity with NVIDIA FLARE's `project_admin` role, which may run code at every site. Every site that imports it holds all of them. Move the package only over an encrypted, authenticated channel to a named person at each site, and delete copies once they are imported ([Key custody](threat-model.md#key-custody-what-the-startup-package-contains)).

??? example "Screenshot: network page"
    ![Network Page](assets/usage/network_dark.png#only-dark)
    ![Network Page](assets/usage/network_light.png#only-light)

??? example "Screenshot: create network page"
    ![Create Network](assets/usage/network_new_dark.png#only-dark)
    ![Create Network](assets/usage/network_new_light.png#only-light)

### 8. Select your current network

You must select a network before you start training.

1. Open the **Network** page.
2. Find the network in the list.
3. Click **Set as Current** next to its name.

### 9. Start the network

1. Open the **Network** page.
2. Click **Start Network**.
3. Wait for the start to finish. It can take a few minutes. Developers and admins can follow it on the **Logs** page.

To stop the network, click **Stop Network** on the same page.

!!! warning "Participating sites start in client-only mode"
    Every startup package also contains the FL server's kit. At a participating site, set client-only mode for the Hub's Celery worker before you start the network: `SWARMMEDHUB_CLIENT_ONLY_MODE=true` and `SWARMMEDHUB_LOCAL_PARTICIPANT=<the site's name>`. Otherwise the start also launches a copy of the FL server, and the site's client registers with that copy instead of the coordinator. Set the site's name for the `app` service too, so that importing another site's kit triggers a warning ([How a Hub knows which site it is](networking.md#how-a-hub-knows-which-site-it-is)). A coordinating host that does not train uses `SWARMMEDHUB_SERVER_ONLY_MODE=true` instead. These are environment variables, not options in the interface ([Networking](networking.md)).

### 10. Start training

Training can start only while the network is running on this Hub.

1. Open the **Training** page.
2. Click **Start Training**.
3. Follow the job in the **Logs** section of the page.
4. When the job is complete, open the **Results** page.

If a running job stops making progress, for example because a site dropped out, a warning appears under the progress bar and a **Stalled** badge appears on the dashboard. The job keeps its status. [Server failover](server-failover.md#when-a-site-drops-out) explains the warning and what to do.

!!! warning "The training code runs at every site"
    The project's training code runs at every participating site, with access to that site's data and network. Every site should review it before taking part ([Threat model](threat-model.md#4-adversaries-considered)).

??? example "Screenshot: training page"
    ![Training Page](assets/usage/training_dark.png#only-dark)
    ![Training Page](assets/usage/training_light.png#only-light)

### 11. Export results

1. Open the **Results** page.
2. Click **Sync Results** to collect the results.
3. Click **Export All** to export the results of the job selected in **Job**, or of every job with **All jobs**. You can also select individual result files to export.

??? example "Screenshot: results page"
    ![Results Page](assets/usage/results_dark.png#only-dark)
    ![Results Page](assets/usage/results_light.png#only-light)

### 12. Plot the results (optional)

If the project has a results visualization script, run it to plot the results.

1. Open the **Results** page.
2. Select the job in **Job**, then click **Run Visualization**. The button appears only once a job is selected.
3. Wait for the run to finish. Developers and admins can follow it on the **Logs** page.
4. View the plots on the **Results** page.

??? example "Screenshot: results visualization"
    ![Results Visualization](assets/usage/results_viz_dark.png#only-dark)
    ![Results Visualization](assets/usage/results_viz_light.png#only-light)

### 13. Explain and review predictions (optional)

If the project has an explainability script, run it on a finished job and review the cases it explains.

1. Open the **Results** page and select the job.
2. In the **Explainability** section, click **Run Explainability**. The script runs in the sandbox with its own limits (by default 2 CPUs, 2 GB and 15 minutes).
3. When the run has finished, the section lists its cases in a random order, fixed when the run was stored. Select a case to see its panels and record your review.

Starting a run cancels the job's pending or running runs that you may stop: your own, or every run if you are the project author. While another member's run is pending or running, you cannot start one unless you are the project author.

**Blinded review.** The first time you open a project's explanations, **Blinded review** is on. Until you save your own read of a case, the page shows only the case ID, the label and the input panels. The run-level figures and the script output appear once you have read every case. Later runs start in the mode you chose last.

!!! note "When a review stops being blinded"
    Any of these shows you the run's model output: switching blinded review off, downloading the bundle, listing or exporting the run with the CLI, or opening one of its maps or run-level figures with blinded review off. From then on, all of that run's cases are shown even with blinded review on, the page says so, and your reviews of that run are recorded as made after seeing the output ([Reviewing cases](explainability.md#reviewing-cases)).

[Explainability](explainability.md#in-swarmmedhub) describes the script, the review and what explanations can and cannot show.

## :material-message-outline: Messages { #messages }

Send messages to other project members:

1. Open the **Messages** page.
2. Click **New Chat**.
3. Select the recipient.
4. Type your message and click **Send**.

To post an update for the whole project, open the project board on the **Messages** page instead.

**New Chat** lists only the members of your projects at your own institution, not other network participants.

If the Hub's email settings (`EMAIL_HOST` and the other `EMAIL_*` variables in `.env`) are configured, you receive an email for each new message and project board post. A failed email is only logged.

## :material-account-circle-outline: User settings { #user-settings }

The **User Settings** page shows your **User ID**, which project authors need to add you as a member. There you can also turn on two-factor login with **Enable 2FA**, using an authenticator app, and change it later with **Manage 2FA Settings** ([Security controls](security-controls.md#access-control-rbac)).
