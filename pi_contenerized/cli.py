"""pi-contenerized CLI entrypoint

Provides two subcommands:
- build: builds a container image using podman with a bundled Dockerfile
- run: runs the built image, mounting a host workdir and forwarding args

This is intentionally simple and does basic sanity checks before invoking
system commands. It prints helpful guidance about required APT packages when
system tools are missing.
"""
from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import sys
import threading
import tempfile
from datetime import datetime
from pathlib import Path
from typing import List
from importlib.resources import files, as_file


# Hardcoded constants
IMAGE_TAG = "pi-coding-agent:latest"
PI_BIN = "pi"
PI_QUEUE = "/tmp/pi_queue"
WORKDIR_GUEST = "/work"
REQUIRED_APT_PACKAGES = ["podman", "uidmap", "slirp4netns", "fuse-overlayfs"]


def _which(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def _run(cmd: List[str], check: bool = True, env=None) -> subprocess.CompletedProcess:
    print("Running:", " ".join(cmd))
    return subprocess.run(cmd, check=check, env=env)


def _print_required_apt():
    print("Required APT packages:", " ".join(REQUIRED_APT_PACKAGES), file=sys.stderr)


def _monitor_pipe_to_files(pipe_path: str, pi_home: str, workdir: str) -> None:
    """Open the FIFO for reading and append received lines to log files.

    The monitor writes all received lines to <pi_home>/logs/pi-queue.log with
    timestamps. If a line equals exactly "Push" (the TypeScript extension
    writes "Push\n"), the monitor will attempt to perform a `git push` from
    the provided workdir using GitPython. Results are recorded in push.log.

    This function runs in a daemon thread so it won't prevent the process
    from exiting.
    """
    logs_dir = Path(pi_home) / "logs"
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"Failed to create logs dir {logs_dir}: {e}", file=sys.stderr)
        return

    main_log = logs_dir / "pi-queue.log"
    push_log = logs_dir / "push.log"

    try:
        # Opening the fifo for reading will block until a writer opens it for writing
        with open(pipe_path, "r") as fifo, open(main_log, "a") as ml:
            while True:
                data = fifo.readline()
                if not data:
                    # Writer closed the pipe; stop monitoring
                    break

                ts = datetime.utcnow().isoformat() + "Z"
                # Ensure trailing newline
                if not data.endswith("\n"):
                    entry = f"{ts} {data}\n"
                else:
                    entry = f"{ts} {data}"

                ml.write(entry)
                ml.flush()

                s = data.strip()
                # Heuristic for Push messages from the TS extension: exact string "Push"
                if s == "Push":
                    try:
                        # Try to perform a git push from the workdir using GitPython
                        try:
                            import git
                        except Exception as ie:
                            ml.write(f"{ts} [Monitor] GitPython not available: {ie}\n")
                            ml.flush()
                            with open(push_log, "a") as pl:
                                bundled_push = Path(__file__).resolve().parent / "push.ts"
                                pl.write(f"{ts} PUSH received but GitPython not installed. See {bundled_push}\n")
                            continue

                        try:
                            repo = git.Repo(workdir)
                        except Exception as rexc:
                            ml.write(f"{ts} [Monitor] Failed to open git repo at {workdir}: {rexc}\n")
                            ml.flush()
                            with open(push_log, "a") as pl:
                                pl.write(f"{ts} Failed to open git repo at {workdir}: {rexc}\n")
                            continue

                        origin = None
                        try:
                            origin = repo.remotes.origin
                        except Exception:
                            if repo.remotes:
                                origin = repo.remotes[0]

                        if not origin:
                            ml.write(f"{ts} [Monitor] No git remote found in repo at {workdir}\n")
                            ml.flush()
                            with open(push_log, "a") as pl:
                                pl.write(f"{ts} No git remote found in repo at {workdir}\n")
                            continue

                        push_results = origin.push()
                        with open(push_log, "a") as pl:
                            for info in push_results:
                                try:
                                    pl.write(f"{ts} Pushed: {str(info)}\n")
                                except Exception:
                                    pl.write(f"{ts} Pushed (unknown result)\n")

                    except Exception as e:
                        ml.write(f"{ts} [Monitor] push handling error: {e}\n")
                        ml.flush()
    except Exception as e:
        print(f"Pipe monitor error for {pipe_path}: {e}", file=sys.stderr)


