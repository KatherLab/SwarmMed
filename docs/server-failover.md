---
icon: material/swap-horizontal
title: Server failover
description: How to recover a SwarmMed run when the FL server is lost, by restarting it, switching to a standby site and resuming from a round-start checkpoint.
---

# Server failover

A SwarmMed network has one NVIDIA FLARE server. In a swarm run the server does
not aggregate, but it starts and monitors each job and relays every message
between the sites, model updates included (see [Background](background.md)).
This page is for the operators of a study. It explains what happens when the
server is lost, how to restart it or move it to a standby site, how to resume the
interrupted run, and what SwarmMedHub does when a training site drops out.

These tools make a run recoverable. They do not remove the server as a single
point of failure. There is always exactly one server, a restart or switch
interrupts the run, and a switch needs an operator at every site.

## :material-server-off: What happens when the server is lost { #what-happens-when-the-server-is-lost }

* The sites can no longer exchange models, so the run stops.
* FLARE cannot continue a swarm job on a restarted or new server. A restarted
  server tells the sites to abort the job when they reconnect. SwarmMed starts
  every FL server with a new job store, so the interrupted job is not listed.
* NVIDIA FLARE's own failover (standby servers chosen by an "overseer") was
  retired in FLARE 2.6 to 2.8 and never continued a swarm job across a switch.
  SwarmMed runs FLARE 2.7.1 and does not use it.
