"""pi-contenerized CLI entrypoint
"""
import argparse
import sys


def install_deps(args: argparse.Namespace) -> int:
    """Stub for installing dependencies.

    This function should later handle installing dependencies into a container
    or virtual environment. For now it only prints the received arguments.
    """
    print("[stub] install-deps called")
    if args.requirements:
        print(f"Would install from requirements file: {args.requirements}")
    if args.force:
        print("Force install requested")
    return 0


def build(args: argparse.Namespace) -> int:
    """Stub for build subcommand.

    Eventually this should build a container image or similar. For now it
    just echoes what would be done.
    """
    print("[stub] build called")
    if args.tag:
        print(f"Would build image with tag: {args.tag}")
    if args.no_cache:
        print("Would build without cache")
    return 0


def run(args: argparse.Namespace) -> int:
    """Stub for run subcommand.

    This would normally run the built container. Currently it prints the
    parameters.
    """
    print("[stub] run called")
    print(f"Command to run: {args.command}")
    if args.detach:
        print("Would run in detached mode")
    return 0


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pi-contenerized",
                                     description="pi-contenerized CLI (stub)")
    subparsers = parser.add_subparsers(title="subcommands", dest="subcommand")

    # install-deps
    p_install = subparsers.add_parser("install-deps", help="Install project dependencies (stub)")
    p_install.add_argument("-r", "--requirements", help="Path to requirements.txt")
    p_install.add_argument("-f", "--force", action="store_true", help="Force reinstall of deps")
    p_install.set_defaults(func=install_deps)

    # build
    p_build = subparsers.add_parser("build", help="Build the project (stub)")
    p_build.add_argument("-t", "--tag", help="Image tag to use")
    p_build.add_argument("--no-cache", action="store_true", help="Do not use cache when building")
    p_build.set_defaults(func=build)

    # run
    p_run = subparsers.add_parser("run", help="Run the project (stub)")
    p_run.add_argument("-d", "--detach", action="store_true", help="Run in background/detached mode")
    p_run.add_argument("command", nargs=argparse.REMAINDER, help="Command to run inside the container")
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