def build(args: argparse.Namespace) -> int:
    """Build the container image using podman and the bundled Dockerfile.

    Uses the hardcoded IMAGE_TAG constant and respects --no-cache.
    """
    if not _which("podman"):
        print("podman not found on PATH. Please install podman before running build.", file=sys.stderr)
        _print_required_apt()
        return 3

    # Use importlib.resources to access the bundled Dockerfile. Use as_file to
    # obtain a real filesystem path; write it into a temporary build context
    # directory so podman has a standard context to work with.
    pkg = files("pi_contenerized")
    docker_res = pkg.joinpath("Dockerfile")
    if not docker_res:
        print("Dockerfile resource not found in package", file=sys.stderr)
        return 4

    image_tag = IMAGE_TAG

    try:
        with tempfile.TemporaryDirectory(prefix="pi-contenerized-build-") as tmpd:
            tmpdir = Path(tmpd)
            docker_path = tmpdir / "Dockerfile"
            with as_file(docker_res) as df:
                shutil.copyfile(str(df), str(docker_path))

            cmd = ["podman", "build", "--pull", "-t", image_tag, "-f", str(docker_path), str(tmpdir)]
            if getattr(args, "no_cache", False):
                cmd.insert(2, "--no-cache")

            _run(cmd)

        print(f"Built: {image_tag}")
        return 0
    except subprocess.CalledProcessError as e:
        print(f"build failed: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"build: unexpected error: {e}", file=sys.stderr)
        return 2


def run(args: argparse.Namespace) -> int:
    """Run the previously-built image with sensible defaults.

    Usage: run [--pi-home PI_HOME] <host-workdir> [pi-args...]
    The guest workdir is hardcoded to /work.
    """
    if not _which("podman"):
        print("podman not found on PATH. Please install podman before running.", file=sys.stderr)
        _print_required_apt()
        return 3

    if not args.workdir:
        print("Usage: pi-contenerized run <host-workdir> [pi-args...]", file=sys.stderr)
        return 1

    workdir_host = args.workdir
    # Best-effort absolute resolution
    workdir_host = os.path.realpath(os.path.expanduser(workdir_host))

    if not os.path.isdir(workdir_host):
        print(f"ERROR: host-workdir does not exist or is not a directory: {workdir_host}", file=sys.stderr)
        return 1

    image_tag = IMAGE_TAG
    pi_home_host = args.pi_home or os.path.expanduser("~/pi-home")
    pi_bin = PI_BIN
    pi_queue = PI_QUEUE
    workdir_guest = WORKDIR_GUEST

    # Ensure persistent pi state dir
    try:
        os.makedirs(pi_home_host, exist_ok=True)
        try:
            os.chmod(pi_home_host, 0o700)
        except Exception:
            # best-effort
            pass
    except Exception as e:
        print(f"Failed to create PI_HOME_HOST directory {pi_home_host}: {e}", file=sys.stderr)
        _print_required_apt()
        return 2

    # Ensure push.ts extension exists in PI_HOME_HOST/extensions; copy from bundled resource if missing
    try:
        pkg = files("pi_contenerized")
        bundled_push = pkg.joinpath("push.ts")
        extensions_dir = Path(pi_home_host) / "extensions"
        target_push = extensions_dir / "push.ts"
        if not target_push.exists():
            if not bundled_push:
                print(f"Warning: bundled push.ts resource not found; skipping copy", file=sys.stderr)
            else:
                extensions_dir.mkdir(parents=True, exist_ok=True)
                # Use as_file to get a real path to the resource, then copy
                with as_file(bundled_push) as bp:
                    shutil.copyfile(str(bp), str(target_push))
                print(f"Installed extension: {target_push}")
    except Exception as e:
        print(f"Failed to ensure push.ts extension in {extensions_dir}: {e}", file=sys.stderr)
        return 2

    # Recreate the FIFO so we start fresh, then start a monitor thread that logs to files
    try:
        if os.path.exists(pi_queue):
            try:
                os.remove(pi_queue)
            except Exception:
                # best-effort; if we can't remove, continue if it's already a fifo
                pass
        os.mkfifo(pi_queue)
    except Exception as e:
        print(f"Failed to create PI_QUEUE FIFO at {pi_queue}: {e}", file=sys.stderr)
        return 2

    # Start watcher thread that writes to log files inside pi_home
    watcher = threading.Thread(target=_monitor_pipe_to_files, args=(pi_queue, pi_home_host, workdir_host), daemon=True)
    watcher.start()

    # Pass through selected API key env vars if present
    env_vars = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY"]
    env_args: List[str] = []
    for v in env_vars:
        val = os.environ.get(v)
        if val:
            env_args.extend(["-e", f"{v}={val}"])

    # Base podman run args
    podman_cmd = ["podman", "run", "--rm", "-it"]

    # Security / resource limits
    podman_cmd.extend([
        "--userns=keep-id",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=512",
        "--memory=2g",
        "--cpus=2",
        "--read-only",
        "--tmpfs", "/tmp:rw,size=256m",
        "-v", f"{workdir_host}:{workdir_guest}:rw",
        "-v", f"{pi_home_host}:/home/node/.pi:rw",
        "-v", f"{pi_queue}:{pi_queue}:rw",
        "-w", workdir_guest,
        "-e", "PATH=/home/node/.npm-global/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    ])

    # Insert any API env args
    podman_cmd.extend(env_args)

    # Image and command
    podman_cmd.append(image_tag)

    # Forward pi binary and arguments
    pi_args = [pi_bin] + (args.pi_args or [])
    podman_cmd.extend(pi_args)

    try:
        # Run and attach to current stdio
        _run(podman_cmd)
        return 0
    except subprocess.CalledProcessError as e:
        print(f"run failed: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"run: unexpected error: {e}", file=sys.stderr)
        return 2


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pi-contenerized",
                                     description="pi-contenerized CLI")
    subparsers = parser.add_subparsers(title="subcommands", dest="subcommand")

    # build
    p_build = subparsers.add_parser("build", help="Build the project image (podman)")
    p_build.add_argument("--no-cache", action="store_true", help="Do not use cache when building")
    p_build.set_defaults(func=build)

    # run
    p_run = subparsers.add_parser("run", help="Run the project image (podman)")
    p_run.add_argument("--pi-home", dest="pi_home", help="Host path for persistent pi state (default: ~/pi-home)")
    p_run.add_argument("workdir", help="Host path to mount as the workdir inside the container")
    p_run.add_argument("pi_args", nargs=argparse.REMAINDER, help="Arguments to forward to the pi binary inside the container")
    p_run.set_defaults(func=run)

    return parser


def main(argv=None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "func"):
        parser.print_help()
        return 1

    try:
        return args.func(args) or 0
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
