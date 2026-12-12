---
icon: material/chart-line
title: Scalability benchmark
description: Report on how start-up time, round time and coordinator traffic grow with the number of sites, measured with 3 to 50 simulated sites on one host.
---

# Scalability benchmark

This report shows how SwarmMed's own costs grow as a swarm network grows from 3
to 50 sites, and what that implies for planning a real study. It is for
operators and study coordinators who need to size a deployment. All sites ran as
containers on a single host, so the results describe the platform's overhead,
not the performance of a real multi-site network.

!!! info "Summary"
    * Starting the participants costs about 1.4 s per site.
    * Mean round time grew from 43 s at 3 sites to 804 s at 50 sites. Most of it
      was local training competing for the same CPUs, not coordination.
    * Coordinator traffic grew from 0.7 MB to 110 MB per round with this tiny
      model. For a real model, the payload grows linearly with the number of
      sites.
    * The first 50-site run aborted on NVIDIA FLARE's 90 s status-report
      timeout. It completed with
      `SWARMMEDHUB_SWARM_MAX_STATUS_REPORT_INTERVAL=600`.

## :material-cog-outline: Set-up { #set-up }

| | Benchmark | [Breast MRI worked example](breast-mri-worked-example.md) |
|---|---|---|
| Sites | 3, 5, 10, 20 and 50 | 3 |
| Network | local-test network, every FL server and client as a Docker container on one host, connected by a Docker bridge network | three training hosts, plus a fourth for the platform and the FL server, connected over a Tailscale overlay |
| Host | the worked example's coordinating host: 24 logical CPUs, 62 GiB of RAM, also running the live Hub stack | see [Hardware](hardware.md) |
| Compute | CPU only | GPU |
| Runtime image | `swarmcloud-app:latest`, the platform's own image (NVIDIA FLARE 2.7.1, PyTorch 2.10) | `odelia:paper-apr2026` (`jefftud/odelia@sha256:35b600ea…`, MediSwarm's fork of NVFlare, PyTorch 2.2.2) |
| Model and data | tabular model from `examples/pytorch` (2,689 parameters, about 11.5 kB). The same 1,000-row synthetic dataset at every client, 5 epochs per round | MST, 94 MB checkpoint. Each site its own share of the Duke breast-MRI data |
| Rounds | 3 | 20 |

