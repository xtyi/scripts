#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def debug(msg: str) -> None:
    print(msg, file=sys.stdout)


def download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    debug(f"Downloading {url}")
    try:
        with urlopen(url) as response, open(dest, "wb") as fh:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                fh.write(chunk)
    except HTTPError as exc:
        raise RuntimeError(f"Failed to download {url}: HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"Failed to download {url}: {exc.reason}") from exc
    debug(f"Saved to {dest}")


def join_remote_path(base: str, filename: str) -> str:
    if base.endswith("/"):
        return f"{base}{filename}"
    return f"{base}/{filename}"


def print_remaining_commands(commit: str, remote_tmp_dir: str, server_tar: str, cli_tar: str) -> None:
    print(f"mkdir -p ~/.vscode-server/cli/servers/Stable-{commit}/server")
    print("cd ~/.vscode-server")
    cli_path = join_remote_path(remote_tmp_dir, cli_tar)
    print(f"tar -xzf {shlex.quote(cli_path)} && mv code code-{commit}")
    print(f"cd ~/.vscode-server/cli/servers/Stable-{commit}")
    server_path = join_remote_path(remote_tmp_dir, server_tar)
    print(f"tar -xzf {shlex.quote(server_path)} -C server --strip-components=1")
    cleanup_targets = [
        shlex.quote(join_remote_path(remote_tmp_dir, server_tar)),
        shlex.quote(join_remote_path(remote_tmp_dir, cli_tar)),
    ]
    print(f"rm -f {' '.join(cleanup_targets)}")


def run_scp(local_path: Path, target: str, remote_path: str) -> None:
    scp_target = f"{target}:{remote_path}"
    cmd = ["scp", str(local_path), scp_target]
    debug(f"Running: {' '.join(shlex.quote(part) for part in cmd)}")
    subprocess.run(cmd, check=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Download VS Code server packages and upload them to a remote host."
    )
    parser.add_argument("commit", help="VS Code server commit hash (e.g. 123abc...).")
    parser.add_argument(
        "target",
        help="SSH target, e.g. user@host or a Host entry from ~/.ssh/config.",
    )
    parser.add_argument(
        "--arch",
        choices=["x64", "arm64"],
        default="x64",
        help="Target CPU architecture for the remote host (default: x64).",
    )
    parser.add_argument(
        "-p",
        "--print",
        dest="print_only",
        action="store_true",
        help="Only print guidance commands without downloading or uploading.",
    )

    return parser.parse_args()


def main() -> int:
    args = parse_args()

    commit = args.commit
    slug = args.arch
    server_filename = f"vscode-server-linux-{slug}-{commit}.tar.gz"
    cli_filename = f"vscode-server-cli-linux-{slug}-{commit}.tar.gz"
    remote_tmp = "/tmp"

    if args.print_only:
        debug("本地上传示例命令（如已存在可跳过）:")
        print(
            f"scp {server_filename} {args.target}:{join_remote_path(remote_tmp, server_filename)}"
        )
        print(
            f"scp {cli_filename} {args.target}:{join_remote_path(remote_tmp, cli_filename)}"
        )
        debug("\n需要在远程服务器上执行的命令（按顺序运行）:")
        print_remaining_commands(commit, remote_tmp, server_filename, cli_filename)
        return 0

    def execute(download_root: Path) -> int:
        server_url = (
            f"https://update.code.visualstudio.com/commit:{commit}/server-linux-{slug}/stable"
        )
        server_local = download_root / server_filename

        cli_url = (
            f"https://update.code.visualstudio.com/commit:{commit}/cli-linux-{slug}/stable"
        )
        cli_local = download_root / cli_filename

        if not server_local.exists():
            download_file(server_url, server_local)
        else:
            debug(f"Reusing cached file {server_local}")

        if not cli_local.exists():
            download_file(cli_url, cli_local)
        else:
            debug(f"Reusing cached file {cli_local}")

        remote_server_path = join_remote_path(remote_tmp, server_local.name)
        run_scp(server_local, args.target, remote_server_path)

        remote_cli_path = join_remote_path(remote_tmp, cli_local.name)
        run_scp(cli_local, args.target, remote_cli_path)

        debug("\n需要在远程服务器上执行的命令（按顺序运行）:")
        print_remaining_commands(commit, remote_tmp, server_local.name, cli_local.name)

        debug("\n完成后，运行 VS Code Remote-SSH 即可使用。")
        return 0

    cache_root = Path("/tmp/vscode-server-cache")
    try:
        cache_root.mkdir(parents=True, exist_ok=True)
        return execute(cache_root)
    except subprocess.CalledProcessError as exc:
        print(f"Command failed: {exc}", file=sys.stderr)
        return exc.returncode or 1
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130
    except Exception as exc:  # pylint: disable=broad-except
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
