"""Switching a site to a standby FL server (network.failover)."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from swarmed_cli.main import build_parser, main

from project.models import Project
from training import runtime as training_runtime

from . import tasks as network_tasks
from .failover import (
    ACTIVE_SERVER_FILE,
    FLARE_ADMIN_TIMEOUT_ENV,
    active_server_host_for_startup,
    admin_session_pin,
    apply_flare_admin_timeout,
    ensure_server_kit_complete,
    is_valid_server_host,
    network_prod_dir,
    previous_server_host,
    set_server_admin_timeout,
    write_active_server,
)
from .models import SwarmNetwork, SwarmParticipant
from .services import describe_server_switch, import_network
from .utils import create_startup_kits_zip


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


def _make_kits(prod_dir: Path, clients=("node-A", "node-B"), server_host="100.64.0.1"):
    """A provisioned prod_00 folder with a server, client and admin kits."""
    _write_json(
        prod_dir / "server" / "startup" / "fed_server.json",
        {"servers": [{"service": {"target": "server:8002"}, "admin_port": 8003}]},
    )
    (prod_dir / "server" / "startup" / "server.key").write_text("not a real key")
    _write_json(
        prod_dir / "server" / "local" / "resources.json.default", {"format_version": 2}
    )
    for client in clients:
        _write_json(prod_dir / client / "startup" / "fed_client.json", {"servers": []})
        (prod_dir / client / "startup" / "server_host.txt").write_text(server_host)
        (prod_dir / client / "local").mkdir(parents=True, exist_ok=True)
    admin = prod_dir / "admin-node-A@nvidia.com" / "startup"
    _write_json(admin / "fed_admin.json", {"admin": {}})
    (admin / "server_host.txt").write_text(server_host)


def _certificates(*names):
    """A root CA certificate and one certificate it issued per name, as PEM text.

    An export reads the certificates' fingerprints into the package's manifest.
    """
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    def issue(subject, public_key, signing_key, ca):
        now = datetime.now(UTC)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]))
            .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "root")]))
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=30))
            .add_extension(
                x509.BasicConstraints(ca=ca, path_length=None), critical=True
            )
            .sign(signing_key, hashes.SHA256())
        )
        return certificate.public_bytes(serialization.Encoding.PEM).decode()

    def new_key():
        return ec.generate_private_key(ec.SECP256R1())

    root_key = new_key()
    root = issue("root", root_key.public_key(), root_key, True)
    return root, {
        name: issue(name, new_key().public_key(), root_key, False) for name in names
    }


def _comm_config(internal_host):
    return {
        "allow_adhoc_conns": False,
        "backbone_conn_gen": 2,
        "internal": {
            "scheme": "tcp",
            "resources": {"host": internal_host, "connection_security": "clear"},
        },
    }


def _add_flare_files(prod_dir: Path) -> None:
    """Give the kits of _make_kits the other files NVFlare 2.7.1 provisioning writes."""
    root_ca, certificates = _certificates(
        "server", "node-A", "node-B", "admin-node-A@nvidia.com"
    )
    server_host = (prod_dir / "node-A" / "startup" / "server_host.txt").read_text()
    server = prod_dir / "server"
    (server / "startup" / "rootCA.pem").write_text(root_ca)
    (server / "startup" / "server.crt").write_text(certificates["server"])
    (server / "startup" / "server_host.txt").write_text(server_host)
    for name in ("signature.json", "start.sh", "stop_fl.sh", "sub_start.sh"):
        (server / "startup" / name).write_text("server")
    # The server runs its jobs in its own container, where 'server' is itself.
    _write_json(server / "local" / "comm_config.json", _comm_config("server"))
    for name in (
        "authorization.json.default",
        "log_config.json.default",
        "privacy.json.sample",
        "signature.json",
    ):
        _write_json(server / "local" / name, {"role": "server"})
    for site in ("node-A", "node-B"):
        (prod_dir / site / "startup" / "rootCA.pem").write_text(root_ca)
        (prod_dir / site / "startup" / "client.crt").write_text(certificates[site])
        for name in (
            "client.key",
            "signature.json",
            "start.sh",
            "stop_fl.sh",
            "sub_start.sh",
        ):
            (prod_dir / site / "startup" / name).write_text(site)
        for name in (
            "authorization.json.default",
            "log_config.json.default",
            "privacy.json.sample",
            "resources.json.default",
        ):
            _write_json(prod_dir / site / "local" / name, {"site": site})
    # A kit provisioned with a client listening address has its own; node-B's
    # kit has none, so FLARE uses its default internal host, localhost.
    _write_json(
        prod_dir / "node-A" / "local" / "comm_config.json", _comm_config("localhost")
    )
    admin = prod_dir / "admin-node-A@nvidia.com" / "startup"
    (admin / "rootCA.pem").write_text(root_ca)
    (admin / "client.crt").write_text(certificates["admin-node-A@nvidia.com"])
    for name in ("client.key", "fl_admin.sh"):
        (admin / name).write_text("admin")
    _write_json(
        prod_dir / ".client_admin_map.json", {"node-A": "admin-node-A@nvidia.com"}
    )


def _leave_kits_in_site_folder(prod_dir: Path, site: str) -> None:
    """Recreate what an import before the fix left: the copies, and the originals."""
    shutil.copytree(prod_dir / "server" / "startup", prod_dir / site / "server_startup")
    shutil.copytree(prod_dir / "server" / "local", prod_dir / site / "server_local")
    admin = prod_dir / f"admin-{site}@nvidia.com" / "startup"
    if admin.is_dir():
        shutil.copytree(admin, prod_dir / site / "admin_startup")


def _flare_reads(workspace: Path, file_name: str):
    """The file NVFlare 2.7.1 loads for ``file_name`` in a workspace, or None."""
    from nvflare.fuel.utils.config_factory import ConfigFactory

    _format, path = ConfigFactory.search_config_format(file_name, [str(workspace)])
    return Path(path) if path else None


def _site_kits(network) -> dict[str, list[tuple[str, bytes]]]:
    """Each site's kit in the package a Hub exports, as (name, content) pairs."""
    kits = {}
    with zipfile.ZipFile(create_startup_kits_zip(network)) as bundle:
        for name in bundle.namelist():
            if name.endswith(".zip"):
                with zipfile.ZipFile(io.BytesIO(bundle.read(name))) as kit:
                    kits[name.removesuffix(".zip")] = [
                        (info.filename, kit.read(info)) for info in kit.infolist()
                    ]
    return kits


def _internal_host(workspace: Path) -> str:
    """The host a site's FLARE processes use between parent and job process."""
    from nvflare.fuel.f3.cellnet.connector_manager import ConnectorManager
    from nvflare.fuel.f3.comm_config import CommConfigurator
    from nvflare.fuel.utils.config_service import ConfigService

    ConfigService.reset()
    CommConfigurator.reset()
    try:
        # As FLClientStarterConfiger does in a client's parent and job processes.
        ConfigService.initialize(section_files={}, config_path=[str(workspace)])
        manager = ConnectorManager(
            None, secure=False, comm_configurator=CommConfigurator()
        )
        return manager.get_config_info()["internal_resources"]["host"]
    finally:
        ConfigService.reset()
        CommConfigurator.reset()


class ServerHostTests(SimpleTestCase):
    def test_valid_hosts(self):
        for host in ("192.0.2.10", " 10.0.0.1 "):
            with self.subTest(host=host):
                self.assertTrue(is_valid_server_host(host))
        # Docker's --add-host takes only an IP address, so host names are refused.
        for host in (
            "",
            "300.1.1.1",
            "1.2.3",
            "bad host",
            "standby.example.org",
            "site-b",
            # The C library reads a part with a leading zero as octal.
            "010.0.0.1",
            "10.0.0.010",
            # Digits that are not ASCII.
            "\u0661\u0660.\u0660.\u0660.\u0661",
        ):
            with self.subTest(host=host):
                self.assertFalse(is_valid_server_host(host))