The runs at 3, 5, 10 and 20 sites took place on 22 September 2026, one run per
size. The two 50-site attempts followed on 9 October 2026. The first aborted (see
[The 50-site status timeout](#the-50-site-status-timeout)). The second completed.

The small model was chosen so that round time would measure coordination. It did
not. Training takes about a second when one client runs alone, but all clients
trained at the same time on the same CPUs. The resulting contention filled most
of each round. Running everything on one host also removes wide-area links and
adds resource sharing between sites. The round times therefore neither isolate
coordination nor predict performance when each site has its own hardware.

## :material-flask-outline: Method { #method }

A benchmark script, not included in the repository, ran the CLI inside the Hub's
app container. For each network size N it:

1. Created the network. This is timed as *provisioning*:

    ```bash
    docker exec -w /app swarmmedhub python3 -m swarmed_cli.main \
        network create --user <hub-user> --project <ID> --name scale-20 --local-test --clients 20
    ```

2. Started the network by calling the start task directly in a Django shell in
   the app container, not through the worker queue. The runtime image was forced
   to `swarmcloud-app:latest` (`SWARMMEDHUB_FLARE_IMAGE`,
   `SWARMMEDHUB_FORCE_CONFIGURED_IMAGE=true`) and GPUs were switched off
   (`SWARMMEDHUB_ENABLE_GPU=false`). This is timed as *start all*.
3. Submitted a job with `training start --network <NET>` and
   `SWARMMEDHUB_SWARM_ROUNDS=3`. This is timed as *job submit*.
4. Measured the time from the end of job submission until the FL server's
   container log showed `Server runner finished`, checked every 10 s. *Mean
   round* is this time divided by three. It includes training, coordination,
   shutdown and polling delay.
5. Took one `docker stats` reading of the network's containers for network
   traffic.

The figure is in `docs/assets/scalability/`. The analysis script is
`experiments/duke_mst_cli/build_scalability_report.py`, which reads
`results/scalability/scalability_raw.csv` and writes `scalability_summary.md`,
`scalability.png` and `scalability.svg`. The raw measurements
(`results/scalability/scalability_raw.csv`, `benchmark.log` and `n50_logs/`) and
the FLARE logs used for the breakdown below are not in the repository, because
`results/` and `workspaces/` are git-ignored.

## :material-chart-box-outline: Results { #results }

| Sites | Provisioning (s) | Start all (s) | Job submit (s) | Mean round (s) | Coordinator traffic/round (MB) |
|---|---|---|---|---|---|
| 3 | 4.4 | 7.3 | 12.5 | 43 | 0.7 |
| 5 | 4.4 | 10.1 | 12.5 | 110 | 2.1 |
| 10 | 4.6 | 17.2 | 12.6 | 204 | 6.8 |
| 20 | 4.9 | 31.2 | 12.9 | 338 | 20.2 |
| 50 | 5.6 | 73.0 | 8.1 | 804 | 110.0 |

The table and the figure contain completed runs only. The 50-site run used
`SWARMMEDHUB_SWARM_MAX_STATUS_REPORT_INTERVAL=600`. The smaller runs used
NVIDIA FLARE's defaults. There is one completed run per size, so the results do
not show run-to-run variability or a capacity limit.

![Single-host benchmark versus number of sites](assets/scalability/scalability.png)

### Provisioning and job submission

Provisioning took 4.4 to 5.6 s across the completed runs. Job submission took
12.5–12.9 s at 3–20 sites and 8.1 s at 50 sites. Both timings include connecting
to the FL server.

### Starting the participants

Start-up grows linearly, at about 1.4 s per site. The platform launches the
server and client containers one after another, about 1.4 s each. Registration
with the server finishes a few seconds after the measured interval. At 20 sites
the last client registered about 6 s after it ended. This cost is paid once per
network start.

### Round time

A descriptive linear fit over all five sizes gives 15.7·N + 24 s per round. The
earlier fit to 3–20 sites predicted about 847 s at 50 sites. The completed run
measured 804 s.

Most of the round time is local training, not coordination. In the FLARE logs at
3–20 sites, 86–98 % of the measured time fell within local training on the
shared CPUs:

* Local training, from the first client starting to the last client finishing,
  took a mean of 37, 105, 199 and 329 s per round at 3, 5, 10 and 20 sites. In
  the final round at three sites the span was only 2.1 s.
* The hand-off between rounds (aggregation, and passing the model on through the
  server) took 0.8–2.1 s at every size from 3 to 20 sites.

This breakdown was not repeated at 50 sites. The swarm workflow needs every
site's response to complete a round.

### Coordinator traffic

Coordinator traffic is the bytes in plus out of the FL server container since it
started, read once after the run and divided by the three rounds. It grew
roughly as N^1.76 across the five completed runs. At 50 sites the server received
185 MB and sent 145 MB, which gives 110 MB per round.

With an 11.5 kB model, model updates are only a small part of this traffic. The
counters also include registration, job deployment and control messages, and
they grow with how long a run lasts. At 3–20 sites each site's traffic rose from
0.8 MB in the 2-minute run at 3 sites to 3.1 MB in the 17-minute run at 20 sites,
and the larger runs lasted longer because of the CPU contention. The fitted
exponent therefore does not describe how the model payload scales.

Model updates are relayed through the coordinating host, not sent site to site
(see [Threat model](threat-model.md#3-the-coordinating-host-sees-model-updates-default-configuration)).
For a real model this payload dominates and grows linearly with N.

## :material-timer-sand: The 50-site status timeout { #the-50-site-status-timeout }

The first 50-site attempt aborted during the third round. The server log
records `client fl-client-48 didn't report status for 90.0 seconds`. NVIDIA FLARE
2.7.1's server controller allows at most 90 s between received client status
reports by default, with a separate progress timeout of 3,600 s. The log shows
that the status-report deadline was missed. It does not show why the reports
stopped. The aborted attempt is kept in the raw CSV with status `aborted` and is
left out of the results table and the figure.

For the rerun, only the status limit was raised. The generated server
configuration contained `max_status_report_interval: 600.0`. All three rounds
completed in 2,412 s, or 804 s per round.

!!! warning
    600 s is the value measured to work for this benchmark. It is not a general
    recommendation.

SwarmMed exposes these server limits as environment variables, all in seconds:

| Variable | Sets | Set in |
|---|---|---|
| `SWARMMEDHUB_SWARM_MAX_STATUS_REPORT_INTERVAL` | maximum interval between client status reports | the process that submits the job |
| `SWARMMEDHUB_SWARM_PROGRESS_TIMEOUT` | progress timeout of the server controller | the process that submits the job |
| `SWARMMEDHUB_SWARM_START_TASK_TIMEOUT` | start timeout of the swarm workflow | the process that submits the job |
| `SWARMMEDHUB_FLARE_ADMIN_TIMEOUT` | the FL server's admin timeout | the process that starts the FL server |

See [Server failover settings](server-failover.md#settings)
for details. These overrides configure the server controller. They do not change
the client-side task deadlines.

Set the status limit before you submit the job. For a CLI submission on a Hub
host:

```bash
docker exec -w /app \
    -e SWARMMEDHUB_SWARM_MAX_STATUS_REPORT_INTERVAL=600 \
    -e SWARMMEDHUB_SWARM_ROUNDS=3 \
    swarmmedhub python3 -m swarmed_cli.main \
    training start --user <hub-user> --network <NET>
```

For a submission from the web interface, the variable must be in the app
process's environment.

## :material-monitor-eye: Job monitor and concurrent networks { #job-monitor-and-concurrent-networks }

Every 60 s the platform's job-monitoring task opens blocking NVIDIA FLARE admin
sessions. It does this for networks in RUNNING, STARTING or PROVISIONED state and
for running jobs with a local workspace and an admin target. Only one pass runs
at a time. A pass that falls due while another is still running is skipped. A
cache lock enforces this and is held for at most 10 minutes. Passes overlap only
if the cache cannot be reached.

During the September measurements the monitor also polled completed jobs. Three
registered networks and their jobs were then enough to occupy the worker's eight
slots, and network starts queued behind them. Since 9 October 2026 completed jobs
are no longer polled. Stopping a network also marks its unfinished jobs STOPPED,
which removes both from the monitor's polling.

A pass visits the networks one after another in a single task, so it occupies at
most one worker slot. It still opens one blocking admin session per active
network, each allowed up to 10 s to connect. As registered networks accumulate, a
pass takes longer, passes that fall due meanwhile are skipped, and job status and
progress are updated less often. This limits how many studies one installation
can host at the same time, independent of how many sites each study has. At how
many networks this becomes noticeable has not been measured.

## :material-lightbulb-on-outline: What this means for a real study { #what-this-means-for-a-real-study }

For the breast-MRI example (94 MB checkpoint), each round the model goes out to
the N − 1 sites other than the one sending it, and N − 1 updates come back to
that round's aggregating site. Every copy passes through the coordinating host.
It therefore receives about `2 × (N − 1) × 94 MB` per round and sends the same
amount on. Its link carries twice that in total. At the end of a study the final
model goes out once more.

| Sites | Each direction, per round | Each direction, 20 rounds + final distribution |
|---|---|---|
| 3 | 0.38 GB | 7.7 GB |
| 5 | 0.75 GB | 15 GB |
| 10 | 1.7 GB | 35 GB |
| 20 | 3.6 GB | 73 GB |
| 50 | 9.2 GB | 189 GB |

These values are computed from the relay pattern, not measured. They use decimal
GB, and the 20-round column includes the final distribution. For comparison, the
worked example (3 sites, 20 rounds, MST model) recorded 9.76 GB received and
9.38 GB sent at the coordinating server over the container's lifetime. That
lifetime also included a 2-round smoke job. The expected value for the two jobs
was about 8.7 GB in each direction.

The practical limits for a real study are:

1. **The slowest site.** The platform waits for every site in every round. The
   swarm controller's minimum number of responses is fixed at the number of
   sites. One site with a smaller GPU, more data or a slower link sets the pace
   for the whole consortium. This benchmark did not measure that cost, because
   all simulated sites did identical work on one host.
2. **Coordinator bandwidth.** At 20 sites and a 94 MB model, the coordinating
   host relays roughly 73 GB in each direction (about 146 GB in total) over a
   20-round study. At 50 sites it is about 189 GB in each direction. Plan the
   coordinating site's link for this, and prefer a smaller model where the
   science allows it.
3. **Coordination and time limits.** The gap between rounds was 0.8–2.1 s at
   3–20 sites, with a model too small for transfer time to matter. At 50 sites
   the default status deadline caused an abort. A longer deadline was enough for
   this workload.

A round of the worked example (three sites, 94 MB model) took about 9 minutes.
Up to 20 sites, the platform's start-up and between-round costs measured here
are small next to that. Beyond 20 sites, revisit the wait-for-all pattern and the
relay topology. SwarmMed cannot currently close a round without every site, so
tolerating late sites would need a platform change.

## :material-alert-circle-outline: Limitations { #limitations }

* All sites ran on one host. The results exclude wide-area links and include CPU
  contention between sites.
* One completed run per size. Run-to-run variability is unknown.
* The model was tiny, so the traffic measurements do not reflect model payload.
* The training-time breakdown covers 3–20 sites only.
* The 50-site result does not validate larger consortia, wide-area links or large
  models at that size.
* The benchmark script and raw measurements are not in the repository.
