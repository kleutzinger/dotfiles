#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "pocketbase",
#     "diskcache",
#     "click",
#     "shortuuid",
# ]
# ///

import json
import os
import sys
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Any, Optional
import time
import concurrent.futures
from shortuuid import uuid

# Third-party imports (inline dependencies managed by uv)
import click
from pocketbase import PocketBase
from pocketbase.client import FileUpload
import diskcache as dc

# Initialize cache
cache = dc.Cache("/tmp/coconut-cache")

# Environment variables
POCKETBASE_URL = os.environ.get("POCKETBASE_URL")
POCKETBASE_USERNAME = os.environ.get("POCKETBASE_USERNAME")
POCKETBASE_PASSWORD = os.environ.get("POCKETBASE_PASSWORD")

# Initialize PocketBase client
pb = PocketBase(POCKETBASE_URL)


def relative_time(date: datetime) -> str:
    """Convert datetime to relative time string (e.g. 1 year, 2 months, 3 days, 4 hours ago)"""
    # Ensure 'date' is timezone-aware and in UTC
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    else:
        date = date.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    elapsed = now - date

    units = [
        {"label": "year", "seconds": 365 * 24 * 60 * 60},
        {"label": "month", "seconds": 30 * 24 * 60 * 60},
        {"label": "day", "seconds": 24 * 60 * 60},
        {"label": "hour", "seconds": 60 * 60},
        {"label": "minute", "seconds": 60},
        {"label": "second", "seconds": 1},
    ]

    result = []
    remaining_seconds = elapsed.total_seconds()

    if remaining_seconds < 0:
        return "just now"

    for unit in units:
        unit_time = int(remaining_seconds // unit["seconds"])
        if unit_time > 0:
            plural = "s" if unit_time > 1 else ""
            result.append(f"{unit_time} {unit['label']}{plural}")
            remaining_seconds -= unit_time * unit["seconds"]
            if len(result) >= 2:  # Only show at most 2 units
                break

    if not result:
        return "just now"

    return ", ".join(result) + " ago"


def hours_ago(date: datetime) -> str:
    """Convert datetime to hours ago format"""
    # Ensure 'date' is timezone-aware and in UTC
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    else:
        date = date.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    elapsed = now - date
    hours = max(0, int(elapsed.total_seconds() // 3600))
    return f"{hours}hr"


# Equivalent paths across different machines
EQUIV_PATH_ARR = [
    os.path.expanduser("~"),
    "/home/kevin",
    "/Volumes/orico",
    "/run/media/kevin/orico",
    "/run/media/kevin/tosh",
    "/Users/kevin",
]


EQUIV_EXT_ARR = [
    ".mp4",
    ".m4v",
]


@lru_cache(maxsize=None)
def cached_exists(path: str) -> bool:
    """os.path.exists, memoized for the lifetime of the process."""
    return os.path.exists(path)


def concurrent_path_finder(records: List[Any]) -> List[Dict]:
    """Find existing paths for records concurrently"""
    path_map = {}
    unique_paths = set(record.path for record in records)

    def resolve_path(original_path: str) -> Dict[str, Any]:
        if original_path in path_map:
            return path_map[original_path]

        if cached_exists(original_path):
            result = {"path": original_path, "exists": True}
            path_map[original_path] = result
            return result

        # Find present prefix
        present_prefix = None
        for prefix in EQUIV_PATH_ARR:
            if original_path.startswith(prefix):
                present_prefix = prefix
                break

        # Find present extension
        present_ext = None
        for ext in EQUIV_EXT_ARR:
            if original_path.endswith(ext):
                present_ext = ext
                break

        # Try all combinations of equivalent paths and extensions
        paths_to_try = []

        if present_prefix:
            for equivalent_path in EQUIV_PATH_ARR:
                new_path = original_path.replace(present_prefix, equivalent_path, 1)
                paths_to_try.append(new_path)

                # Also try with different extensions
                if present_ext:
                    for equivalent_ext in EQUIV_EXT_ARR:
                        if equivalent_ext != present_ext:
                            new_path_with_ext = new_path[:-len(present_ext)] + equivalent_ext
                            paths_to_try.append(new_path_with_ext)

        # Also try just changing the extension without changing the path
        if present_ext:
            for equivalent_ext in EQUIV_EXT_ARR:
                if equivalent_ext != present_ext:
                    new_path_with_ext = original_path[:-len(present_ext)] + equivalent_ext
                    paths_to_try.append(new_path_with_ext)

        # Check all generated paths
        for path_to_check in paths_to_try:
            if cached_exists(path_to_check):
                result = {"path": path_to_check, "exists": True}
                path_map[original_path] = result
                return result

        result = {"path": original_path, "exists": False}
        path_map[original_path] = result
        return result

    # Process paths concurrently using threading for I/O operations
    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
        futures = {executor.submit(resolve_path, path): path for path in unique_paths}
        for future in concurrent.futures.as_completed(futures):
            future.result()  # Ensure all complete

    # Update records with resolved paths
    updated_records = []
    for record in records:
        resolved = path_map[record.path]
        # Convert record to dict and merge with resolved path info
        record_dict = {
            "id": record.id,
            "created": record.created,
            "updated": record.updated,
            "path": record.path,
            "hostname": record.hostname,
            "sec": record.sec,
            "image": record.image,
            "imageUrl": getattr(record, "imageUrl", None),
            "timeAgo": getattr(record, "timeAgo", None),
            "note": getattr(record, "note", None),
            "since": getattr(record, "since", None),
            **resolved,
        }
        updated_records.append(record_dict)

    return updated_records


def hhmmss_to_sec(time_str: str) -> int:
    """Convert time string (hh:mm:ss, mm:ss, or ss) to seconds"""
    time_str = time_str.replace(".", ":")
    parts = [int(x) for x in time_str.split(":")]

    total_seconds = 0
    for part in parts:
        total_seconds = total_seconds * 60 + part

    return total_seconds


def run_command(cmd: List[str], capture: bool = True) -> str:
    """Run shell command and return output"""
    if capture:
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, cmd, result.stderr)
        return result.stdout.strip()
    else:
        # Run without capturing output to allow terminal interaction
        result = subprocess.run(cmd)
        if result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, cmd)
        return ""


def read_key() -> str:
    """Read a single keypress without waiting for Enter (falls back to a line when not a tty)."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().strip()[:1]
    import termios
    import tty

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
    if ch == "\x03":
        raise KeyboardInterrupt
    return ch


def ask_show_pictures() -> str:
    """Ask whether to show sensitive info (path/uri) and pictures.
    Blocks until answered.
    Returns 'show' (y), 'first' (f: skip images but keep going),
    'path' (p: print path/info and ask again), or 'cancel'."""
    print(
        "Show path & pictures? [y]es / [n]o / [f]irst (skip images) / [p]ath info:",
        end=" ",
        flush=True,
    )
    answer = read_key().lower()
    print(answer if answer.isprintable() else "")
    if answer == "y":
        return "show"
    if answer == "f":
        return "first"
    if answer == "p":
        return "path"
    return "cancel"


def countdown_clear(seconds: int):
    """Countdown and clear screen"""
    print(f"clearing in {seconds} seconds...")
    for i in range(seconds, 0, -1):
        print(f"{i} ", end="", flush=True)
        time.sleep(1)
    run_command(["clear"], capture=False)


def list_coconuts():
    """List all coconut records"""
    # Authenticate with PocketBase
    pb.collection("users").auth_with_password(POCKETBASE_USERNAME, POCKETBASE_PASSWORD)

    records = pb.collection("coconuts").get_full_list()

    # Add imageUrl to each record
    for record in records:
        record_id = record.id
        updated = record.updated
        key = f"{record_id}-{updated}-imageUrl"

        if key in cache:
            record.imageUrl = cache[key]
        else:
            record.imageUrl = f"{POCKETBASE_URL}/api/files/{record.collection_id}/{record.id}/{record.image}"
            cache[key] = record.imageUrl

        # Handle datetime - could be string or datetime object
        if isinstance(record.created, str):
            created_datetime = datetime.fromisoformat(
                record.created.replace(".000Z", "").replace("Z", "+00:00")
            )
        else:
            created_datetime = record.created

        record.timeAgo = (
            f"({hours_ago(created_datetime)}) {relative_time(created_datetime)}"
        )
        record._created_datetime = created_datetime  # Store for later use

    # Sort records by created time (only once)
    records_sorted = sorted(records, key=lambda r: r._created_datetime)

    # Calculate 'since' (hours since previous entry)
    prev_created = None
    for record in records_sorted:
        if prev_created is not None:
            delta = (record._created_datetime - prev_created).total_seconds() / 3600
            record.since = round(delta, 2)
        else:
            record.since = None
        prev_created = record._created_datetime

    # Remove helper attribute before path resolution
    for record in records_sorted:
        if hasattr(record, "_created_datetime"):
            delattr(record, "_created_datetime")

    resolved_records = concurrent_path_finder(records_sorted)
    print(json.dumps(resolved_records, indent=2, default=str))


def create_coconut(
    sec: Optional[int] = None,
    note: Optional[str] = None,
    path: Optional[str] = None,
    first_thumb: bool = False,
):
    """Create a new coconut record"""
    # Authenticate with PocketBase
    pb.collection("users").auth_with_password(POCKETBASE_USERNAME, POCKETBASE_PASSWORD)

    # Get hostname
    hostname = run_command(["hostname"])

    # Get recent played VLC data
    vlc_cmd = ["fish", "-c", "recent_played_vlc.py --json"]
    if path:
        vlc_cmd = ["fish", "-c", f"recent_played_vlc.py --json --path '{path}'"]
    vlc_data = run_command(vlc_cmd)
    # Gate sensitive output (path/uri) and pictures behind one prompt
    if first_thumb:
        mode = "first"
    else:
        while True:
            mode = ask_show_pictures()
            if mode == "path":
                print(vlc_data)
                continue
            break
        if mode == "cancel":
            print("Cancelled.")
            sys.exit(1)
    if mode == "show":
        print(vlc_data)
    data = json.loads(vlc_data)
    uri = data["uri"]
    vlc_sec = data["sec"]
    path = data["path"]
    duration = data["duration"]

    # Use provided sec value if given, otherwise use VLC's position
    sec_value = sec if sec is not None else vlc_sec

    seek_to = f"00:00:{sec_value}" if sec_value > 0 else "30%"

    def generate_and_select_thumbnail(path: str, seek_to: str, mode: str) -> str:
        """Generate multiple thumbnails and let user select one.
        Returns the path to the selected thumbnail."""
        while True:
            # Create multiple thumbnails at different positions
            thumbnail_paths = []
            seek_positions = []

            # Calculate 5 positions around the seek point plus quarter marks
            base_sec = int(seek_to[6:]) if seek_to.startswith("00:00:") else 30
            offsets = [-10, -5, 0, 5, 10]

            # Add positions around the seek point
            for offset in offsets:
                pos_sec = max(0, base_sec + offset)
                seek_positions.append(f"00:00:{pos_sec}")

            # Add quarter mark positions
            duration_sec = int(duration)
            quarter_positions = [
                int(duration_sec * 0.25),
                int(duration_sec * 0.5),
                int(duration_sec * 0.75),
            ]
            for pos_sec in quarter_positions:
                seek_positions.append(f"00:00:{pos_sec}")
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            temp_dir = f"/tmp/thumb-{timestamp}-{uuid()}"
            os.makedirs(temp_dir, exist_ok=True)
            # Generate thumbnails
            for pos in seek_positions:
                thumb_path = f"{temp_dir}/{uuid()}.jpg"
                thumbnail_paths.append(thumb_path)
                run_command(
                    [
                        "ffmpegthumbnailer",
                        f"-t{pos}",
                        "-s512",
                        "-i",
                        path,
                        "-o",
                        thumb_path,
                    ]
                )

            # Let user select preferred thumbnail
            selector_args = ["image_selector.py"] + thumbnail_paths
            if mode == "first":
                print(
                    f"Images suppressed, selecting first thumbnail: {thumbnail_paths[0]}"
                )
                selected_path = thumbnail_paths[0]
            else:
                selected_path = run_command(selector_args, capture=True).strip()

                # Show selected thumbnail (confirmation already given)
                print(f"Selected: timg '{selected_path}'")
                print(f"temp_dir: {temp_dir}")
                run_command(["timg", selected_path], capture=False)
            return selected_path

    # Get thumbnail using the new function
    thumbnail_path = generate_and_select_thumbnail(path, seek_to, mode)

    # Prepare upload data

    # Upload to PocketBase
    with open(thumbnail_path, "rb") as f:
        to_upload = {
            "path": path,
            "hostname": hostname,
            "sec": sec_value,
            "image": FileUpload((os.path.basename(thumbnail_path), f)),
            "note": note,
        }

        if mode == "show":
            print(to_upload)
        print("upload? ctrl+c to cancel")
        countdown_clear(3)
        out = pb.collection("coconuts").create(to_upload)
        print("upload complete")
        print(out.path)
        countdown_clear(2)

    # Clean up thumbnail
    try:
        os.unlink(thumbnail_path)
    except OSError:
        pass


@click.group(invoke_without_command=True)
@click.pass_context
@click.option(
    "--sec",
    help="Timestamp in format hh:mm:ss, mm:ss, or ss (also accepts 5.02 for 5:02)",
)
@click.option(
    "--note",
    help="Optional note for this coconut",
)
@click.option(
    "--path",
    help="Use a custom file path instead of the most recently played VLC file",
)
@click.option(
    "--first",
    "-f",
    help="choose the first thumbnail (suppress images)",
    is_flag=True,
    default=False,
)
def cli(ctx, sec, note, path, first):
    """Coconut media thumbnail manager"""
    if ctx.invoked_subcommand is None:
        # Default behavior - create coconut
        # Convert sec to integer if provided
        sec_value = hhmmss_to_sec(sec) if sec else None
        create_coconut(sec_value, note, path, first_thumb=first)


@cli.command()
def list():
    """List all coconut records"""
    list_coconuts()


if __name__ == "__main__":
    cli()