class ActiveServerFileTests(SimpleTestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.prod_dir = Path(temp_dir.name) / "workspace" / "demo" / "prod_00"
        _make_kits(self.prod_dir)
        _write_json(self.prod_dir / ACTIVE_SERVER_FILE, {"server_host": "192.0.2.10"})

    def test_found_from_every_kit_layout(self):
        for startup in (
            self.prod_dir / "startup",
            self.prod_dir / "node-A" / "startup",
            self.prod_dir / "server" / "startup",
            self.prod_dir / "admin-node-A@nvidia.com" / "startup",
            # The admin kit of a single site's kit imported on its own.
            self.prod_dir / "admin_startup" / "startup",
            # Where earlier imports left a site's admin kit.
            self.prod_dir / "node-A" / "admin_startup" / "startup",
        ):
            with self.subTest(startup=startup):
                self.assertEqual(
                    active_server_host_for_startup(startup), "192.0.2.10"
                )

    def test_ignored_outside_a_provisioning_folder(self):
        other = self.prod_dir.parent / "elsewhere" / "startup"
        _write_json(
            self.prod_dir.parent / ACTIVE_SERVER_FILE, {"server_host": "1.1.1.1"}
        )
        self.assertEqual(active_server_host_for_startup(other), "")

    def test_switch_wins_over_environment_and_kit_file(self):
        startup = str(self.prod_dir / "node-A" / "startup")
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            self.assertEqual(
                network_tasks._configured_server_host(startup), "192.0.2.10"
            )
        (self.prod_dir / ACTIVE_SERVER_FILE).unlink()
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            self.assertEqual(
                network_tasks._configured_server_host(startup), "100.64.0.7"
            )

    def test_admin_session_targets_the_switched_server(self):
        from training.runtime import resolve_admin_session_target

        network = SimpleNamespace(
            admin_startup_dir=str(
                self.prod_dir / "admin-node-A@nvidia.com" / "startup"
            ),
            project=SimpleNamespace(title="Demo", identifier="p"),
            identifier="n",
        )
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            _name, _session_dir, host = resolve_admin_session_target(network)
        self.assertEqual(host, "192.0.2.10")


# The order in which the admin session tries addresses without a switch: the
# kit's server name, the configured address, the network's server container and
# local addresses.
_UNPINNED_ORDER = [
    "server",
    "192.0.2.10",
    "swarm-0123456789ab-server",
    "172.17.0.1",
    "host.docker.internal",
    "127.0.0.1",
    "localhost",
]

# A switch record as versions 1.0.3 and 1.0.4 write it at a site.
_RECORD_FROM_1_0_4 = {
    "server_host": "192.0.2.10",
    "previous_server_host": "100.64.0.1",
    "provisioned_server_host": "100.64.0.1",
    "server_started_here": False,
    "changed_at": "2026-01-01T00:00:00+00:00",
    "changed_by": "operator",
}


class AdminSessionAfterSwitchTests(SimpleTestCase):
    """The Hub's admin session follows the switch record, not a local server."""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.prod_dir = Path(temp_dir.name) / "workspace" / "demo" / "prod_00"
        _make_kits(self.prod_dir)
        self.admin_dir = self.prod_dir / "admin-node-A@nvidia.com"
        environment = patch.dict(os.environ, {"DOCKER_HOST_IP": "172.17.0.1"})
        environment.start()
        self.addCleanup(environment.stop)

    def _switch(self, **fields):
        _write_json(
            self.prod_dir / ACTIVE_SERVER_FILE, {**_RECORD_FROM_1_0_4, **fields}
        )

    def _connect(self, answering, only_host=""):
        """Open an admin session where an FL server answers at ``answering``.

        Returns:
            tuple: The addresses tried in order, and the one the session is
            connected to (None if it could not connect).
        """
        attempts = []

        class FakeSession:
            def __init__(self, username, startup_path, secure_mode=True, debug=False):
                self.api = SimpleNamespace(
                    host="server",
                    port=8003,
                    cell=None,
                    closed=False,
                    authenticate_msg_timeout=5.0,
                    check_command=lambda _name: SimpleNamespace(name="submit_job"),
                )

            def try_connect(self, _timeout):
                attempts.append(self.api.host)
                if self.api.host not in answering:
                    raise ConnectionError(f"no FL server at {self.api.host}")
                self.api.cell = object()

            def close(self):
                self.api.closed = True

        def dial(address, timeout=None):
            if address[0] not in answering:
                raise OSError("connection refused")
            return MagicMock()

        with (
            patch("nvflare.fuel.flare_api.flare_api.Session", FakeSession),
            patch.object(
                training_runtime.socket, "create_connection", side_effect=dial
            ),
            patch.object(training_runtime.time, "sleep"),
            patch.object(training_runtime, "_ensure_grpc_ssl_patched"),
        ):
            try:
                session = training_runtime.new_secure_session_with_host(
                    username="admin-node-A@nvidia.com",
                    startup_kit_location=str(self.admin_dir),
                    host="192.0.2.10",
                    timeout=1.0,
                    network_id="0123456789abcdef",
                    only_host=only_host,
                )
            except RuntimeError:
                return attempts, None
        return attempts, session.api.host

    def test_without_a_switch_the_order_is_unchanged(self):
        self.assertEqual(
            training_runtime.admin_host_candidates(
                str(self.admin_dir), "192.0.2.10", network_id="0123456789abcdef"
            ),
            _UNPINNED_ORDER,
        )
        # The kit's server name still comes first, so a local server answers.
        self.assertEqual(
            self._connect({"server", "192.0.2.10"}), (["server"], "server")
        )

    def test_after_a_switch_a_local_server_gets_no_admin_session(self):
        self._switch()
        # A stale server of the network at this Hub answers to 'server' and on
        # the Docker gateway; only the recorded server may get the session.
        attempts, connected = self._connect({"server", "172.17.0.1", "192.0.2.10"})

        self.assertEqual((attempts, connected), (["192.0.2.10"], "192.0.2.10"))

    def test_after_a_switch_no_local_address_is_tried_when_the_server_is_down(self):
        self._switch()
        attempts, connected = self._connect({"server", "172.17.0.1", "127.0.0.1"})

        self.assertEqual((attempts, connected), (["192.0.2.10"], None))

    def test_records_from_earlier_versions_pin_the_session(self):
        for record in (
            _RECORD_FROM_1_0_4,
            # A record that only names the server.
            {"server_host": "192.0.2.10"},
        ):
            with self.subTest(record=record):
                _write_json(self.prod_dir / ACTIVE_SERVER_FILE, record)
                self.assertEqual(admin_session_pin(record), "192.0.2.10")
                self.assertEqual(
                    training_runtime.admin_host_candidates(
                        str(self.admin_dir), "100.64.0.1", network_id="0123456789abcdef"
                    ),
                    ["192.0.2.10"],
                )

    def test_the_standby_that_started_the_server_keeps_its_local_addresses(self):
        self._switch(server_started_here=True)

        self.assertEqual(
            training_runtime.admin_host_candidates(
                str(self.admin_dir), "192.0.2.10", network_id="0123456789abcdef"
            ),
            _UNPINNED_ORDER,
        )
        self.assertEqual(self._connect({"server"}), (["server"], "server"))

    def test_a_given_address_is_the_only_one_tried(self):
        self._switch()

        self.assertEqual(
            self._connect({"192.0.2.10", "100.64.0.1"}, only_host="100.64.0.1"),
            (["100.64.0.1"], "100.64.0.1"),
        )

    def test_pre_submit_probes_reach_only_the_recorded_server(self):
        self._switch()
        session = MagicMock()
        session.api.host = "server"
        session.api.port = 8003
        session.api.cell = None
        log = MagicMock()
        with (
            patch.dict(os.environ, {"SWARMMEDHUB_FLARE_ADMIN_PORT": ""}),
            patch("nvflare.fuel.flare_api.flare_api.Session", return_value=session),
            patch.object(
                training_runtime.socket,
                "create_connection",
                side_effect=OSError("refused"),
            ) as dial,
        ):
            training_runtime.log_flare_pre_submit_diagnostics(
                log, "admin-node-A@nvidia.com", str(self.admin_dir), "192.0.2.10"
            )

        self.assertEqual({c.args[0][0] for c in dial.call_args_list}, {"192.0.2.10"})


class ServerKitTests(SimpleTestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.prod_dir = Path(temp_dir.name) / "prod_00"

    def test_a_bundle_without_server_kit_cannot_host_the_server(self):
        self.prod_dir.mkdir()
        with self.assertRaisesRegex(FileNotFoundError, "no FL server kit"):
            ensure_server_kit_complete(self.prod_dir)

    def test_missing_local_settings_are_written(self):
        _write_json(self.prod_dir / "server" / "startup" / "fed_server.json", {})

        written = ensure_server_kit_complete(self.prod_dir)

        local = self.prod_dir / "server" / "local"
        resources = json.loads((local / "resources.json.default").read_text())
        self.assertEqual(
            [c["id"] for c in resources["components"]],
            [
                "job_scheduler",
                "job_manager",
                "job_store",
                "process_launcher",
                "log_receiver",
            ],
        )
        self.assertTrue((local / "authorization.json.default").read_text())
        self.assertIn(str(local / "comm_config.json"), written)
        # FLARE's server does not start without a logging configuration.
        from nvflare.apis.workspace import Workspace

        log_config = Workspace(str(self.prod_dir / "server")).get_log_config_file_path()
        self.assertEqual(log_config, str(local / "log_config.json.default"))
        self.assertIn("handlers", json.loads(Path(log_config).read_text()))

    def test_only_missing_files_are_written(self):
        _make_kits(self.prod_dir)

        written = ensure_server_kit_complete(self.prod_dir)

        local = self.prod_dir / "server" / "local"
        self.assertNotIn(str(local / "resources.json.default"), written)
        self.assertIn(str(local / "log_config.json.default"), written)

    def test_existing_local_settings_are_kept(self):
        _make_kits(self.prod_dir)
        ensure_server_kit_complete(self.prod_dir)
        self.assertEqual(ensure_server_kit_complete(self.prod_dir), [])
        self.assertEqual(
            json.loads(
                (self.prod_dir / "server/local/resources.json.default").read_text()
            ),
            {"format_version": 2},
        )


# The server's local resources as provisioning writes them, shortened.
_PROVISIONED_RESOURCES = {
    "format_version": 2,
    "servers": [
        {
            "admin_storage": "transfer",
            "max_num_clients": 100,
            "heart_beat_timeout": 600,
            "admin_timeout": 10.0,
        }
    ],
    "components": [{"id": "job_scheduler", "args": {"max_jobs": 4}}],
}


class AdminTimeoutTests(SimpleTestCase):
    """SWARMMEDHUB_FLARE_ADMIN_TIMEOUT in the FL server's local/resources.json."""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.server = Path(temp_dir.name) / "prod_00" / "server"
        _write_json(self.server / "startup" / "fed_server.json", {"servers": [{}]})
        self.local = self.server / "local"
        self.resources = self.local / "resources.json"
        self.log = MagicMock()

    def _apply(self, value="300", workspaces=None):
        environment = {FLARE_ADMIN_TIMEOUT_ENV: value} if value is not None else {}
        with patch.dict(os.environ, environment, clear=True):
            return apply_flare_admin_timeout(
                workspaces or [self.server], logger=self.log
            )

    def _resources(self):
        return json.loads(self.resources.read_text())

    def test_made_from_the_provisioned_defaults(self):
        _write_json(self.local / "resources.json.default", _PROVISIONED_RESOURCES)

        self.assertEqual(self._apply(), [str(self.resources)])

        expected = json.loads(json.dumps(_PROVISIONED_RESOURCES))
        expected["servers"][0]["admin_timeout"] = 300.0
        self.assertEqual(self._resources(), expected)
        self.assertEqual(
            json.loads((self.local / "resources.json.default").read_text()),
            _PROVISIONED_RESOURCES,
        )
        # FLARE reads this file, not the .default one.
        from nvflare.apis.workspace import Workspace

        self.assertEqual(
            Workspace(str(self.server)).get_resources_file_path(), str(self.resources)
        )

    def test_merged_into_an_existing_file(self):
        _write_json(self.local / "resources.json.default", _PROVISIONED_RESOURCES)
        existing = {
            "format_version": 2,
            "servers": [{"max_num_clients": 200, "admin_timeout": 60.0}],
            "snapshot_persistor": {"path": "custom.Persistor"},
        }
        _write_json(self.resources, existing)

        self.assertEqual(self._apply("900.5"), [str(self.resources)])

        existing["servers"][0]["admin_timeout"] = 900.5
        self.assertEqual(self._resources(), existing)

    def test_made_from_the_template_when_there_is_no_resources_file(self):
        self.assertEqual(self._apply(), [str(self.resources)])

        resources = self._resources()
        self.assertEqual(resources["servers"][0]["admin_timeout"], 300.0)
        self.assertEqual(resources["servers"][0]["admin_storage"], "transfer")
        self.assertIn("job_manager", [c["id"] for c in resources["components"]])

    def test_a_file_without_servers_gets_one_entry(self):
        _write_json(self.local / "resources.json.default", {"format_version": 2})

        self._apply()

        self.assertEqual(
            self._resources(),
            {"format_version": 2, "servers": [{"admin_timeout": 300.0}]},
        )

    def test_running_it_again_changes_nothing(self):
        _write_json(self.local / "resources.json.default", _PROVISIONED_RESOURCES)
        self._apply()
        written = self.resources.read_text()

        self.assertEqual(self._apply(), [])
        self.assertEqual(self._apply("300.0"), [])
        self.assertEqual(self.resources.read_text(), written)
        self.assertFalse(set_server_admin_timeout(self.server, 300.0))

    def test_the_provisioned_value_needs_no_file(self):
        _write_json(self.local / "resources.json.default", _PROVISIONED_RESOURCES)

        self.assertEqual(self._apply("10"), [])
        self.assertFalse(self.resources.exists())

    def test_untouched_while_the_variable_is_unset(self):
        _write_json(self.local / "resources.json.default", _PROVISIONED_RESOURCES)
        for value in (None, "", "  "):
            with self.subTest(value=value):
                self.assertEqual(self._apply(value), [])
                self.assertFalse(self.resources.exists())
        self.log.network.warning.assert_not_called()

    def test_invalid_values_are_ignored_with_a_warning(self):
        _write_json(self.resources, _PROVISIONED_RESOURCES)
        for value in ("five minutes", "0", "-30", "inf", "nan"):
            with self.subTest(value=value):
                self.log.reset_mock()
                self.assertEqual(self._apply(value), [])
                self.log.network.warning.assert_called_once()
                self.assertIn(
                    FLARE_ADMIN_TIMEOUT_ENV, self.log.network.warning.call_args.args[0]
                )
        self.assertEqual(self._resources(), _PROVISIONED_RESOURCES)

    def test_a_broken_file_is_left_alone_with_a_warning(self):
        self.resources.parent.mkdir(parents=True)
        self.resources.write_text("{not json")

        self.assertEqual(self._apply(), [])

        self.assertEqual(self.resources.read_text(), "{not json")
        self.log.network.warning.assert_called_once()

    def test_only_server_workspaces_are_written(self):
        client = self.server.parent / "node-A"
        _write_json(client / "startup" / "fed_client.json", {"servers": []})
        _write_json(client / "local" / "resources.json.default", {"site": "node-A"})
        missing_host_path = self.server.parent / "not-on-this-host" / "server"

        written = self._apply(workspaces=[self.server, client, missing_host_path])

        self.assertEqual(written, [str(self.resources)])
        self.assertFalse((client / "local" / "resources.json").exists())
        self.assertFalse(missing_host_path.exists())


class NetworkFixture:
    def setUp(self):
        super().setUp()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        settings_override = override_settings(BASE_DIR=Path(temp_dir.name))
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.user = User.objects.create_user(
            username="operator", password="test-password"
        )  # nosec B106
        self.project = Project.objects.create(title="Demo Study", author=self.user)
        self.network = SwarmNetwork.objects.create(
            name="Demo", project=self.project, author=self.user, status="RUNNING"
        )
        for participant_id, role in (
            ("server", "SERVER"),
            ("node-A", "CLIENT"),
            ("node-B", "CLIENT"),
        ):
            SwarmParticipant.objects.create(
                network=self.network,
                user=self.user,
                role=role,
                participant_id=participant_id,
            )
        self.prod_dir = network_prod_dir(self.network)
        _make_kits(self.prod_dir)


class WriteActiveServerTests(NetworkFixture, TestCase):
    def test_record_names_the_previous_server(self):
        record = write_active_server(
            self.network, "192.0.2.10", started_server=True, actor=self.user
        )

        self.assertEqual(record["previous_server_host"], "100.64.0.1")
        self.assertTrue(record["server_started_here"])
        stored = json.loads((self.prod_dir / ACTIVE_SERVER_FILE).read_text())
        self.assertEqual(stored["server_host"], "192.0.2.10")

        second = write_active_server(self.network, "100.64.0.1", started_server=False)
        self.assertEqual(second["previous_server_host"], "192.0.2.10")

    def test_rejects_a_bad_address(self):
        with self.assertRaises(ValueError):
            write_active_server(self.network, "not a host", started_server=False)

    def test_switching_again_to_the_same_server_keeps_the_one_before(self):
        write_active_server(self.network, "192.0.2.10", started_server=False)

        again = write_active_server(self.network, "192.0.2.10", started_server=False)

        self.assertEqual(again["previous_server_host"], "100.64.0.1")

    def test_the_previous_server_can_come_from_the_environment(self):
        # Without a switch, the Hub used SWARMMEDHUB_SERVER_HOST, not the kits'
        # address.
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            record = write_active_server(
                self.network, "192.0.2.10", started_server=False
            )

        self.assertEqual(record["previous_server_host"], "100.64.0.7")
        self.assertEqual(record["provisioned_server_host"], "100.64.0.1")


class PreviousServerTests(NetworkFixture, TestCase):
    """The server a Hub used before its switch, which a resume also asks."""

    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("SWARMMEDHUB_SERVER_HOST", None)

    def _record(self, **fields):
        _write_json(
            self.prod_dir / ACTIVE_SERVER_FILE, {"server_host": "192.0.2.10", **fields}
        )

    def test_none_without_a_switch(self):
        self.assertEqual(previous_server_host(self.network), "")

    def test_named_in_the_record(self):
        self._record(previous_server_host="100.64.0.9")

        self.assertEqual(previous_server_host(self.network), "100.64.0.9")

    def test_a_record_without_it_falls_back_to_the_address_used_before(self):
        self._record()

        self.assertEqual(previous_server_host(self.network), "100.64.0.1")
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            self.assertEqual(previous_server_host(self.network), "100.64.0.7")

    def test_a_record_naming_the_current_server_falls_back(self):
        # Versions 1.0.3 and 1.0.4 wrote this after a second switch to the same
        # server.
        self._record(previous_server_host="192.0.2.10")

        self.assertEqual(previous_server_host(self.network), "100.64.0.1")

    def test_none_when_only_the_current_server_is_known(self):
        _write_json(
            self.prod_dir / ACTIVE_SERVER_FILE,
            {"server_host": "100.64.0.1", "previous_server_host": "100.64.0.1"},
        )

        self.assertEqual(previous_server_host(self.network), "")


class ServerSwitchStatusTests(NetworkFixture, TestCase):
    """'swarmed network status' names the addresses of the Hub's admin session."""

    def setUp(self):
        super().setUp()
        self.network.admin_startup_dir = str(
            self.prod_dir / "admin-node-A@nvidia.com" / "startup"
        )
        self.network.save(update_fields=["admin_startup_dir"])
        environment = patch.dict(os.environ, {"DOCKER_HOST_IP": "172.17.0.1"})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("SWARMMEDHUB_SERVER_HOST", None)

    def test_after_a_switch_only_the_recorded_server(self):
        write_active_server(self.network, "192.0.2.10", started_server=False)

        status = describe_server_switch(self.network)

        self.assertEqual(status["server_host"], "192.0.2.10")
        self.assertEqual(status["admin_session_hosts"], ["192.0.2.10"])

    def test_at_the_standby_its_own_server_first(self):
        write_active_server(self.network, "192.0.2.10", started_server=True)

        hosts = describe_server_switch(self.network)["admin_session_hosts"]

        self.assertEqual(hosts[:2], ["server", "192.0.2.10"])
        self.assertIn("127.0.0.1", hosts)

    def test_without_a_switch_the_order_is_unchanged(self):
        status = describe_server_switch(self.network)

        self.assertFalse(status["switched"])
        self.assertEqual(
            status["admin_session_hosts"],
            [
                "server",
                "100.64.0.1",
                f"swarm-{str(self.network.identifier)[:12]}-server",
                "172.17.0.1",
                "host.docker.internal",
                "127.0.0.1",
                "localhost",
            ],
        )

    def test_without_a_switch_the_address_set_in_the_environment(self):
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            status = describe_server_switch(self.network)

        self.assertEqual(status["server_host"], "100.64.0.7")
        self.assertEqual(status["provisioned_server_host"], "100.64.0.1")
        self.assertEqual(status["admin_session_hosts"][1], "100.64.0.7")

    def test_after_a_return_not_switched_but_record_kept(self):
        write_active_server(self.network, "192.0.2.10", started_server=False)
        self.assertTrue(describe_server_switch(self.network)["switched"])

        write_active_server(self.network, "100.64.0.1", started_server=False)
        status = describe_server_switch(self.network)

        self.assertFalse(status["switched"])
        self.assertEqual(status["server_host"], "100.64.0.1")
        # The record still names the server used before, which a resume asks too.
        self.assertEqual(status["switch"]["previous_server_host"], "192.0.2.10")
        self.assertEqual(previous_server_host(self.network), "192.0.2.10")
        self.assertEqual(status["admin_session_hosts"], ["100.64.0.1"])

    def test_a_switch_to_the_environments_address_is_not_a_switch(self):
        with patch.dict(os.environ, {"SWARMMEDHUB_SERVER_HOST": "100.64.0.7"}):
            write_active_server(self.network, "100.64.0.7", started_server=False)
            status = describe_server_switch(self.network)

        self.assertFalse(status["switched"])
        self.assertEqual(status["server_host"], "100.64.0.7")

    def test_empty_without_an_admin_kit(self):
        shutil.rmtree(self.prod_dir / "admin-node-A@nvidia.com")
        self.network.admin_startup_dir = ""
        self.network.save(update_fields=["admin_startup_dir"])

        status = describe_server_switch(self.network)

        self.assertEqual(status["admin_session_hosts"], [])


class FailoverTaskTests(NetworkFixture, TestCase):
    def _run(
        self,
        *,
        start_server,
        clients=("node-A",),
        servers=(),
        start_status="RUNNING",
        previous_status="RUNNING",
        server_host="192.0.2.10",
    ):
        calls = []
        self.docker_commands = []
        self.status_at_start = []

        def fake_start(network_id, user_id, role=None, participants=None):
            calls.append((role, participants))
            self.status_at_start.append(
                SwarmNetwork.objects.get(identifier=network_id).status
            )
            SwarmNetwork.objects.filter(identifier=network_id).update(
                status=start_status
            )

        def fake_participants(_network_id, role, *_args):
            return list(clients if role == "client" else servers)

        def fake_docker(command, *_args, **_kwargs):
            self.docker_commands.append(command)
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        with (
            patch.object(
                network_tasks, "start_swarm_network_task", side_effect=fake_start
            ),
            patch.object(
                network_tasks,
                "_local_runtime_participants",
                side_effect=fake_participants,
            ),
            patch.object(network_tasks.subprocess, "run", side_effect=fake_docker),
        ):
            network_tasks.failover_network_task(
                str(self.network.identifier),
                self.user.id,
                server_host,
                start_server,
                previous_status,
            )
        self.network.refresh_from_db()
        return calls

    def test_switching_away_stops_this_hubs_own_server(self):
        self._run(start_server=False, servers=("server",))

        self.assertEqual(len(self.docker_commands), 1)
        self.assertEqual(self.docker_commands[0][1:4], ["stop", "-t", "15"])
        self.assertTrue(self.docker_commands[0][-1].endswith("-server"))

    def test_running_jobs_are_marked_failed(self):
        from training.models import TrainingJob

        running = TrainingJob.objects.create(
            project=self.project, network=self.network, status="RUNNING"
        )
        finished = TrainingJob.objects.create(
            project=self.project, network=self.network, status="COMPLETED"
        )

        self._run(start_server=False)

        running.refresh_from_db()
        finished.refresh_from_db()
        self.assertEqual((running.status, finished.status), ("FAILED", "COMPLETED"))
        self.assertIsNotNone(running.completed_at)

    def test_standby_starts_the_server_then_restarts_its_clients(self):
        calls = self._run(start_server=True)

        self.assertEqual(calls, [("server", None), ("client", ["node-A"])])
        # Not RUNNING between the server start and the client restart, so that
        # 'network failover --wait' waits for the clients.
        self.assertEqual(self.status_at_start[1], "STARTING")
        self.assertEqual(self.network.status, "RUNNING")
        record = json.loads((self.prod_dir / ACTIVE_SERVER_FILE).read_text())
        self.assertEqual(record["server_host"], "192.0.2.10")

    def test_running_it_again_at_the_standby_restarts_the_server(self):
        # How the guide restarts a standby's server that has stopped.
        self._run(start_server=True)

        calls = self._run(start_server=True)

        self.assertEqual(calls, [("server", None), ("client", ["node-A"])])
        record = json.loads((self.prod_dir / ACTIVE_SERVER_FILE).read_text())
        self.assertEqual(record["server_host"], "192.0.2.10")
        self.assertEqual(record["previous_server_host"], "100.64.0.1")
        self.assertTrue(record["server_started_here"])

    def test_return_to_the_own_address_is_not_called_a_standby(self):
        # The coordinating Hub hosts the network's server again.
        with patch.object(network_tasks, "get_logger") as get_logger:
            self._run(start_server=True, server_host="100.64.0.1")

        log = get_logger.return_value.network
        messages = [
            call.args[0]
            for call in log.info.call_args_list + log.warning.call_args_list
        ]
        self.assertIn(
            "Started the network's FL server at this site, at 100.64.0.1.", messages
        )
        self.assertEqual(
            [
                message
                for message in messages
                if "standby" in message.lower()
                or "switched from 100.64.0.1 to 100.64.0.1" in message
            ],
            [],
        )

    def test_switch_back_names_both_addresses(self):
        write_active_server(self.network, "192.0.2.10", started_server=False)

        with patch.object(network_tasks, "get_logger") as get_logger:
            self._run(start_server=False, server_host="100.64.0.1")

        self.assertIn(
            "This Hub uses the network's own FL server address 100.64.0.1 again "
            "(it used 192.0.2.10).",
            [
                call.args[0]
                for call in get_logger.return_value.network.warning.call_args_list
            ],
        )

    def test_other_sites_only_restart_their_clients(self):
        self.assertEqual(self._run(start_server=False), [("client", ["node-A"])])

    def test_hub_without_clients_only_switches_the_admin_connection(self):
        self.assertEqual(self._run(start_server=False, clients=()), [])
        self.assertEqual(self.network.status, "RUNNING")

    def test_hub_without_clients_keeps_a_stopped_network_stopped(self):
        self._run(start_server=False, clients=(), previous_status="STOPPED")
        self.assertEqual(self.network.status, "STOPPED")
        self.assertTrue((self.prod_dir / ACTIVE_SERVER_FILE).exists())

    def test_wait_returns_when_a_hub_without_clients_keeps_the_status(self):
        # As at a coordinating Hub that stopped the network to keep its server
        # down and then switches with --wait.
        for status in ("STOPPED", "PROVISIONED"):
            with self.subTest(status=status):
                SwarmNetwork.objects.filter(pk=self.network.pk).update(status=status)
                # Each subtest must write its own switch record.
                (self.prod_dir / ACTIVE_SERVER_FILE).unlink(missing_ok=True)
                stdout = io.StringIO()
                with (
                    patch.dict(os.environ, {"SWARMMEDHUB_RUN_TASKS_INLINE": "1"}),
                    # Keep the checkout's .env, which the CLI loads, out of the test.
                    patch("swarmed_cli.bootstrap.load_dotenv"),
                    patch.object(
                        network_tasks, "_local_runtime_participants", return_value=[]
                    ),
                    patch.object(network_tasks, "start_swarm_network_task") as start,
                    patch.object(
                        network_tasks.subprocess, "run", side_effect=AssertionError
                    ),
                    # A wait that does not return polls again.
                    patch("swarmed_cli.support.time.sleep", side_effect=AssertionError),
                    redirect_stdout(stdout),
                ):
                    code = main(
                        [
                            "network",
                            "failover",
                            str(self.network.identifier),
                            "--server-host",
                            "192.0.2.10",
                            "--wait",
                            "--user",
                            "operator",
                            "--json",
                        ]
                    )

                self.assertEqual(code, 0, stdout.getvalue())
                start.assert_not_called()
                self.network.refresh_from_db()
                self.assertEqual(self.network.status, status)
                self.assertTrue((self.prod_dir / ACTIVE_SERVER_FILE).exists())

    def test_failed_server_start_stops_the_switch(self):
        calls = self._run(start_server=True, start_status="ERROR")

        self.assertEqual(calls, [("server", None)])
        self.assertEqual(self.network.status, "ERROR")
        # The Hub keeps using the server it used before.
        self.assertFalse((self.prod_dir / ACTIVE_SERVER_FILE).exists())

    def test_failed_server_start_restores_an_earlier_switch(self):
        earlier = {"server_host": "100.64.0.9", "server_started_here": False}
        _write_json(self.prod_dir / ACTIVE_SERVER_FILE, earlier)

        self._run(start_server=True, start_status="ERROR")

        self.assertEqual(
            json.loads((self.prod_dir / ACTIVE_SERVER_FILE).read_text()), earlier
        )

    def test_docker_failure_is_not_taken_for_no_containers(self):
        failed = subprocess.CompletedProcess(
            [], 1, stdout="", stderr="permission denied"
        )
        with (
            patch.object(network_tasks.subprocess, "run", return_value=failed),
            self.assertRaisesRegex(RuntimeError, "permission denied"),
        ):
            network_tasks._local_runtime_participants(
                str(self.network.identifier), "server", "docker", {}, str(self.prod_dir)
            )

    def test_service_rejects_a_bad_address_before_queueing(self):
        from .services import failover_network

        for host in ("no such host!", "010.0.0.1"):
            with (
                self.subTest(host=host),
                patch.object(network_tasks.failover_network_task, "delay") as delay,
            ):
                with self.assertRaisesRegex(ValueError, "IPv4 address"):
                    failover_network(self.network, self.user, server_host=host)
                delay.assert_not_called()


class StartRoleTests(NetworkFixture, TestCase):
    """start_swarm_network_task starts only what the call asks for."""

    def _start(self, on_docker_run=None, bind_source=None, **kwargs):
        commands = []

        def fake_run(command, *args, **run_kwargs):
            commands.append(command)
            if on_docker_run and command[1:2] == ["run"]:
                on_docker_run(command)
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

        environment = {
            "SWARMMEDHUB_FLARE_IMAGE": "runtime:test",
            "SWARMMEDHUB_ENABLE_GPU": "false",
            "SWARMMEDHUB_CLIENT_HOST_NETWORK": "true",
        }
        with (
            patch.dict(os.environ, environment),
            patch.multiple(
                network_tasks,
                _ensure_runtime_requirements_file=MagicMock(),
                _has_custom_runtime_requirements=MagicMock(return_value=False),
                _ensure_docker_network=MagicMock(),
                _resolve_bind_source_path=MagicMock(
                    side_effect=bind_source or (lambda path: path)
                ),
                _add_required_port_mapping=MagicMock(),
                _is_container_running=MagicMock(return_value=True),
                _connect_control_containers_to_network=MagicMock(),
                _count_running_labeled_containers=MagicMock(return_value=1),
                run_nvflare_preflight_check=MagicMock(),
            ),
            patch.object(network_tasks.docker, "from_env", side_effect=RuntimeError),
            patch.object(network_tasks.subprocess, "run", side_effect=fake_run),
            patch.object(network_tasks.time, "sleep"),
        ):
            network_tasks.start_swarm_network_task(
                str(self.network.identifier), self.user.id, **kwargs
            )
        self.network.refresh_from_db()
        self.docker_commands = commands
        return [c for c in commands if c[1:2] == ["run"]]

    def test_server_role_starts_only_the_server(self):
        runs = self._start(role="server")

        self.assertEqual(self.network.status, "RUNNING")
        self.assertEqual(len(runs), 1)
        self.assertIn("swarmmedhub.role=server", runs[0])

    def test_client_role_with_participants_uses_the_switched_server(self):
        write_active_server(self.network, "192.0.2.10", started_server=False)

        runs = self._start(role="client", participants=["node-B"])

        self.assertEqual(len(runs), 1)
        run = runs[0]
        self.assertIn("swarmmedhub.role=client", run)
        self.assertTrue(run[run.index("--name") + 1].endswith("node-B"))
        self.assertIn("server:192.0.2.10", run)
        self.assertIn("SWARMMEDHUB_SERVER_HOST=192.0.2.10", run)

    def test_client_after_a_switch_asks_its_own_hub_for_the_manifest(self):
        # The manifest request carries the site's project secret; after a
        # switch the FL server's host is another site's.
        write_active_server(self.network, "192.0.2.10", started_server=False)

        runs = self._start(role="client", participants=["node-B"])

        self.assertEqual(len(runs), 1)
        self.assertIn("SWARMMEDHUB_MANIFEST_URL=https://127.0.0.1:5085", runs[0])
        self.assertEqual([arg for arg in runs[0] if "192.0.2.10:5085" in arg], [])

    def test_client_container_is_told_its_network_mode(self):
        # The data adapter tries plain HTTP only on a Docker network.
        client_runs = self._start(role="client", participants=["node-B"])
        server_runs = self._start(role="server")

        self.assertIn("SWARMMEDHUB_RUNTIME_NETWORK=host", client_runs[0])
        self.assertIn("SWARMMEDHUB_RUNTIME_NETWORK=bridge", server_runs[0])

    def test_unknown_participant_is_an_error(self):
        self._start(role="client", participants=["node-Z"])
        self.assertEqual(self.network.status, "ERROR")

    def test_server_start_first_writes_the_admin_timeout(self):
        resources = self.prod_dir / "server" / "local" / "resources.json"
        at_launch = []

        with patch.dict(os.environ, {FLARE_ADMIN_TIMEOUT_ENV: "300"}):
            runs = self._start(
                on_docker_run=lambda _command: at_launch.append(
                    json.loads(resources.read_text())
                ),
                role="server",
            )

        self.assertEqual(len(runs), 1)
        # The kit's resources.json.default, with the timeout added.
        self.assertEqual(
            at_launch, [{"format_version": 2, "servers": [{"admin_timeout": 300.0}]}]
        )

    def test_server_start_in_a_container_writes_the_hubs_copy(self):
        # In a Hub container the Docker host's path (HOST_PROJECT_PATH) does not
        # exist; the file must be written where the Hub sees the workspace.
        resources = self.prod_dir / "server" / "local" / "resources.json"
        at_launch = []

        with patch.dict(os.environ, {FLARE_ADMIN_TIMEOUT_ENV: "300"}):
            runs = self._start(
                on_docker_run=lambda _command: at_launch.append(
                    json.loads(resources.read_text())["servers"][0]["admin_timeout"]
                ),
                bind_source=lambda path: "/host/project/does-not-exist" + str(path),
                role="server",
            )

        self.assertEqual(len(runs), 1)
        # The fake `docker inspect` succeeds, so the server mounts the Hub's
        # volumes instead of the missing host path.
        self.assertIn("--volumes-from", runs[0])
        self.assertEqual(at_launch, [300.0])
        self.assertEqual(self.network.status, "RUNNING")

    def test_every_server_start_gets_a_new_job_store(self):
        # FLARE keeps its job store in /tmp/nvflare. A store kept across a
        # restart would list the interrupted job and dispatch queued ones.
        for mount_mode, bind_source in (
            ("bind", None),
            ("volumes-from", lambda path: "/host/project/does-not-exist" + str(path)),
        ):
            with self.subTest(mount_mode=mount_mode):
                runs = self._start(bind_source=bind_source, role="server")

                self.assertEqual(len(runs), 1)
                self.assertEqual("--volumes-from" in runs[0], mount_mode != "bind")
                self.assertEqual(
                    [arg for arg in runs[0] if arg.endswith(":/tmp/nvflare")], []
                )
                self.assertFalse(
                    (self.prod_dir / "server" / ".nvflare_persist").exists()
                )

    def _worker_mode(self, mode=None, **variables):
        """The worker's environment: SWARMMEDHUB_<mode>_MODE set, the other unset."""
        environment = patch.dict(os.environ, variables)
        environment.start()
        self.addCleanup(environment.stop)
        for name in ("SWARMMEDHUB_SERVER_ONLY_MODE", "SWARMMEDHUB_CLIENT_ONLY_MODE"):
            os.environ.pop(name, None)
        if mode:
            os.environ[f"SWARMMEDHUB_{mode}_MODE"] = "true"

    def test_plain_start_keeps_the_server_down_when_switched_away(self):
        # As at a coordinating Hub that has switched to the standby: a server of
        # its own would be a second server for the network.
        write_active_server(self.network, "192.0.2.10", started_server=False)

        for mode in ("SERVER_ONLY", None):
            with self.subTest(mode=mode or "full"):
                self._worker_mode(mode)
                with patch.object(network_tasks, "get_logger") as get_logger:
                    runs = self._start()

                self.assertEqual(runs, [])
                # Not even the server's container was removed.
                self.assertEqual(self.docker_commands, [])
                self.assertEqual(self.network.status, "ERROR")
                error = get_logger.return_value.network.error.call_args.args[0]
                self.assertIn("This Hub uses the FL server at 192.0.2.10", error)
                self.assertIn("two FL servers must never run", error)
                # A heading of the guide.
                self.assertIn(
                    "follow 'Returning to the coordinating server' in "
                    "docs/server-failover.md.",
                    error,
                )

    def test_client_only_start_is_not_held_back(self):
        write_active_server(self.network, "192.0.2.10", started_server=False)
        self._worker_mode("CLIENT_ONLY", SWARMMEDHUB_LOCAL_PARTICIPANT="node-B")

        runs = self._start()

        self.assertEqual(self.network.status, "RUNNING")
        self.assertEqual(len(runs), 1)
        self.assertIn("swarmmedhub.role=client", runs[0])
        self.assertIn("server:192.0.2.10", runs[0])

    def test_failover_start_of_the_server_is_not_held_back(self):
        # 'network failover --start-server' starts the server with role="server".
        write_active_server(self.network, "192.0.2.10", started_server=False)
        self._worker_mode()

        runs = self._start(role="server")

        self.assertEqual(self.network.status, "RUNNING")
        self.assertEqual(len(runs), 1)
        self.assertIn("swarmmedhub.role=server", runs[0])

    def test_a_returned_coordinator_starts_normally(self):
        # The coordinator started its own server again after a return.
        write_active_server(self.network, "100.64.0.1", started_server=True)
        self._worker_mode("SERVER_ONLY")

        runs = self._start()

        self.assertEqual(self.network.status, "RUNNING")
        self.assertEqual(len(runs), 1)
        self.assertIn("swarmmedhub.role=server", runs[0])

    def test_client_start_leaves_every_resources_file_alone(self):
        with patch.dict(os.environ, {FLARE_ADMIN_TIMEOUT_ENV: "300"}):
            runs = self._start(role="client", participants=["node-B"])

        self.assertEqual(len(runs), 1)
        self.assertEqual(list(self.prod_dir.glob("*/local/resources.json")), [])

    def test_standby_server_from_an_older_package_gets_the_admin_timeout(self):
        # A package exported without the server's local folder; the failover
        # task writes the missing settings before it starts the server.
        shutil.rmtree(self.prod_dir / "server" / "local")
        ensure_server_kit_complete(self.prod_dir)

        with patch.dict(os.environ, {FLARE_ADMIN_TIMEOUT_ENV: "300"}):
            self._start(role="server")

        resources = json.loads(
            (self.prod_dir / "server" / "local" / "resources.json").read_text()
        )
        self.assertEqual(resources["servers"][0]["admin_timeout"], 300.0)
        self.assertIn("job_manager", [c["id"] for c in resources["components"]])

    def test_client_start_first_moves_other_kits_out_of_the_site_workspace(self):
        _add_flare_files(self.prod_dir)
        _leave_kits_in_site_folder(self.prod_dir, "node-B")
        site = self.prod_dir / "node-B"
        self.assertEqual(_internal_host(site), "server")
        left_at_launch = []

        def at_launch(_command):
            left_at_launch.extend(
                folder
                for folder in ("server_startup", "server_local", "admin_startup")
                if (site / folder).exists()
            )

        runs = self._start(
            on_docker_run=at_launch, role="client", participants=["node-B"]
        )

        self.assertEqual(len(runs), 1)
        self.assertEqual(left_at_launch, [])
        self.assertEqual(_internal_host(site), "localhost")
        # The server's own settings are left as they are.
        self.assertEqual(
            json.loads((self.prod_dir / "server/local/comm_config.json").read_text()),
            _comm_config("server"),
        )

    def test_client_start_moves_other_kits_before_fixing_its_comm_config(self):
        _add_flare_files(self.prod_dir)
        _leave_kits_in_site_folder(self.prod_dir, "node-B")
        # The server's local folder has no copy outside node-B's workspace, so
        # starting the client moves it there; until then FLARE reads it.
        shutil.rmtree(self.prod_dir / "server" / "local")
        site = self.prod_dir / "node-B"
        self.assertEqual(
            _flare_reads(site, "comm_config.json"),
            site / "server_local/comm_config.json",
        )

        runs = self._start(role="client", participants=["node-B"])

        self.assertEqual(len(runs), 1)
        self.assertFalse((site / "server_local").exists())
        self.assertEqual(_internal_host(site), "localhost")
        # Only the client's settings are made portable: the server's are moved
        # as they were.
        self.assertEqual(
            json.loads((self.prod_dir / "server/local/comm_config.json").read_text()),
            _comm_config("server"),
        )


class BundleTests(NetworkFixture, TestCase):
    def setUp(self):
        super().setUp()
        _add_flare_files(self.prod_dir)

    def _import(self, package) -> Path:
        """Import a package into a Hub that has none of the network's files."""
        identifier = self.network.identifier
        SwarmNetwork.objects.filter(pk=self.network.pk).delete()
        # Otherwise the provisioned kits would still be in the network's folder.
        shutil.rmtree(network_prod_dir(self.network).parents[2])
        package.seek(0)
        imported = import_network(
            project=self.project,
            actor=self.user,
            name="Imported",
            package_source=package,
        )
        self.assertEqual(str(imported.identifier), str(identifier))
        return network_prod_dir(imported)

    def test_bundle_carries_the_server_local_folder_and_import_restores_it(self):
        buffer = create_startup_kits_zip(self.network)
        with zipfile.ZipFile(buffer) as bundle:
            kit = zipfile.ZipFile(io.BytesIO(bundle.read("node-A.zip")))
            names = kit.namelist()
        self.assertIn("server_local/resources.json.default", names)
        self.assertIn("server_startup/fed_server.json", names)
        self.assertIn("admin_startup/fed_admin.json", names)

        prod_dir = self._import(buffer)

        restored = prod_dir / "server" / "local" / "resources.json.default"
        self.assertEqual(json.loads(restored.read_text()), {"format_version": 2})
        self.assertTrue((prod_dir / "server/local/comm_config.json").is_file())
        self.assertTrue((prod_dir / "server/startup/fed_server.json").is_file())
        self.assertTrue(
            (prod_dir / "admin-node-A@nvidia.com/startup/fed_admin.json").is_file()
        )
        # A site's folder is its FLARE workspace: no other role's kit stays there.
        for site in ("node-A", "node-B"):
            self.assertTrue((prod_dir / site / "startup/fed_client.json").is_file())
            for folder in ("server_startup", "server_local", "admin_startup"):
                self.assertFalse((prod_dir / site / folder).exists(), folder)

    def test_after_import_each_site_reads_its_own_settings(self):
        prod_dir = self._import(create_startup_kits_zip(self.network))
        node_a = prod_dir / "node-A"
        node_b = prod_dir / "node-B"
        server = prod_dir / "server"
        # A site's workspace also holds the folders of the jobs it has run.
        _write_json(node_a / "job-1/app_node-A/config/config_fed_client.json", {})

        for workspace, own_comm_config in (
            (node_a, node_a / "local/comm_config.json"),
            (node_b, None),
            (server, server / "local/comm_config.json"),
        ):
            with self.subTest(workspace=workspace.name):
                self.assertEqual(
                    _flare_reads(workspace, "comm_config.json"), own_comm_config
                )
                # FLARE asks for the name local/ has, and finds it anywhere.
                self.assertEqual(
                    _flare_reads(workspace, "resources.json.default"),
                    workspace / "local/resources.json.default",
                )
        self.assertEqual(_internal_host(node_a), "localhost")
        self.assertEqual(_internal_host(node_b), "localhost")
        self.assertEqual(_internal_host(server), "server")

    def test_a_hub_that_imported_the_package_exports_the_same_kits(self):
        prod_dir = self._import(create_startup_kits_zip(self.network))
        imported = SwarmNetwork.objects.get(identifier=self.network.identifier)
        # The provisioning Hub's list of admin kits is not in the package.
        self.assertFalse((prod_dir / ".client_admin_map.json").exists())

        with zipfile.ZipFile(create_startup_kits_zip(imported)) as bundle:
            kit = zipfile.ZipFile(io.BytesIO(bundle.read("node-A.zip")))
            names = kit.namelist()

        self.assertEqual(names.count("admin_startup/fed_admin.json"), 1)
        self.assertEqual(names.count("server_startup/fed_server.json"), 1)
        self.assertEqual(names.count("server_local/comm_config.json"), 1)

    def test_a_hub_that_imported_the_package_exports_each_file_once(self):
        self.network.gossip_token = "network-token"
        self.network.save(update_fields=["gossip_token"])
        prod_dir = self._import(create_startup_kits_zip(self.network))
        imported = SwarmNetwork.objects.get(identifier=self.network.identifier)
        expected = _site_kits(imported)
        # As an import before the fix left each site's folder, if no client has
        # started since: the server's and the admin's kits are in it as well.
        for site in ("node-A", "node-B"):
            _leave_kits_in_site_folder(prod_dir, site)
        # The copies can differ: an import writes the server's address it
        # resolved into the kits the Hub uses, not into the copies it left there.
        for host_file in prod_dir.glob("*/startup/server_host.txt"):
            host_file.write_text("192.0.2.10")

        kits = _site_kits(imported)

        self.assertEqual(sorted(kits), ["node-A", "node-B"])
        for site, files in kits.items():
            names = [name for name, _content in files]
            with self.subTest(site=site):
                duplicates = sorted({name for name in names if names.count(name) > 1})
                self.assertEqual(duplicates, [])
                self.assertEqual(
                    sorted(names), sorted(name for name, _content in expected[site])
                )
                self.assertIn((".gossip_token", b"network-token"), files)
                self.assertIn(("server_startup/server_host.txt", b"192.0.2.10"), files)

    def test_a_single_sites_kit_keeps_the_server_kit_outside_its_workspace(self):
        with zipfile.ZipFile(create_startup_kits_zip(self.network)) as bundle:
            site_kit = io.BytesIO(bundle.read("node-A.zip"))

        # prod_00 itself is the site's FLARE workspace here.
        prod_dir = self._import(site_kit)
        network_dir = prod_dir.parents[2]
        self.assertFalse((prod_dir / "server_startup").exists())
        self.assertFalse((prod_dir / "server_local").exists())
        self.assertTrue((network_dir / "server_startup/fed_server.json").is_file())
        self.assertTrue((network_dir / "server_local/comm_config.json").is_file())
        self.assertTrue((prod_dir / "admin_startup/startup/fed_admin.json").is_file())
        self.assertEqual(
            _flare_reads(prod_dir, "comm_config.json"),
            prod_dir / "local/comm_config.json",
        )
        self.assertEqual(
            _flare_reads(prod_dir, "resources.json.default"),
            prod_dir / "local/resources.json.default",
        )


class LegacyImportRepairTests(SimpleTestCase):
    """Starting a client clears what an import before the fix left in its workspace."""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.network_dir = Path(temp_dir.name) / "network"
        self.prod_dir = self.network_dir / "workspace" / "demo" / "prod_00"
        _make_kits(self.prod_dir)
        _add_flare_files(self.prod_dir)
        self.logger = MagicMock()

    def _repair(self, site):
        return network_tasks._move_foreign_kit_folders(
            str(self.prod_dir / site), str(self.prod_dir), site, logger=self.logger
        )

    @staticmethod
    def _files(folder: Path) -> dict:
        return {
            str(path.relative_to(folder)): path.read_bytes()
            for path in sorted(folder.rglob("*"))
            if path.is_file()
        }

    def test_folders_whose_copies_exist_are_removed(self):
        _leave_kits_in_site_folder(self.prod_dir, "node-A")
        _leave_kits_in_site_folder(self.prod_dir, "node-B")
        server_kit = self._files(self.prod_dir / "server")
        node_b = self.prod_dir / "node-B"
        # node-B has no comm_config.json of its own, so FLARE reads the server's.
        self.assertEqual(
            _flare_reads(node_b, "comm_config.json"),
            node_b / "server_local/comm_config.json",
        )
        self.assertEqual(_internal_host(node_b), "server")

        self.assertEqual(len(self._repair("node-A")), 3)
        self.assertEqual(len(self._repair("node-B")), 2)

        for site in ("node-A", "node-B"):
            for folder in ("server_startup", "server_local", "admin_startup"):
                self.assertFalse((self.prod_dir / site / folder).exists())
        self.assertEqual(self._files(self.prod_dir / "server"), server_kit)
        self.assertTrue(
            (self.prod_dir / "admin-node-A@nvidia.com/startup/fed_admin.json").is_file()
        )
        self.assertEqual(_internal_host(node_b), "localhost")
        self.assertEqual(
            _flare_reads(node_b, "resources.json.default"),
            node_b / "local/resources.json.default",
        )
        node_a = self.prod_dir / "node-A"
        self.assertEqual(
            _flare_reads(node_a, "comm_config.json"), node_a / "local/comm_config.json"
        )
        self.assertIn("Removed", self.logger.network.info.call_args_list[0].args[0])
        # Nothing is left to do the next time the client starts.
        self.assertEqual(self._repair("node-A"), [])

    def test_the_copy_in_use_wins_and_gets_the_files_it_lacks(self):
        _leave_kits_in_site_folder(self.prod_dir, "node-A")
        startup = self.prod_dir / "server" / "startup"
        (startup / "server_host.txt").write_text("standby")
        (self.prod_dir / "server/local/privacy.json.sample").unlink()

        self._repair("node-A")

        self.assertEqual((startup / "server_host.txt").read_text(), "standby")
        self.assertEqual(
            json.loads(
                (self.prod_dir / "server/local/privacy.json.sample").read_text()
            ),
            {"role": "server"},
        )
        self.assertFalse((self.prod_dir / "node-A/server_local").exists())

    def test_a_folder_without_copy_is_moved_not_deleted(self):
        _leave_kits_in_site_folder(self.prod_dir, "node-B")
        server_local = self._files(self.prod_dir / "server" / "local")
        # As after an import by a release that did not copy server_local.
        shutil.rmtree(self.prod_dir / "server" / "local")

        done = self._repair("node-B")

        self.assertEqual(self._files(self.prod_dir / "server" / "local"), server_local)
        self.assertFalse((self.prod_dir / "node-B/server_local").exists())
        self.assertTrue(any(line.startswith("Moved") for line in done))

    def test_a_folder_that_cannot_be_moved_stays(self):
        _leave_kits_in_site_folder(self.prod_dir, "node-B")

        with patch("shutil.copytree", side_effect=OSError("No space left on device")):
            done = self._repair("node-B")

        self.assertEqual(done, [])
        left = self.prod_dir / "node-B" / "server_local"
        self.assertTrue((left / "comm_config.json").exists())
        self.assertEqual(self.logger.network.warning.call_count, 2)

    def test_a_single_sites_kit_moves_the_server_kit_to_the_network_folder(self):
        # A single site's kit imported on its own: prod_00 is the site's workspace.
        network_dir = self.network_dir.parent / "single-kit"
        workspace = network_dir / "workspace" / "demo" / "prod_00"
        shutil.copytree(self.prod_dir / "node-B", workspace)
        shutil.copytree(self.prod_dir / "server/startup", workspace / "server_startup")
        shutil.copytree(self.prod_dir / "server/local", workspace / "server_local")
        admin = workspace / "admin_startup" / "startup"
        shutil.copytree(self.prod_dir / "admin-node-A@nvidia.com/startup", admin)
        self.assertEqual(_internal_host(workspace), "server")

        done = network_tasks._move_foreign_kit_folders(
            str(workspace), str(workspace), "node-B", logger=self.logger
        )

        self.assertEqual(len(done), 2)
        self.assertFalse((workspace / "server_local").exists())
        self.assertTrue((network_dir / "server_local/comm_config.json").is_file())
        self.assertTrue((network_dir / "server_startup/fed_server.json").is_file())
        # The Hub's admin kit for the network stays where the Hub uses it.
        self.assertTrue((admin / "fed_admin.json").is_file())
        self.assertEqual(_internal_host(workspace), "localhost")


class StopTaskTests(SimpleTestCase):
    def test_stop_is_a_celery_task_again(self):
        self.assertTrue(hasattr(network_tasks.stop_swarm_network_task, "delay"))
        self.assertFalse(hasattr(network_tasks._stop_unfinished_training_jobs, "delay"))


class CLIParserTests(SimpleTestCase):
    def test_failover_and_resume_commands(self):
        parser = build_parser()
        args = parser.parse_args(
            [
                "network",
                "failover",
                "net-1",
                "--server-host",
                "192.0.2.10",
                "--start-server",
                "--wait",
            ]
        )
        self.assertEqual(
            (args.handler, args.server_host, args.start_server, args.wait),
            ("network_failover", "192.0.2.10", True, True),
        )
        args = parser.parse_args(
            [
                "training",
                "resume",
                "job-1",
                "--start-round",
                "8",
                "--rounds",
                "20",
                "--force",
            ]
        )
        self.assertEqual(
            (
                args.handler,
                args.job_identifier,
                args.start_round,
                args.rounds,
                args.force,
            ),
            ("training_resume", "job-1", 8, 20, True),
        )
        args = parser.parse_args(["training", "checkpoints", "--network", "net-1"])
        self.assertEqual(args.handler, "training_checkpoints")
