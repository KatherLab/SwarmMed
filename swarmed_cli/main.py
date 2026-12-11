"""Argparse entrypoint for the swarmed CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .bootstrap import bootstrap_django


class CLIUsageError(ValueError):
    """Raised when argparse encounters a usage error."""


class CLIArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that returns structured usage errors."""

    def error(self, message: str) -> None:
        raise CLIUsageError(message)


def _add_common_options(
    parser: argparse.ArgumentParser, *, suppress_defaults: bool = False
) -> None:
    json_default = argparse.SUPPRESS if suppress_defaults else False
    user_default = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument(
        "--json",
        action="store_true",
        default=json_default,
        help="Emit JSON output.",
    )
    parser.add_argument(
        "--user",
        default=user_default,
        help="Act as this local SwarmMedHub username. Defaults to SWARMED_USER or the OS username.",
    )


def _add_wait_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--wait",
        action="store_true",
        help="Wait for the operation to reach a terminal state.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="Polling interval in seconds while waiting.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Optional timeout in seconds while waiting.",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argparse parser."""
    parser = CLIArgumentParser(prog="swarmed")
    _add_common_options(parser)

    common_parent = argparse.ArgumentParser(add_help=False)
    _add_common_options(common_parent, suppress_defaults=True)

    subparsers = parser.add_subparsers(dest="resource")

    # project
    project_parser = subparsers.add_parser("project", parents=[common_parent])
    project_subparsers = project_parser.add_subparsers(dest="action")

    project_create = project_subparsers.add_parser(
        "create", parents=[common_parent]
    )
    project_create.add_argument("--title", required=True)
    project_create.add_argument("--description", default="")
    project_create.add_argument("--member", action="append", default=[])
    project_create.add_argument("--code-dir", required=True)
    project_create.set_defaults(handler="project_create", command_name="project create")

    project_list = project_subparsers.add_parser("list", parents=[common_parent])
    project_list.set_defaults(handler="project_list", command_name="project list")

    project_show = project_subparsers.add_parser("show", parents=[common_parent])
    project_show.add_argument("project_identifier")
    project_show.set_defaults(handler="project_show", command_name="project show")

    project_use = project_subparsers.add_parser("use", parents=[common_parent])
    project_use.add_argument("project_identifier")
    project_use.set_defaults(handler="project_use", command_name="project use")

    project_update = project_subparsers.add_parser(
        "update", parents=[common_parent]
    )
    project_update.add_argument("project_identifier")
    project_update.add_argument("--title")
    project_update.add_argument("--description")
    project_update.add_argument("--member", action="append", default=None)
    project_update.add_argument("--code-dir")
    project_update.set_defaults(handler="project_update", command_name="project update")

    # data
    data_parser = subparsers.add_parser("data", parents=[common_parent])
    data_subparsers = data_parser.add_subparsers(dest="action")

    data_upload = data_subparsers.add_parser("import", parents=[common_parent])
    data_upload.add_argument("sources", nargs="+")
    data_upload.add_argument("--project")
    data_upload.add_argument("--dest", default="")
    data_upload.set_defaults(handler="data_upload", command_name="data import")

    data_ls = data_subparsers.add_parser("ls", parents=[common_parent])
    data_ls.add_argument("prefix", nargs="?", default="")
    data_ls.add_argument("--project")
    data_ls.set_defaults(handler="data_ls", command_name="data ls")

    data_download = data_subparsers.add_parser(
        "export", parents=[common_parent]
    )
    data_download.add_argument("path")
    data_download.add_argument("--project")
    data_download.add_argument("--out", required=True)
    data_download.set_defaults(handler="data_download", command_name="data export")

    data_mv = data_subparsers.add_parser("mv", parents=[common_parent])
    data_mv.add_argument("source")
    data_mv.add_argument("destination")
    data_mv.add_argument("--project")
    data_mv.set_defaults(handler="data_mv", command_name="data mv")

    data_rm = data_subparsers.add_parser("rm", parents=[common_parent])
    data_rm.add_argument("path")
    data_rm.add_argument("--project")
    data_rm.set_defaults(handler="data_rm", command_name="data rm")

    data_validate = data_subparsers.add_parser(
        "validate", parents=[common_parent]
    )
    data_validate.add_argument("--project")
    _add_wait_options(data_validate)
    data_validate.set_defaults(handler="data_validate", command_name="data validate")

    data_visualize = data_subparsers.add_parser(
        "visualize", parents=[common_parent]
    )
    data_visualize.add_argument("--project")
    _add_wait_options(data_visualize)
    data_visualize.set_defaults(
        handler="data_visualize", command_name="data visualize"
    )

    # network
    network_parser = subparsers.add_parser("network", parents=[common_parent])
    network_subparsers = network_parser.add_subparsers(dest="action")

    network_create = network_subparsers.add_parser(
        "create", parents=[common_parent]
    )
    network_create.add_argument("--project")
    network_create.add_argument("--name", required=True)
    network_create.add_argument("--description", default="")
    network_create.add_argument("--participant", action="append", default=[])
    network_create.add_argument(
        "--server-ip",
        help=(
            "IPv4 address of the FL server (this host) that every site can reach; "
            "it is written into every startup kit. Defaults to this host's "
            "overlay address (NetBird or Tailscale). The command fails if the "
            "address is not a usable IPv4 address, or if it is omitted and the "
            "overlay status is stale, absent or disconnected."
        ),
    )
    network_create.add_argument("--local-test", action="store_true")
    network_create.add_argument(
        "--clients",
        type=int,
        default=2,
        help=(
            "Number of FL clients to provision for a --local-test network "
            "(default: 2). Ignored for real networks, where clients come from "
            "--participant."
        ),
    )
    network_create.add_argument(
        "--no-local-client",
        action="store_true",
        help=(
            "Do not add this host as an extra FL client when creating a real "
            "network. Use this when the local host is server/admin only."
        ),
    )
    network_create.set_defaults(handler="network_create", command_name="network create")

    network_import = network_subparsers.add_parser(
        "import", parents=[common_parent]
    )
    network_import.add_argument("--project")
    network_import.add_argument("--name", required=True)
    network_import.add_argument("--description", default="")
    network_import.add_argument("--package", required=True)
    network_import.add_argument(
        "--expect-fingerprint",
        metavar="VALUE",
        help=(
            "The network fingerprint agreed among the sites. The import is refused, "
            "and nothing is written, if the package has another fingerprint or none "
            "(packages exported by SwarmMed 1.0.4 or earlier). Spaces, colons, "
            "dashes and case are ignored; an empty value is an error."
        ),
    )
    network_import.set_defaults(handler="network_import", command_name="network import")

    network_list = network_subparsers.add_parser("list", parents=[common_parent])
    network_list.add_argument("--project")
    network_list.set_defaults(handler="network_list", command_name="network list")

    network_show = network_subparsers.add_parser("show", parents=[common_parent])
    network_show.add_argument("network_identifier")
    network_show.set_defaults(handler="network_show", command_name="network show")

    network_use = network_subparsers.add_parser("use", parents=[common_parent])
    network_use.add_argument("network_identifier")
    network_use.set_defaults(handler="network_use", command_name="network use")

    network_export = network_subparsers.add_parser(
        "export-package", parents=[common_parent]
    )
    network_export.add_argument("network_identifier")
    network_export.add_argument("--out")
    network_export.set_defaults(
        handler="network_export_package",
        command_name="network export-package",
    )

    network_start = network_subparsers.add_parser(
        "start", parents=[common_parent]
    )
    network_start.add_argument("network_identifier")
    _add_wait_options(network_start)
    network_start.set_defaults(handler="network_start", command_name="network start")

    network_stop = network_subparsers.add_parser("stop", parents=[common_parent])
    network_stop.add_argument("network_identifier")
    _add_wait_options(network_stop)
    network_stop.set_defaults(handler="network_stop", command_name="network stop")

    network_status = network_subparsers.add_parser(
        "status", parents=[common_parent]
    )
    network_status.add_argument("network_identifier")
    network_status.set_defaults(handler="network_status", command_name="network status")

    network_failover = network_subparsers.add_parser(
        "failover",
        parents=[common_parent],
        help="Point this Hub's FL clients and admin connection at another FL server.",
    )
    network_failover.add_argument("network_identifier")
    network_failover.add_argument(
        "--server-host",
        required=True,
        help="IPv4 address of the FL server to use from now on.",
    )
    network_failover.add_argument(
        "--start-server",
        action="store_true",
        help=(
            "Start the FL server at this site first, from the server kit in its "
            "startup package (this site is the standby)."
        ),
    )
    _add_wait_options(network_failover)
    network_failover.set_defaults(
        handler="network_failover", command_name="network failover"
    )

    # training
    training_parser = subparsers.add_parser("training", parents=[common_parent])
    training_subparsers = training_parser.add_subparsers(dest="action")

    training_start = training_subparsers.add_parser(
        "start", parents=[common_parent]
    )
    training_start.add_argument("--network")
    training_start.set_defaults(handler="training_start", command_name="training start")

    training_list = training_subparsers.add_parser("list", parents=[common_parent])
    training_list.add_argument("--project")
    training_list.add_argument("--network")
    training_list.set_defaults(handler="training_list", command_name="training list")

    training_status = training_subparsers.add_parser(
        "status", parents=[common_parent]
    )
    training_status.add_argument("job_identifier", nargs="?")
    training_status.add_argument("--network")
    training_status.set_defaults(handler="training_status", command_name="training status")

    training_watch = training_subparsers.add_parser(
        "watch", parents=[common_parent]
    )
    training_watch.add_argument("job_identifier")
    training_watch.add_argument("--network")
    training_watch.add_argument("--interval", type=float, default=5.0)
    training_watch.add_argument("--timeout", type=float, default=None)
    training_watch.set_defaults(handler="training_watch", command_name="training watch")

    training_stop = training_subparsers.add_parser(
        "stop", parents=[common_parent]
    )
    training_stop.add_argument("job_identifier", nargs="?")
    training_stop.add_argument("--network")
    training_stop.set_defaults(handler="training_stop", command_name="training stop")

    interrupted_job_help = (
        "The interrupted job: its FLARE job ID, which is the same at every site, "
        "or this Hub's record of it (default: the job of the newest round-start "
        "checkpoint at this site)."
    )
    training_checkpoints = training_subparsers.add_parser(
        "checkpoints",
        parents=[common_parent],
        help="List the checkpoints of a job at this site that a run can resume from.",
    )
    training_checkpoints.add_argument(
        "job_identifier", nargs="?", help=interrupted_job_help
    )
    training_checkpoints.add_argument("--network")
    training_checkpoints.set_defaults(
        handler="training_checkpoints", command_name="training checkpoints"
    )

    training_resume = training_subparsers.add_parser(
        "resume",
        parents=[common_parent],
        help="Continue an interrupted run as a new job from the newest checkpoint here.",
    )
    training_resume.add_argument(
        "job_identifier", nargs="?", help=interrupted_job_help
    )
    training_resume.add_argument("--network")
    training_resume.add_argument(
        "--checkpoint",
        help="Model file to start from instead of the newest checkpoint at this site.",
    )
    training_resume.add_argument(
        "--start-round",
        type=int,
        help="Round to start at; needed when the checkpoint's round is unknown.",
    )
    training_resume.add_argument(
        "--rounds",
        type=int,
        help=(
            "Rounds of the whole run. Default: the total recorded in the job at "
            "this site or in its checkpoint; needed for a run started before "
            "SwarmMed 1.0.6, except at the Hub that ran its FL server."
        ),
    )
    training_resume.add_argument(
        "--force",
        action="store_true",
        help=(
            "Submit without asking the FL server, and after a server switch the "
            "previous one, whether it still runs the job, and even while the "
            "network's FL server runs another job."
        ),
    )
    training_resume.set_defaults(
        handler="training_resume", command_name="training resume"
    )

    # results
    results_parser = subparsers.add_parser("results", parents=[common_parent])
    results_subparsers = results_parser.add_subparsers(dest="action")

    results_sync = results_subparsers.add_parser("sync", parents=[common_parent])
    results_sync.add_argument("--project")
    results_sync.set_defaults(handler="results_sync", command_name="results sync")

    results_list = results_subparsers.add_parser("list", parents=[common_parent])
    results_list.add_argument("--project")
    results_list.add_argument("--job")
    results_list.set_defaults(handler="results_list", command_name="results list")

    results_download = results_subparsers.add_parser(
        "export", parents=[common_parent]
    )
    results_download.add_argument("--project")
    results_download.add_argument("--job", required=True)
    results_download.add_argument("--out", required=True)
    results_download.set_defaults(
        handler="results_download", command_name="results export"
    )

    results_visualize = results_subparsers.add_parser(
        "visualize", parents=[common_parent]
    )
    results_visualize.add_argument("--project")
    results_visualize.add_argument("--job", required=True)
    _add_wait_options(results_visualize)
    results_visualize.set_defaults(
        handler="results_visualize", command_name="results visualize"
    )

    results_explain = results_subparsers.add_parser(
        "explain", parents=[common_parent]
    )
    results_explain.add_argument("--project")
    results_explain.add_argument("--job", required=True)
    _add_wait_options(results_explain)
    results_explain.set_defaults(
        handler="results_explain", command_name="results explain"
    )

    results_explanations = results_subparsers.add_parser(
        "explanations", parents=[common_parent]
    )
    results_explanations.add_argument("--project")
    results_explanations.add_argument("--job", required=True)
    results_explanations.add_argument(
        "--run",
        help="Explanation run UUID (default: the newest run with stored explanations).",
    )
    results_explanations.add_argument(
        "--out",
        help=(
            "Write the run's bundle (cases.json and PNG files) to this new or "
            "empty folder."
        ),
    )
    results_explanations.add_argument(
        "--reviews",
        action="store_true",
        help="List every review of each case, not only each reviewer's latest.",
    )
    results_explanations.set_defaults(
        handler="results_explanations", command_name="results explanations"
    )

    results_explain_import = results_subparsers.add_parser(
        "explain-import", parents=[common_parent]
    )
    results_explain_import.add_argument("--project")
    results_explain_import.add_argument("--job", required=True)
    results_explain_import.add_argument(
        "--dir",
        required=True,
        dest="bundle_dir",
        help="Bundle folder (cases.json and PNG files), for example from run_local.",
    )
    results_explain_import.set_defaults(
        handler="results_explain_import", command_name="results explain-import"
    )

    return parser