* Losing one training site also stops a run, because every site must return a
  result in every round
  ([Settings](#settings)).
  See [When a site drops out](#when-a-site-drops-out).

To recover:

* If only the server process or container stopped, and its host is fine,
  [restart the server where it ran](#restarting-the-server-where-it-ran).
* If the host or its network is lost,
  [switch to the standby server](#switching-to-the-standby-server).
* In both cases, [resume the run](#resuming-the-run) from a round-start
  checkpoint.

!!! warning "Start FL servers only with SwarmMed commands"
    Do not use `docker restart` or `docker start` on an FL container. NVIDIA FLARE
    finds its old process-ID file and refuses to start. A server container brought
    back by hand also keeps its old job store, in which some FLARE builds still
    list the interrupted job as running.

## :material-toolbox-outline: What SwarmMed provides { #what-swarmmed-provides }

* **A standby server.** Every site's startup package contains the FL server's
  kit, including its private key (see [Threat model](threat-model.md)), and its
  local settings. Any site can therefore start the server. Agree in advance which
  site does.
* **Round-start checkpoints.** At the start of each round, every training site
  writes the model that round starts from to `swarmmed_resume_checkpoint.pt` in
  the job's app folder, overwriting the previous one. The round number, and for
  jobs submitted with SwarmMed 1.0.6 or later the run's total number of rounds,
  are in `swarmmed_resume_checkpoint.json`. The first round writes none. The file
  is as large as the model.
* **Resume.** `swarmed training resume` submits a new job that starts at the
  interrupted round from the newest checkpoint at the site and runs the rounds
  that are left. Round numbers continue those of the interrupted run. Any
  training site can resume, the standby included, whether or not its Hub started
  the job.

Limitations:

* Nothing detects the failure or switches automatically. Operators decide that
  the server is lost and switch every site.
* The interrupted round is trained again from its starting model. The resumed run
  is not identical to an uninterrupted one. The aggregator of each round is drawn
  at random, and state kept outside the model weights, such as optimiser state,
  starts afresh.
* Only PyTorch jobs can be resumed, because FLARE's PyTorch persistor loads the
  checkpoint.
* The resumed job chooses its best model (`best_FL_global_model.pt`) only among
  its own rounds. The interrupted job's best model stays in that job's folder at
  the site that aggregated it, and that site's job log names its metric. To
  report the best model of the whole run, compare the two.
* A Hub whose FL server was lost does not learn that the sites switched to the
  standby, and may still show the network and job as running
  ([When the Hub that ran the server comes back](#when-the-hub-that-ran-the-server-comes-back)).

## :material-restart: Restarting the server where it ran { #restarting-the-server-where-it-ran }

Use this when the FL server's process or container has stopped but its host and
network are fine, for example after a host reboot.

1. Make sure no standby server has taken over in the meantime. Ask the standby
   site or check the study's operating procedure. If one has, do not start the
   server here. See
   [When the Hub that ran the server comes back](#when-the-hub-that-ran-the-server-comes-back).
2. At the coordinating Hub, stop the network and start it again the same way it
   was started:

    ```bash
    swarmed network stop <NETWORK_UUID> --wait
    swarmed network start <NETWORK_UUID> --wait
    ```

    `--wait` returns once the server's container runs, before the sites are back.
    Resume only once `swarmed network status` shows every site as joined.

    The Celery worker must have the same image settings
    (`SWARMMEDHUB_FLARE_IMAGE`, `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE`) and start
    mode (`SWARMMEDHUB_SERVER_ONLY_MODE`) as when the server was first started.
    For a server started as in the
    [worked example](breast-mri-worked-example.md#4-start-the-fl-server-coordinating-host),
    run that command again. If the resumed job will cross slow links, also set
    `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT`
    ([Resuming over a slow link](#resuming-over-a-slow-link)).

3. The other sites do nothing. Their FL clients reconnect to the restarted
   server by themselves, using the tokens it issued before. If a site's FL client
   stopped as well, for example because its host restarted, run
   `swarmed network start <NETWORK_UUID> --wait` at that site. Its
   `swarmed network status` may still show `RUNNING`, which is only the Hub's
   last record.
4. [Resume the run](#resuming-the-run). The restarted server does not list the
   job, so no `--force` is needed.

If the server runs at a standby site after a switch, restart it there with the
command that started it, once you have made sure no other FL server runs for the
network:

```bash
swarmed network failover <NETWORK_UUID> --server-host <STANDBY_ADDRESS> --start-server --wait
```

Do not use `swarmed network start` at the standby. Its worker runs in client-only
mode, so it would start only the site's clients.

## :material-server-plus: Before a study: choose the standby site { #before-a-study-choose-the-standby-site }

The standby site needs:

* the network's **whole startup package**, imported into its Hub. A Hub that
  imported only its own kit cannot start the server.
* The settings of every participating site: `SWARMMEDHUB_CLIENT_ONLY_MODE=true`
  for the Celery worker and `SWARMMEDHUB_LOCAL_PARTICIPANT=<site>` for both
  `celery_worker` and `app`
  ([Networking](networking.md#client-only-and-server-only-mode)).
* For its Celery worker, the coordinating server's image settings
  (`SWARMMEDHUB_FLARE_IMAGE`, `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE`) and
  `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT`, so the standby runs the same FLARE build
  with the same time limits.
* An IPv4 address that every other site can reach, with inbound TCP on the
  fed-learn and admin ports (8002 and 8003 by default), as at the coordinating
  site ([Networking](networking.md#what-the-platform-requires)). Host names are
  not accepted, because the address is passed to Docker's `--add-host`.
* To resume from its Hub, the study's project with the same training code. Create
  it from the same code directory (`swarmed project create --code-dir ...`) and
  import the startup package into it.

It does not need `SWARMMEDHUB_LOCAL_ADDRESSES` or connections between Hubs on
port 5085
([How a Hub knows which site it is](networking.md#how-a-hub-knows-which-site-it-is)).

Write the standby's address into the study's operating procedure, so every site
has it when the coordinating host is down.

During the first run, check at the standby that its Hub knows the job:
`swarmed training list --network <NETWORK_UUID>` lists it with the same
`flare_job_uuid` as the coordinating Hub, and
`swarmed training checkpoints <JOB_UUID> --network <NETWORK_UUID>` lists a
checkpoint. Better still, rehearse the switch, the resume and the return with a
short run before the study.

## :material-swap-horizontal: Switching to the standby server { #switching-to-the-standby-server }

1. Make sure the coordinating server is down and stays down before any site
   switches. Two servers for one network must never run at the same time.
2. At the standby site, start the server:

    ```bash
    swarmed network failover <NETWORK_UUID> --server-host <STANDBY_ADDRESS> --start-server --wait
    ```

3. At every other site, and at the coordinating Hub once it is reachable, point
   to the standby:

    ```bash
    swarmed network failover <NETWORK_UUID> --server-host <STANDBY_ADDRESS> --wait
    ```

4. Check at the standby that `swarmed network status` shows every site as
   joined, then [resume the run](#resuming-the-run).

At each Hub, `swarmed network failover`:

* records the switch in `prod_00/.active_server.json` of the network's
  workspace, with the previous server's address. This record takes precedence
  over `SWARMMEDHUB_SERVER_HOST` and the kits' `server_host.txt`.
* With `--start-server`, starts the FL server from the server kit in the site's
  package. If it does not start, the Hub keeps its previous server and the
  network shows `ERROR`. Without `--start-server`, it stops any FL server
  container of the network at this Hub.
* Marks the running jobs this Hub has recorded as failed.
* Restarts the network's FL client containers at this Hub so the name `server`
  resolves to the new address. With `--wait` it returns once the clients have
  restarted, which can be before they have registered.

The Celery worker carries out the command, so client-only mode and the site's
training variables (for example `DATA_DIR`) must be set for the worker. After a
switch, the Hub's admin session connects only to the new address. `swarmed
network status` shows which server the Hub uses (`fl_server`) and the addresses
its admin session tries (`fl_server.admin_session_hosts`).

### When the Hub that ran the server comes back

A Hub whose FL server stopped while the sites switched does not learn of the
switch. When it comes back, its FL server container stays stopped, because
SwarmMed sets no restart policy. The Hub may still show the network and the
interrupted job as running, and `swarmed network status` shows the sites as
offline. Do not restart the server there. Switch that Hub to the standby like the
other sites:

```bash
swarmed network failover <NETWORK_UUID> --server-host <STANDBY_ADDRESS> --wait
```

This starts no FL server. It stops any FL server container of the network at this
Hub, marks the interrupted job as failed, points the admin session at the standby
and restarts the Hub's FL clients, if any, against it.

While a Hub is switched to a server that another site started,
`swarmed network start` does not start the Hub's own FL server. Outside
client-only mode it does not start its FL clients either. The network shows
`ERROR`, the log names the server in use and points to
[Returning to the coordinating server](#returning-to-the-coordinating-server),
and with `--wait` the command exits with code 2.

At a Hub whose own FL clients still run, such as a coordinating Hub that also
trains, a refused start also sets `ERROR` while the clients keep training. The Hub
then refuses `swarmed training start` and `swarmed training resume`. Once the run
has finished, not during it, run the `failover` command above again to set the
network back to `RUNNING`. It restarts the FL clients, which would stop a running
job.

### Returning to the coordinating server

Move the server back once the current run has finished or been stopped:

1. At the standby site, switch to the coordinating server's address **without**
   `--start-server`. This stops the standby's server (it gets 15 s, then is
   killed).
2. At the coordinating site, switch to its own address **with**
   `--start-server`. Start or resume a job only once `swarmed network status`
   there shows every site as joined.
3. At every other site, switch to the coordinating server's address without
   `--start-server`.

```bash
# 1. standby site
swarmed network failover <NETWORK_UUID> --server-host <COORDINATOR_ADDRESS> --wait
# 2. coordinating site
swarmed network failover <NETWORK_UUID> --server-host <COORDINATOR_ADDRESS> --start-server --wait
# 3. every other site
swarmed network failover <NETWORK_UUID> --server-host <COORDINATOR_ADDRESS> --wait
```

Afterwards every Hub shows `switched: false` in `swarmed network status`. The
record in `prod_00/.active_server.json` stays and still names the previous
server. While that server is down, every resume spends about 5 s trying it and
warns that it must stay down. After a return this warning is expected.

### Moving the server's address instead (not tested)

If the coordinating institution can move the server's IPv4 address to another
machine, for example as a floating IP, start the replacement server there from the
startup package, as at a standby site. The other sites then need not switch. The
run still has to be resumed, and the old machine must not come back with the same
address. This covers the loss of a machine, not of the institution's network.

## :material-play-pause: Resuming the run { #resuming-the-run }

At any training site, the standby included, whose Hub has the study's project
with the same training code:

```bash
swarmed training checkpoints <JOB_UUID> --network <NETWORK_UUID>
swarmed training resume <JOB_UUID> --network <NETWORK_UUID>
```

Resume at **one site only**, agreed in advance.

`<JOB_UUID>` is the interrupted job's FLARE job ID, which is the same at every
site. It is `flare_job_uuid` in `swarmed training list` and the name of the job's
folder in the workspace. The first 8 or more characters are enough if they are
unique ([CLI](cli.md#7-start-and-watch-training)). Without `<JOB_UUID>`, both
commands take the job of the newest checkpoint at this site.

`training checkpoints` lists the job's checkpoints at this site, newest first.
The Hub needs no record of the job. If it has none, it finds the job by its folder
in the network's workspace and records it when it resumes.

`training resume`:

* takes the newest checkpoint at this site, or the file given with
  `--checkpoint FILE`. It refuses a checkpoint of another job or network.
* Refuses while the current server lists the job, or any other job, as active, or
  when it cannot ask that server. A running job may be this run resumed at
  another site. Do not resume it twice.
* After a switch, also asks the previous server (`previous_server_host` in
  `.active_server.json`). If that server still runs the job, it refuses. If that
  server cannot be reached, it resumes and warns that the server must stay down.
* Skips these checks with `--force`. Use it only once you have made sure that no
  other FL server runs for the network.
* Takes the run's total number of rounds from the job (jobs from SwarmMed 1.0.6
  or later). For older runs, pass `--rounds N` with the original total, except
  at the Hub that ran the run's FL server, which finds it in the job's folders.
  The command stops rather than guess.
* Marks the interrupted job as failed, unless it has already ended.

**Resume from a copied checkpoint.** A Hub that does not train, such as a
coordinating Hub in server-only mode, has no checkpoints. Copy a site's
`swarmmed_resume_checkpoint.pt` to it and pass
`--checkpoint FILE --network <NETWORK_UUID>`. The file names its job and round.
For another model file, also give the job and `--start-round N`, where `N` is the
round the file starts (`next_round` in the `.json` next to a checkpoint).

The new job records its origin in `config/swarmmed_resume.json` of the starting
site's app, and the Hub keeps a list in
`workspaces/<project>/<network>/job/resumed_jobs.json`.

!!! note "FLARE 2.7.1 race in resumed and new jobs"
    A race in NVIDIA FLARE 2.7.1's swarm client controller can end a job after a
    few rounds. One site logs `already running a task: aborting it` and the server
    aborts the job (`FINISHED:EXECUTION_EXCEPTION`) after 90 s. Wait until the
    server has ended that job, or stop it, then resume the **interrupted** job
    again with the same command. The new job starts again from the interrupted
    job's checkpoint.

### Resuming over a slow link

A resumed job carries the checkpoint, and two FLARE deadlines that a new run stays
well within can expire while it is moved over a slow link.

**Deploying the job.** The FL server waits at most `admin_timeout` (10 s as
provisioned) for each site to accept the job. If the starting site is too slow,
the server starts the job without it and the job fails
(`invalid value '<site>' in 'participating_clients'` in the server's log). Set
`SWARMMEDHUB_FLARE_ADMIN_TIMEOUT` (seconds, for example 300) for the process that
starts the FL server, then stop and start the network at that Hub:

* For a start from the CLI or web interface, that is the Celery worker. Put the
  variable under `celery_worker` in `docker-compose.override.yml` and run
  `docker compose up -d celery_worker`. Do not put it in `.env`, because
  `make env` drops variables that `.env.template` does not list
  ([Installation](installation.md#environment-variables)).
* For a server started as in the
  [worked example](breast-mri-worked-example.md#4-start-the-fl-server-coordinating-host),
  add `-e SWARMMEDHUB_FLARE_ADMIN_TIMEOUT=300` to that command.

SwarmMed writes the value into the server's `local/resources.json` before it
starts the server. The value stays when the variable is removed. Set it to 10 to
return to the provisioned value. Set it at the standby site as well.

!!! warning "Restart the server with its original settings"
    The server also takes its image (`SWARMMEDHUB_FLARE_IMAGE`,
    `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE`) and start mode
    (`SWARMMEDHUB_SERVER_ONLY_MODE`) from that process. Without the image
    settings, it comes back in another image with that image's FLARE time limits.
    Without server-only mode, a client for every site is started on that host too.

**Starting the workflow.** The server then waits `start_task_timeout` (10 s in
NVIDIA FLARE 2.7.1) for the starting site to start the workflow. In a resumed run
the first task carries the checkpoint to every other site, which can take minutes.
SwarmMed therefore gives a resumed job 600 s.
`SWARMMEDHUB_SWARM_START_TASK_TIMEOUT` (whole seconds, in the process that submits
the job) overrides this, for new jobs too. SwarmMed also has FLARE check a resumed
job's status reports every 10 s instead of every 2 s, so a long start does not
trip FLARE's 90 s status-report limit.

`swarmed training resume` reminds you of both settings after it submits the job,
unless `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT` is set in its environment. Stopping the
network at the server's Hub ends the jobs on that server, so set the admin timeout
before you resume. If a resumed job fails before its first round, resume the
interrupted job again, not the failed one, which has no checkpoint.

## :material-lan-disconnect: When a site drops out { #when-a-site-drops-out }

Every site must return its result in every round. When one site's training
process ends or its FL client stops, the others wait. Whether FLARE then ends the
job depends on the server's time limits
([Settings](#settings)).
With NVIDIA FLARE 2.7.1's defaults the server aborts the job once the site has not
reported for 90 s. With longer limits, such as the 100 h of the worked example's
image, the job can appear to run for hours.

The Hub's job monitor, which runs every minute in the Celery worker, therefore
warns about a running job when:

* **The FL server reports a site as dropped out.** Its job process is missing, or
  its FL client is dead (no heartbeat for 10 minutes), and the site has not taken
  part since. The monitor reads this from the server's logs, so only the Hub that
  runs the FL server gives this warning.
* **No round has finished** for longer than `SWARMMEDHUB_STALL_WARNING_MINUTES`
  (default 60, `0` turns the check off). Every Hub checks this. A slow first round
  or a model with long rounds also triggers it, so raise the value for such a
  study.

The warning appears under the progress bar on the **Training** page, as a
**Stalled** badge on the dashboard, on the job's admin page, on the **Logs** page,
and in `swarmed training status`, `list` and `watch` (a `warning:` line, and with
`--json` in `warnings`, `stall_warning` and `last_round_at`). It does not change
the job's status. It disappears when the site takes part again, when a round
finishes, or when the job ends.

What to do:

1. Check the named site: is its FL client container running, and what does the
   job's log there say?
2. Stop the job with **Stop Training** on the Training page or
   `swarmed training stop <JOB_UUID>`. FLARE cannot take a site back into a
   running swarm job. The job is recorded as stopped only once the FL server
   confirms ([CLI](cli.md#7-start-and-watch-training)).
3. Once the site can train again, [resume the job](#resuming-the-run). Only
   PyTorch jobs can be resumed. Start other jobs again. The resumed job's progress
   counts the whole run, so it shows 0 % until its first round finishes, and its
   ETA is too short.

## :material-cog-outline: Settings { #settings }

| Variable | Set for | Effect |
|---|---|---|
| `SWARMMEDHUB_RESUME_CHECKPOINTS` | the process that submits the job | `false` stops writing round-start checkpoints. `FL_global_model.pt` is still saved by the aggregating site |
| `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT` | the process that starts the FL server. For CLI and web starts, `celery_worker` in `docker-compose.override.yml` (not `.env`). Applies from the next server start | seconds the FL server waits for each site's reply, for example when deploying a job (provisioned: 10). See [Resuming over a slow link](#resuming-over-a-slow-link) |
| `SWARMMEDHUB_SWARM_MAX_STATUS_REPORT_INTERVAL` | the process that submits the job (`docker exec -e` for the CLI, `app` in `docker-compose.override.yml` for the web interface) | seconds the FL server waits for a site's next status report before it aborts the job. FLARE's default is 90 in 2.7.1. See [Scalability benchmark](scalability-benchmark.md#the-50-site-status-timeout) |
| `SWARMMEDHUB_SWARM_PROGRESS_TIMEOUT` | the process that submits the job, as above | seconds the FL server waits for progress in the workflow before it aborts the job. FLARE's default is 3,600 in 2.7.1 |
| `SWARMMEDHUB_SWARM_START_TASK_TIMEOUT` | the process that submits the job (`docker exec -e` for the CLI, `app` in `docker-compose.override.yml` for the web interface) | whole seconds the FL server waits for the starting site to start the workflow. Default 600 for a resumed job, FLARE's default (10 in 2.7.1) for a new one |
| `SWARMMEDHUB_FLARE_CONNECT_TIMEOUT` | the process that submits the job | seconds the admin session gets to log in to an FL server, and for a resume check also to get an answer. Default 20. An address whose admin port does not accept a connection within 1 s gets at most 5 s |
| `SWARMMEDHUB_STALL_WARNING_MINUTES` | the Celery worker (`.env`) | minutes without a finished round before a running job is flagged as stalled. Default `60`, `0` turns the check off, an invalid value means `60` with a warning in the log |

## :material-check-circle-outline: What has been tested { #testing-status }

* **Unit tests** cover the switch, the server kit, the job changes, the choice of
  checkpoint, the admin session's addresses before and after a switch, the checks
  before a resume, resuming without a job record or from a copied checkpoint, and
  the refusal of `swarmed network start` while a Hub is switched. Docker and the
  FL servers are replaced by stand-ins.
* **A simulator test** (`SWARMMEDHUB_RUN_FLARE_SIMULATOR=1`,
  `apps/training/test_resume_simulator.py`) runs a four-round job, resumes it at
  round 3 for a six-round run, and checks that every site starts round 3 from the
  same weights as before. It passes with NVIDIA FLARE 2.7.1.
* **Rehearsals on two lab machines** in one institution, with three Hubs (a
  server-only coordinating Hub and two training sites, one of them the standby)
  and a small model from the
  [ECG template](https://github.com/KatherLab/SwarmMed/blob/main/examples/ecg_ptbxl/README.md)
  on CPU. The coordinating Hub was killed mid-run, the standby took over with
  `swarmed network failover`, the run was resumed with `swarmed training resume`
  without extra options, and the server was moved back. No completed round was
  lost, and both sites ended with the same final model. The server was also
  restarted in place, and the sites reconnected without any action. FLARE's race
  ended three of six resumed jobs, and resuming the interrupted job again
  completed the run each time. In the same rehearsal, a container on the host
  network got the Docker Engine's version from the Hub's `docker-proxy` on port
  2375 without authentication
  ([Security controls](security-controls.md#host-docker-access)).
* **Across three hospitals**, the FL server was restarted at its host and the
  sites reconnected without any action. A resume over a slow link led to the
  settings in [Resuming over a slow link](#resuming-over-a-slow-link). See
  [Deployment across three hospitals](deployment-across-three-hospitals.md).

Not tested: a failover across hospitals or institutions (VPN, NAT, slow links),
the default runtime image during a failover, a loss during aggregation or job
deployment, a second failover, a switch while the coordinating server is still
reachable, moving the server's address, a coordinating Hub that also trains, Hubs
exchanging status on port 5085 during a failover, larger models or GPUs, the web
interface, and how long detecting the failure and agreeing on the switch take.

!!! tip
    Rehearse a failover with your own sites and a short run before you rely on it
    in a study.
