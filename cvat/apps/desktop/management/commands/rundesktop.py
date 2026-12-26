# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import asyncio
import ctypes
import fcntl
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from argparse import ArgumentParser
from pathlib import Path

import redis
import uvicorn
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils.module_loading import import_string
from django_rq import get_queue

from cvat.apps.iam.models import User

_CHUNK_QUEUES = (settings.CVAT_QUEUES.CHUNKS.value,)
_REDIS_START_TIMEOUT = 30
_SUPERVISION_INTERVAL = 1
_WORKER_GRACE_PERIOD = 2
_STOP_TIMEOUT = 10
_REQUESTS_GRACE_PERIOD = 5

# https://man7.org/linux/man-pages/man2/PR_SET_PDEATHSIG.2const.html
_PR_SET_PDEATHSIG = 1
_libc = ctypes.CDLL(None)


def _terminate_with_parent() -> None:
    """Make the kernel stop the calling child process, even if the supervisor gets killed"""
    _libc.prctl(_PR_SET_PDEATHSIG, signal.SIGTERM)


def _spawn(args: list[str | Path]) -> subprocess.Popen:
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, preexec_fn=_terminate_with_parent)


def _spawn_worker(queues: tuple[str, ...]) -> subprocess.Popen:
    return _spawn(
        [
            sys.executable,
            "-m",
            "django",
            "rqworker",
            *queues,
            "--worker-class=cvat.rqworker.DefaultWorker",
            "--with-scheduler",
        ]
    )


class Command(BaseCommand):
    help = (
        "Run the complete desktop backend. Prints a JSON message with the URL to open "
        "when the server is ready. Stops when stdin is closed or on SIGINT/SIGTERM."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--port",
            type=int,
            default=42817,
            help="Preferred port. The UI keeps its settings per port, "
            "so another one is only used if this one is occupied (default: %(default)s)",
        )

    def handle(self, *args, **options) -> None:
        # Reserve stdout for the ready message. Migrations and child processes also write there.
        self._ready_stream = os.fdopen(os.dup(sys.stdout.fileno()), "w")
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())

        # Held until the process exits
        lock_file = (settings.RUNTIME_ROOT / "lock").open("w")
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as ex:
            raise CommandError(f"CVAT is already running with {settings.BASE_DIR}") from ex

        # Workers inherit the environment
        os.environ["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).parents[5]), *filter(None, [os.environ.get("PYTHONPATH")])]
        )

        # Run the cleanup if the process is stopped during the initialization
        signal.signal(signal.SIGTERM, signal.default_int_handler)

        redis_process = self._start_redis()
        try:
            self._initialize()
            asyncio.run(self._serve(redis_process, options["port"]))
        finally:
            redis_process.terminate()
            redis_process.wait(_STOP_TIMEOUT)

    def _start_redis(self) -> subprocess.Popen:
        process = _spawn(
            [
                self._find_redis_server(),
                *("--port", "0"),
                *("--unixsocket", settings.REDIS_SOCKET),
                *("--unixsocketperm", "700"),
                *("--dir", settings.REDIS_ROOT),
                *("--appendonly", "yes"),
                *("--save", ""),
            ]
        )

        client = redis.Redis(unix_socket_path=str(settings.REDIS_SOCKET))
        deadline = time.monotonic() + _REDIS_START_TIMEOUT
        while True:
            try:
                client.ping()
                return process
            except redis.ConnectionError as ex:
                if process.poll() is not None:
                    raise CommandError(f"Redis exited with code {process.returncode}") from ex
                if time.monotonic() > deadline:
                    process.kill()
                    raise CommandError("Redis did not start in time") from ex
                time.sleep(0.05)

    @staticmethod
    def _find_redis_server() -> str:
        if path := os.environ.get("CVAT_DESKTOP_REDIS_SERVER"):
            return path

        import redislite  # not needed if another server binary is configured

        return redislite.__redis_executable__

    def _initialize(self) -> None:
        call_command("migrate", interactive=False)
        call_command("migrateredis")

        if not User.objects.filter(username=settings.DESKTOP_USERNAME).exists():
            User.objects.create_superuser(settings.DESKTOP_USERNAME)

        # The application does not run around the clock, so cron schedules could always be missed
        for job in settings.PERIODIC_RQ_JOBS:
            get_queue(job["queue"]).enqueue(
                import_string(job["func"]), *job.get("args", []), **job.get("kwargs", {})
            )

    async def _serve(self, redis_process: subprocess.Popen, preferred_port: int) -> None:
        settings.DESKTOP_LAUNCH_TOKEN = secrets.token_urlsafe()

        server_socket = self._bind(preferred_port)
        port = server_socket.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(
                "cvat.asgi:application",
                log_config=None,
                lifespan="off",
                # a client that does not read its response would block the shutdown forever
                timeout_graceful_shutdown=_REQUESTS_GRACE_PERIOD,
            )
        )

        def request_exit(*_) -> None:
            server.should_exit = True

        # uvicorn handles these signals while it runs. After stopping, it restores the previous
        # handlers and raises the signal again, which must not prevent the workers from being stopped.
        for exit_signal in (signal.SIGINT, signal.SIGTERM):
            signal.signal(exit_signal, request_exit)

        # A separate worker keeps frames loading while a long import or export is running
        worker_queues = (
            _CHUNK_QUEUES,
            tuple(q for q in settings.RQ_QUEUES if q not in _CHUNK_QUEUES),
        )
        workers = {queues: _spawn_worker(queues) for queues in worker_queues}

        stdin_reader = asyncio.StreamReader()
        await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(stdin_reader), sys.stdin
        )

        server_task = asyncio.create_task(server.serve(sockets=[server_socket]))
        stdin_task = asyncio.create_task(stdin_reader.read())
        try:
            # The socket is already listening, so early requests wait for the server
            url = f"http://127.0.0.1:{port}/desktop/session?token={settings.DESKTOP_LAUNCH_TOKEN}"
            print(json.dumps({"url": url}), file=self._ready_stream, flush=True)

            while not server_task.done() and not stdin_task.done():
                await asyncio.wait(
                    [server_task, stdin_task],
                    timeout=_SUPERVISION_INTERVAL,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if redis_process.poll() is not None:
                    raise CommandError(f"Redis exited with code {redis_process.returncode}")

                for queues, worker in workers.items():
                    if worker.poll() is not None:
                        self.stderr.write(f"Worker exited with {worker.returncode}, restarting")
                        workers[queues] = _spawn_worker(queues)
        finally:
            stdin_task.cancel()
            server.should_exit = True
            await server_task
            self._stop_workers(list(workers.values()))

    @staticmethod
    def _bind(preferred_port: int) -> socket.socket:
        try:
            return socket.create_server(("127.0.0.1", preferred_port))
        except OSError:
            return socket.create_server(("127.0.0.1", 0))

    @staticmethod
    def _stop_workers(workers: list[subprocess.Popen]) -> None:
        # The first signal lets the current job finish, the second one aborts it.
        # RQ ignores the second signal if it comes within a second.
        for timeout in (_WORKER_GRACE_PERIOD, _STOP_TIMEOUT):
            for worker in workers:
                worker.terminate()

            deadline = time.monotonic() + timeout
            for worker in workers:
                try:
                    worker.wait(max(deadline - time.monotonic(), 0))
                except subprocess.TimeoutExpired:
                    pass

        for worker in workers:
            worker.kill()
            worker.wait()