def _parse_participants(values: list[str]) -> list[dict]:
    participants = []
    for value in values:
        if "=" not in value:
            raise ValueError(
                f"Invalid participant '{value}'. Use NAME=IP."
            )
        name, ip = value.split("=", 1)
        participants.append({"name": name.strip(), "ip": ip.strip()})
    return participants


def _refresh(instance):
    model = instance.__class__
    return model.objects.get(pk=instance.pk)


def _fingerprint_note(fingerprint: str) -> list[str]:
    """The text-mode line that shows a network fingerprint for reading aloud."""
    if not fingerprint:
        return []
    from network.fingerprint import COMPARE_FINGERPRINT_ADVICE, group_fingerprint

    return [
        f"Network fingerprint: {group_fingerprint(fingerprint)}",
        COMPARE_FINGERPRINT_ADVICE,
    ]


def run(args: argparse.Namespace):
    """Run the selected CLI command."""
    bootstrap_django()

    from data import services as data_services
    from network.runtime import get_local_participant_status
    from network import services as network_services
    from project import services as project_services
    from results import services as results_services
    from training import services as training_services
    from .support import (
        CLIState,
        render_output,
        resolve_actor,
        resolve_network,
        resolve_project,
        resolve_training_job,
        wait_for_state,
    )

    command_name = getattr(args, "command_name", "swarmed")
    json_stdout = None
    try:
        user = resolve_actor(getattr(args, "user", None))
        state = CLIState(user=user, json_output=getattr(args, "json", False))
        if state.json_output:
            json_stdout = sys.stdout
            sys.stdout = sys.stderr

        handler_name = getattr(args, "handler", None)
        if not handler_name:
            raise ValueError("No command was provided.")

        result = None

        if handler_name == "project_create":
            project = project_services.create_project(
                author=state.user,
                title=args.title,
                description=args.description,
                member_identifiers=args.member,
                code_dir=args.code_dir,
            )
            result = project_services.serialize_project(project, current_for=state.user)

        elif handler_name == "project_list":
            projects = [
                project_services.serialize_project(project, current_for=state.user)
                for project in project_services.list_user_projects(state.user)
            ]
            result = {"projects": projects}

        elif handler_name == "project_show":
            project = project_services.get_project_for_user(
                state.user, args.project_identifier
            )
            result = project_services.serialize_project(project, current_for=state.user)

        elif handler_name == "project_use":
            project = project_services.get_project_for_user(
                state.user, args.project_identifier
            )
            project_services.set_current_project(state.user, project)
            result = project_services.serialize_project(project, current_for=state.user)

        elif handler_name == "project_update":
            project = project_services.get_project_for_user(
                state.user, args.project_identifier
            )
            project = project_services.update_project(
                actor=state.user,
                project=project,
                title=args.title,
                description=args.description,
                member_identifiers=args.member,
                replace_members=args.member is not None,
                code_dir=args.code_dir,
            )
            result = project_services.serialize_project(project, current_for=state.user)

        elif handler_name == "data_upload":
            project = resolve_project(state, args.project)
            upload_result = data_services.upload_local_sources(
                project, sources=args.sources, destination_folder=args.dest
            )
            state.warnings.extend(
                f"{warning['path']}: {warning['reason']}"
                for warning in upload_result["skipped"]
            )
            if not upload_result["saved"]:
                raise ValueError("No files were imported.")
            result = {
                "project_identifier": str(project.identifier),
                "saved": upload_result["saved"],
            }

        elif handler_name == "data_ls":
            project = resolve_project(state, args.project)
            result = data_services.list_project_data(project, prefix=args.prefix)
            result["project_identifier"] = str(project.identifier)

        elif handler_name == "data_download":
            project = resolve_project(state, args.project)
            result = data_services.download_project_data(
                project, relative_path=args.path, output_path=args.out
            )
            result["project_identifier"] = str(project.identifier)

        elif handler_name == "data_mv":
            project = resolve_project(state, args.project)
            result = data_services.move_project_data(
                project, args.source, args.destination
            )
            result["project_identifier"] = str(project.identifier)

        elif handler_name == "data_rm":
            project = resolve_project(state, args.project)
            result = data_services.delete_project_data(project, args.path)
            result["project_identifier"] = str(project.identifier)

        elif handler_name == "data_validate":
            project = resolve_project(state, args.project)
            run_obj = data_services.start_validation(project, state.user)
            if args.wait:
                run_obj = wait_for_state(
                    fetch=lambda: _refresh(run_obj),
                    status_of=lambda item: item.status,
                    terminal_statuses={"completed", "failed", "cancelled"},
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
            result = data_services.serialize_validation_run(run_obj, project)

        elif handler_name == "data_visualize":
            project = resolve_project(state, args.project)
            run_obj = data_services.start_visualization(project, state.user)
            if args.wait:
                run_obj = wait_for_state(
                    fetch=lambda: _refresh(run_obj),
                    status_of=lambda item: item.status,
                    terminal_statuses={"completed", "failed", "cancelled"},
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
            result = data_services.serialize_visualization_run(run_obj, project)

        elif handler_name == "network_create":
            project = resolve_project(state, args.project)
            if args.local_test:
                network = network_services.create_local_test_network(
                    project=project,
                    actor=state.user,
                    name=args.name,
                    description=args.description,
                    client_count=args.clients,
                )
            else:
                network = network_services.create_network(
                    project=project,
                    actor=state.user,
                    name=args.name,
                    description=args.description,
                    participants=_parse_participants(args.participant),
                    server_ip=args.server_ip,
                    include_local_client=not args.no_local_client,
                )
                from network.overlay import get_local_addresses

                server = network.participants.filter(role="SERVER").first()
                if server and server.ip not in get_local_addresses():
                    state.warnings.append(
                        f"The FL server address {server.ip} is not one of this "
                        "host's overlay addresses, so this Hub will not recognise "
                        "itself as the server. If it is an address of this host, "
                        "add it to SWARMMEDHUB_LOCAL_ADDRESSES."
                    )
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )

        elif handler_name == "network_import":
            project = resolve_project(state, args.project)
            network = network_services.import_network(
                project=project,
                actor=state.user,
                name=args.name,
                description=args.description,
                package_source=str(Path(args.package).expanduser().resolve()),
                expect_fingerprint=args.expect_fingerprint,
            )
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )
            # The site whose kit was imported on its own; "" for a whole package.
            result["package_site"] = getattr(network, "package_site", "")
            if result["package_site"]:
                state.notes.append(f"This is the kit of site {result['package_site']}.")
            state.warnings.extend(network_services.import_warnings(network))
            state.notes.extend(_fingerprint_note(network.package_fingerprint))

        elif handler_name == "network_list":
            project = resolve_project(state, args.project)
            result = {
                "project_identifier": str(project.identifier),
                "networks": [
                    network_services.serialize_network(
                        network, current_for=state.user
                    )
                    for network in network_services.list_project_networks(project)
                ],
            }

        elif handler_name == "network_show":
            network = resolve_network(state, network_identifier=args.network_identifier)
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )
            state.notes.extend(_fingerprint_note(network.package_fingerprint))

        elif handler_name == "network_use":
            network = resolve_network(state, network_identifier=args.network_identifier)
            network_services.set_current_network(state.user, network)
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )

        elif handler_name == "network_export_package":
            import hashlib

            network = resolve_network(state, network_identifier=args.network_identifier)
            zip_buffer = network_services.export_startup_package(network)
            out_path = (
                Path(args.out).expanduser().resolve()
                if args.out
                else Path.cwd() / f"{network.name.replace(' ', '_')}_startup_kits.zip"
            )
            out_path.parent.mkdir(parents=True, exist_ok=True)
            package_bytes = zip_buffer.getvalue()
            out_path.write_bytes(package_bytes)
            result = {
                "network_identifier": str(network.identifier),
                "output_path": str(out_path),
                "package_fingerprint": network.package_fingerprint,
                "package_sha256": hashlib.sha256(package_bytes).hexdigest(),
            }
            state.notes.extend(_fingerprint_note(network.package_fingerprint))

        elif handler_name == "network_start":
            network = resolve_network(state, network_identifier=args.network_identifier)
            network = network_services.start_network(network, state.user)
            if args.wait:
                network = wait_for_state(
                    fetch=lambda: _refresh(network),
                    status_of=lambda item: item.status,
                    terminal_statuses={"RUNNING", "ERROR"},
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
                if network.status == "ERROR":
                    from network.failover import (
                        active_server_record,
                        admin_session_pin,
                        is_switched,
                    )

                    message = (
                        f"Network '{network.name}' did not start (status ERROR). "
                        "The cause is in the network's log in the web interface "
                        "and in the worker log."
                    )
                    # After a switch to a server another site started, the
                    # worker refuses to start this Hub's own FL server
                    # (network.failover.server_start_refusal). Only the worker
                    # knows its mode, and it never refuses in client-only mode,
                    # so the switch is named only as a possible reason.
                    record = active_server_record(network)
                    switched_to = admin_session_pin(record)
                    if switched_to and is_switched(network, record):
                        message += (
                            " If the log says that 'swarmed network start' does "
                            "not start this Hub's own FL server: this Hub uses the "
                            f"FL server at {switched_to}, which another site "
                            "started; see 'When the Hub that ran the server comes "
                            "back' in docs/server-failover.md."
                        )
                    raise ValueError(message)
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )

        elif handler_name == "network_stop":
            network = resolve_network(state, network_identifier=args.network_identifier)
            network = network_services.stop_network(network, state.user)
            if args.wait:
                network = wait_for_state(
                    fetch=lambda: _refresh(network),
                    status_of=lambda item: item.status,
                    terminal_statuses={"STOPPED", "ERROR"},
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )

        elif handler_name == "network_status":
            network = resolve_network(state, network_identifier=args.network_identifier)
            serialized = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )
            try:
                live_status = get_local_participant_status(network)
                for participant in serialized["participants"]:
                    participant["status"] = live_status.get(
                        participant["identifier"], participant["status"]
                    )
            except Exception:
                pass
            try:
                serialized["fl_server"] = network_services.describe_server_switch(network)
            except Exception:
                pass
            result = serialized
            state.notes.extend(_fingerprint_note(network.package_fingerprint))

        elif handler_name == "network_failover":
            network = resolve_network(state, network_identifier=args.network_identifier)
            network = network_services.failover_network(
                network,
                state.user,
                server_host=args.server_host,
                start_server=args.start_server,
            )
            if args.wait:
                # failover_network sets STARTING. A Hub without client containers
                # then keeps a stopped or provisioned network's status.
                network = wait_for_state(
                    fetch=lambda: _refresh(network),
                    status_of=lambda item: item.status,
                    terminal_statuses={"RUNNING", "ERROR", "STOPPED", "PROVISIONED"},
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
                if network.status == "ERROR":
                    raise ValueError(
                        f"The switch of network '{network.name}' to the FL server at "
                        f"{args.server_host} failed (status ERROR). The cause is in the "
                        "network's log in the web interface and in the worker log."
                    )
            result = network_services.serialize_network(
                network, current_for=state.user, include_participants=True
            )
            result["fl_server"] = network_services.describe_server_switch(network)

        elif handler_name == "training_start":
            network = resolve_network(state, network_identifier=args.network)
            job = training_services.submit_training_job(
                actor=state.user, network=network
            )
            result = training_services.serialize_training_job(job)

        elif handler_name == "training_list":
            network = None
            project = None
            if args.network:
                network = resolve_network(state, network_identifier=args.network)
                project = network.project
            elif args.project:
                project = resolve_project(state, args.project)
            else:
                try:
                    project = resolve_project(state)
                except LookupError:
                    project = None

            jobs = training_services.list_training_jobs(
                project=project, network=network
            )
            jobs = [
                training_services.serialize_training_job(job)
                for job in jobs
                if project_services.user_can_access_project(state.user, job.project)
            ]
            state.warnings.extend(
                f"Job {job['identifier']}: {job['stall_warning']}"
                for job in jobs
                if job.get("stall_warning")
            )
            result = {"jobs": jobs}

        elif handler_name == "training_status":
            network = None
            if args.network:
                network = resolve_network(state, network_identifier=args.network)
            elif args.job_identifier:
                job = resolve_training_job(
                    state, job_identifier=args.job_identifier, required=True
                )
                network = job.network
            else:
                network = resolve_network(state)
            # A named job must be found; without one, the network's latest job.
            job = resolve_training_job(
                state,
                job_identifier=args.job_identifier,
                network=network,
                required=bool(args.job_identifier),
            )
            result = training_services.get_training_status_payload(
                network=network, job=job
            )
            if result.get("stall_warning"):
                state.warnings.append(result["stall_warning"])

        elif handler_name == "training_watch":
            job = resolve_training_job(
                state,
                job_identifier=args.job_identifier,
                network=resolve_network(
                    state,
                    network_identifier=args.network,
                    required=not bool(args.job_identifier),
                )
                if args.network
                else None,
            )
            last_signature = None
            last_warning = ""
            while True:
                # The worker's job monitor updates the job, its stall warning too.
                job.refresh_from_db()
                payload = training_services.get_training_status_payload(
                    network=job.network, job=job
                )
                signature = (
                    payload.get("status"),
                    payload.get("progress"),
                    payload.get("job_id"),
                )
                if not state.json_output and signature != last_signature:
                    print(
                        f"{payload.get('status')} {payload.get('progress', 0)}% "
                        f"(job={payload.get('job_id')})"
                    )
                    last_signature = signature
                warning = payload.get("stall_warning") or ""
                if not state.json_output and warning and warning != last_warning:
                    print(f"warning: {warning}")
                last_warning = warning
                if str(payload.get("status", "")).upper() in {
                    "COMPLETED",
                    "FAILED",
                    "STOPPED",
                }:
                    result = payload
                    break
                if args.timeout is not None and args.timeout <= 0:
                    result = payload
                    break
                if args.timeout is not None:
                    args.timeout -= args.interval
                import time

                time.sleep(args.interval)
            if result.get("stall_warning"):
                state.warnings.append(result["stall_warning"])

        elif handler_name == "training_stop":
            network = (
                resolve_network(state, network_identifier=args.network)
                if args.network
                else resolve_network(state)
            )
            # A named job must be found: never stop another one instead.
            job = resolve_training_job(
                state,
                job_identifier=args.job_identifier,
                network=network,
                required=bool(args.job_identifier),
            )
            job = training_services.stop_training_job(
                actor=state.user, network=network, job=job
            )
            result = training_services.serialize_training_job(job)

        elif handler_name in {"training_checkpoints", "training_resume"}:
            checkpoint = getattr(args, "checkpoint", None)
            if args.network:
                network = resolve_network(state, network_identifier=args.network)
            elif args.job_identifier or checkpoint:
                # The job's record or folders, or the checkpoint, name the
                # network; a checkpoint that names no job, the current one.
                network = None
            else:
                network = resolve_network(state)
            # The job needs no record here: the standby, for one, may have none.
            found = training_services.locate_interrupted_job(
                user=state.user,
                identifier=args.job_identifier,
                network=network,
                checkpoint_path=checkpoint,
            )
            if handler_name == "training_checkpoints":
                total_rounds, total_rounds_from = (
                    training_services.resolve_run_total(
                        network=found.network,
                        flare_uuid=found.flare_uuid,
                        required=False,
                    )
                )
                result = {
                    "job_identifier": (
                        str(found.record.identifier) if found.record else None
                    ),
                    "flare_job_id": found.flare_uuid,
                    "network_identifier": str(found.network.identifier),
                    "found_by": found.found_by,
                    "total_rounds": total_rounds,
                    "total_rounds_from": total_rounds_from,
                    "checkpoints": training_services.list_resume_checkpoints(
                        found.network, found.flare_uuid
                    ),
                }
            else:
                new_job = training_services.resume_training_job(
                    actor=state.user,
                    network=found.network,
                    from_job=found.record,
                    flare_job_uuid=found.flare_uuid,
                    checkpoint_path=checkpoint,
                    start_round=args.start_round,
                    total_rounds=args.rounds,
                    force=args.force,
                    warnings=state.warnings,
                )
                result = training_services.serialize_training_job(new_job)
                timeout_hint = training_services.resume_timeout_hint()
                if timeout_hint:
                    state.warnings.append(timeout_hint)

        elif handler_name == "results_sync":
            project = resolve_project(state, args.project)
            results_services.sync_results(project, asynchronous=False)
            result = {
                "project_identifier": str(project.identifier),
                "synchronized": True,
            }

        elif handler_name == "results_list":
            project = resolve_project(state, args.project)
            result = {
                "project_identifier": str(project.identifier),
                "results": results_services.list_results(
                    project, job_identifier=args.job
                ),
            }

        elif handler_name == "results_download":
            project = resolve_project(state, args.project)
            result = results_services.download_results_to_directory(
                project, output_dir=args.out, job_identifier=args.job
            )

        elif handler_name == "results_visualize":
            project = resolve_project(state, args.project)
            run_obj = results_services.start_results_visualization(
                project=project, user=state.user, job_identifier=args.job
            )
            if args.wait:
                run_obj = wait_for_state(
                    fetch=lambda: _refresh(run_obj),
                    status_of=lambda item: item.status,
                    terminal_statuses={"completed", "failed", "cancelled"},
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
            result = results_services.serialize_results_visualization_run(run_obj)

        elif handler_name == "results_explain":
            from results import explanations as explain_services

            project = resolve_project(state, args.project)
            run_obj = explain_services.start_results_explanation(
                project=project, user=state.user, job_identifier=args.job
            )
            if args.wait:
                run_obj = wait_for_state(
                    fetch=lambda: _refresh(run_obj),
                    status_of=lambda item: item.status,
                    terminal_statuses=set(explain_services.TERMINAL_STATUSES),
                    interval_seconds=args.interval,
                    timeout_seconds=args.timeout,
                )
            result = explain_services.serialize_explanation_run(run_obj)

        elif handler_name == "results_explanations":
            from results import explanations as explain_services

            project = resolve_project(state, args.project)
            if args.out:
                from swarmmed_explain.bundle import check_destination

                # Refuse an unusable folder before the listing counts as the
                # user having seen the run's output.
                check_destination(Path(args.out).expanduser().resolve())
            result = explain_services.describe_explanations(
                project,
                state.user,
                job_identifier=args.job,
                run_identifier=args.run,
                include_reviews=args.reviews,
            )
            if args.out:
                exported = explain_services.export_explanations_to_directory(
                    project,
                    state.user,
                    output_dir=args.out,
                    job_identifier=args.job,
                    run_identifier=args.run,
                )
                result["output_dir"] = exported["output_dir"]
                result["written_files"] = exported["written_files"]

        elif handler_name == "results_explain_import":
            from results import explanations as explain_services

            project = resolve_project(state, args.project)
            run_obj = explain_services.import_explanation_bundle(
                project=project,
                user=state.user,
                job_identifier=args.job,
                bundle_dir=args.bundle_dir,
            )
            result = explain_services.serialize_explanation_run(run_obj)
            if run_obj.job_id is None and not explain_services.job_has_result_files(
                project, run_obj.flare_job_id
            ):
                state.warnings.append(
                    "The job has no training record and no result files, so the "
                    "Results page does not list it; use `swarmed results "
                    "explanations` to see the imported explanations."
                )

        else:
            raise ValueError(f"Unsupported command handler '{handler_name}'.")

        if json_stdout is not None:
            sys.stdout = json_stdout
            json_stdout = None
        render_output(
            ok=True,
            command=command_name,
            result=result,
            warnings=state.warnings,
            json_output=state.json_output,
            notes=state.notes,
        )
        return 0
    except (ValueError, LookupError, PermissionError) as exc:
        if json_stdout is not None:
            sys.stdout = json_stdout
            json_stdout = None
        render_output(
            ok=False,
            command=command_name,
            warnings=[],
            errors=[str(exc)],
            json_output=getattr(args, "json", False),
        )
        return 2
    except KeyboardInterrupt:
        if json_stdout is not None:
            sys.stdout = json_stdout
            json_stdout = None
        render_output(
            ok=False,
            command=command_name,
            errors=["Interrupted."],
            json_output=getattr(args, "json", False),
        )
        return 1
    except Exception as exc:  # pragma: no cover - defensive boundary
        if json_stdout is not None:
            sys.stdout = json_stdout
            json_stdout = None
        render_output(
            ok=False,
            command=command_name,
            errors=[f"Unexpected failure: {exc}"],
            json_output=getattr(args, "json", False),
        )
        return 1


def main(argv: list[str] | None = None) -> int:
    """Console script entrypoint."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except CLIUsageError as exc:
        raw_argv = argv if argv is not None else sys.argv[1:]
        json_output = "--json" in raw_argv
        if json_output:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "command": "swarmed",
                        "result": None,
                        "warnings": [],
                        "errors": [str(exc)],
                    },
                    indent=2,
                )
            )
        else:
            parser.print_usage(sys.stderr)
            print(f"{parser.prog}: error: {exc}", file=sys.stderr)
        return 2
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
        return code
    if not getattr(args, "handler", None):
        parser.print_help()
        return 2
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
