#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "click",
#     "requests",
#     "beautifulsoup4",
# ]
# ///

import os
import json
import re
import requests
import click
import tempfile
from typing import TypedDict, List
from common import fzf_choose
from datetime import datetime
from urllib.parse import urlparse
import shlex
import subprocess
import sys
from bs4 import BeautifulSoup

KEVBOT_SGG_ID = "658c6a49"
KEVBOT_PARRY_ID = "019d9489-f8ac-7025-ada5-948de9c7511d"

API_KEY = os.getenv("START_GG_API_KEY")
if not API_KEY:
    raise ValueError("START_GG_API_KEY environment variable is required")

PARRY_API_KEY = os.getenv("PARRY_GG_API_KEY")

DEPLOYED_TRILIUM_URL = "https://tril.kevbot.xyz"
LOCAL_TRILIUM_URL = "http://127.0.0.1:37840"
# Switched to the local instance by the --local flag
trilium_url = DEPLOYED_TRILIUM_URL
# Seconds to wait on trilium before giving up
TRILIUM_TIMEOUT = 10


class Bracket(TypedDict):
    title: str
    VODs: List[str]
    BracketUrl: str
    Date: str


"""
example response from
https://tril.kevbot.xyz/custom/brackets

[
  {
    "title": "Get On My Level: Forever - Canadian Fighting Game Championships",
    "VODs": [],
    "BracketUrl": "https://www.start.gg/tournament/get-on-my-level-forever-canadian-fighting-game-championships/event/super-smash-bros-melee-singles",
    "Date": "2025-07-05"
    "relativeDate": "X days ago"
  }, ...
]

"""


def is_parry_url(url: str) -> bool:
    """Check if a URL points at parry.gg"""
    host = (urlparse(url if "//" in url else f"//{url}").hostname or "").lower()
    return host == "parry.gg" or host.endswith(".parry.gg")


def url2slug(url: str) -> str:
    if is_parry_url(url):
        # https://parry.gg/<tournament-slug>/<event-slug>/...
        path = urlparse(url if "//" in url else f"//{url}").path
        path_segments = [segment for segment in path.split("/") if segment]
        if len(path_segments) < 2:
            raise ValueError(f"Not a parry.gg event URL: {url}")
        return "/".join(path_segments[:2])
    path_segments = [segment for segment in url.split("/") if segment]
    i = path_segments.index("tournament")
    return "/".join(path_segments[i : i + 4])


def get_brackets() -> List[Bracket]:
    """Fetch brackets from the API"""
    try:
        response = requests.get(
            f"{trilium_url}/custom/brackets", timeout=TRILIUM_TIMEOUT
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        hint = "" if trilium_url == LOCAL_TRILIUM_URL else " (try --local-trilium)"
        raise click.ClickException(f"Could not reach {trilium_url}: {e}{hint}")


# Known Melee characters for parsing
MELEE_CHARACTERS = [
    "Captain Falcon",
    "Donkey Kong",
    "Dr Mario",
    "Dr. Mario",
    "Ice Climbers",
    "Ice Climber",
    "Jigglypuff",
    "Young Link",
    "Falco",
    "Fox",
    "Marth",
    "Peach",
    "Sheik",
    "Luigi",
    "Samus",
    "Yoshi",
    "Ganon",
    "Ganondorf",
    "Pikachu",
    "Mario",
    "Mewtwo",
    "Ness",
    "Pichu",
    "Zelda",
    "Link",
    "Roy",
    "Kirby",
    "Bowser",
    "Game & Watch",
    "Mr. Game & Watch",
    "Falcon",
]


CHAR_CACHE_FILE = os.path.join(tempfile.gettempdir(), "brackets_char_cache.html")


def fetch_character_html(force: bool = False) -> str:
    """Fetch and cache the character HTML data"""
    if not force and os.path.exists(CHAR_CACHE_FILE):
        with open(CHAR_CACHE_FILE, "r") as f:
            return f.read()

    try:
        response = requests.get(
            f"{trilium_url}/custom/brackets-html/", timeout=TRILIUM_TIMEOUT
        )
        response.raise_for_status()
        html = response.text
        with open(CHAR_CACHE_FILE, "w") as f:
            f.write(html)
        return html
    except requests.RequestException as e:
        click.echo(f"Warning: Could not fetch character data: {e}", err=True)
        return ""


def get_character_lookup(html: str) -> dict[str, str]:
    """Parse HTML and build a tag -> character lookup"""
    if not html:
        return {}

    soup = BeautifulSoup(html, "html.parser")
    lookup: dict[str, str] = {}

    # Find all table cells in the first column (opponent cells)
    for table in soup.find_all("table"):
        for row in table.find_all("tr"):
            cells = row.find_all("td")
            if cells:
                text = cells[0].get_text(strip=True)
                if not text:
                    continue

                # Try to extract character from the end of the string
                found_char = None
                tag = text

                for char in sorted(MELEE_CHARACTERS, key=len, reverse=True):
                    if text.lower().endswith(" " + char.lower()):
                        found_char = char
                        tag = text[: -(len(char) + 1)].strip()
                        break

                if found_char and tag:
                    # Store lowercase tag for case-insensitive lookup
                    tag_lower = tag.lower()
                    if tag_lower not in lookup:
                        lookup[tag_lower] = found_char

    return lookup


def get_entrants(slug: str, num: int = 512):
    """Fetch entrants from start.gg API"""
    query = """
    query GetEventSeeds($slug: String!, $num: Int!) {
        event(slug: $slug) {
            id
            name
            phases {
                seeds(query: {
                    page: 1
                    perPage: $num
                }) {
                    nodes {
                        seedNum
                        entrant {
                            name
                        }
                    }
                }
            }
            entrants(query: {
                page: 1
                perPage: $num
            }) {
                nodes {
                    name
                }
            }
        }
    }
    """

    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    response = requests.post(
        "https://api.start.gg/gql/alpha",
        json={"query": query, "variables": {"slug": slug, "num": num}},
        headers=headers,
    )

    if response.status_code != 200:
        click.echo(f"Error: {response.status_code}", err=True)
        click.echo(response.text, err=True)
        raise click.Abort()

    data = response.json()
    if "errors" in data:
        click.echo("GraphQL Errors:", err=True)
        for error in data["errors"]:
            click.echo(error["message"], err=True)
        raise click.Abort()

    return data["data"]["event"]


def parry_request(service: str, method: str, body: dict) -> dict:
    """Call the parry.gg JSON-over-HTTP API"""
    if not PARRY_API_KEY:
        raise click.ClickException("PARRY_GG_API_KEY environment variable is required")
    response = requests.post(
        f"https://grpcweb.parry.gg/parrygg.services.{service}/{method}",
        json=body,
        headers={"X-API-KEY": PARRY_API_KEY, "Content-Type": "application/json"},
    )
    if response.status_code != 200:
        click.echo(f"Error: {response.status_code}", err=True)
        click.echo(response.text, err=True)
        raise click.Abort()
    return response.json()


def get_parry_entrants(url: str) -> tuple[str, list[dict]]:
    """Fetch an event's name and seeded entrants from parry.gg"""
    tournament_slug, event_slug = url2slug(url).split("/")
    slug_path = {"tournamentSlug": tournament_slug, "eventSlug": event_slug}
    event = parry_request(
        "EventService", "GetEvent", {"identifier": {"eventSlugPath": slug_path}}
    ).get("event", {})
    data = parry_request(
        "EventService",
        "GetEventEntrants",
        {"eventIdentifier": {"eventSlugPath": slug_path}},
    )
    entrants = []
    for event_entrant in data.get("eventEntrants", []):
        name = event_entrant.get("name") or " / ".join(
            u.get("gamerTag", "") for u in event_entrant.get("entrant", {}).get("users", [])
        )
        # proto3 JSON leaves out zero values, so a missing seed is 0 (unseeded)
        entrants.append({"seed": event_entrant.get("seed", 0), "name": name})
    return event.get("name", event_slug), entrants


def get_parry_kevbot_sets(url: str, char_lookup: dict[str, str]) -> list[dict]:
    """Fetch kevbot's sets for a parry.gg event, in the same shape `sets` prints"""
    tournament_slug, event_slug = url2slug(url).split("/")
    click.echo(f"Fetching kevbot's matches from parry.gg {tournament_slug}/{event_slug}...", err=True)
    data = parry_request(
        "MatchService",
        "GetMatches",
        {
            "filter": {
                "userId": KEVBOT_PARRY_ID,
                "event": {
                    "eventSlugPath": {
                        "tournamentSlug": tournament_slug,
                        "eventSlug": event_slug,
                    }
                },
            }
        },
    )

    kevbot_sets = []
    for context in data.get("matches", []):
        match = context["match"]
        slots = match.get("slots", [])
        if len(slots) != 2:
            continue
        seeds = {seed["id"]: seed for seed in context.get("seeds", [])}

        def slot_users(slot):
            seed = seeds.get(slot.get("seedId"), {})
            return seed.get("eventEntrant", {}).get("entrant", {}).get("users", [])

        kevbot_slot = next(
            (
                i
                for i, slot in enumerate(slots)
                if any(u.get("id") == KEVBOT_PARRY_ID for u in slot_users(slot))
            ),
            None,
        )
        if kevbot_slot is None:
            continue
        opponent = slots[1 - kevbot_slot]
        opponent_users = slot_users(opponent)
        if not opponent_users:
            # Bye or opponent not decided yet
            continue

        opponent_name = " / ".join(u.get("gamerTag", "") for u in opponent_users)
        char = char_lookup.get(opponent_name.lower())
        if char:
            opponent_name = f"{opponent_name} {char}"

        round_label = context.get("round", {}).get("label") or f"Round {match.get('round', 0)}"

        if match.get("state") == "MATCH_STATE_COMPLETED":
            kevbot = slots[kevbot_slot]
            if "SLOT_STATE_DQ" in (kevbot.get("state"), opponent.get("state")):
                formatted_score = "DQ"
            else:
                # proto3 JSON leaves out zero values, so a missing score is 0
                formatted_score = f"{kevbot.get('score', 0):g}-{opponent.get('score', 0):g}"
        else:
            formatted_score = "?-?"

        kevbot_sets.append(
            {
                "opponent": opponent_name,
                "status": "",
                "score": formatted_score,
                "round": abbreviate_round(round_label),
                "round_num": match.get("round", 0),
                "completedAt": match.get("endedAt", ""),
            }
        )
    return kevbot_sets


def abbreviate_round(round_text: str) -> str:
    """Abbreviate round names, e.g. "Winners Semi-Final" -> "WS" """
    round_lower = round_text.lower().replace("-", "")

    # Start with bracket type
    if "winners" in round_lower:
        abbrev = "W"
    elif "losers" in round_lower:
        abbrev = "L"
    elif "grand" in round_lower:
        abbrev = "GF"
    else:
        abbrev = ""

    # Add round type
    if "quarter" in round_lower:
        abbrev += "Q"
    elif "semi" in round_lower:
        abbrev += "S"
    elif "final" in round_lower:
        if abbrev != "GF":  # Don't add F to GF
            abbrev += "F"

    return abbrev if abbrev else round_text


def load_char_lookup() -> dict[str, str]:
    """Get character lookup from historical data (force refresh cache each run)"""
    click.echo("Fetching character data...", err=True)
    html = fetch_character_html(force=True)
    char_lookup = get_character_lookup(html)
    click.echo(f"Loaded {len(char_lookup)} opponent-character mappings", err=True)
    return char_lookup


def print_and_copy_sets(kevbot_sets: list[dict]) -> None:
    """Print the sets and copy them to the clipboard as an HTML table"""
    click.echo(f"Kevbot sets found: {len(kevbot_sets)}", err=True)

    if not kevbot_sets:
        click.echo("No sets found for kevbot in this tournament.")
        return

    # Sort by completion time (most recent first)
    kevbot_sets.sort(key=lambda x: x["completedAt"], reverse=True)

    # Print console summary
    click.echo("Tournament Results:")
    for set_info in kevbot_sets:
        click.echo(f"{set_info['opponent']} {set_info['score']} {set_info['round']}")
    click.echo()

    # Generate HTML table
    html_rows = []
    for set_info in kevbot_sets:
        html_rows.append(
            f"<tr><td>{set_info['opponent']}</td><td>{set_info['status']}</td><td>{set_info['score']} {set_info['round']}</td></tr>"
        )

    html_table = f"<table><tbody>{''.join(html_rows)}</tbody></table>"

    # Copy HTML to clipboard
    try:
        if sys.platform == "darwin":
            # macOS: use clippy
            subprocess.run(
                ["clippy", "--mime", "text/html"],
                input=html_table,
                text=True,
                check=True,
            )
        else:
            # Linux: use xclip
            subprocess.run(
                ["xclip", "-selection", "clipboard", "-i", "-t", "text/html"],
                input=html_table,
                text=True,
                check=True,
            )
        click.echo("HTML table copied to clipboard!")
    except subprocess.CalledProcessError as e:
        click.echo(f"Error copying to clipboard: {e}", err=True)
    except FileNotFoundError:
        tool = "clippy" if sys.platform == "darwin" else "xclip"
        click.echo(f"{tool} not found.")


@click.group()
@click.option(
    "--local-trilium",
    is_flag=True,
    help=f"Use the local trilium ({LOCAL_TRILIUM_URL}) instead of the deployed one ({DEPLOYED_TRILIUM_URL})",
)
def cli(local_trilium: bool):
    """Bracket information tool"""
    global trilium_url
    if local_trilium:
        trilium_url = LOCAL_TRILIUM_URL


def get_latest_bracket() -> Bracket:
    """Get the most recent bracket based on date"""
    brackets = get_brackets()
    if not brackets:
        raise click.ClickException("No brackets found")

    # Filter out future brackets and sort by date (most recent first)
    today = datetime.now().date()
    past_brackets = []

    for bracket in brackets:
        try:
            bracket_date = datetime.strptime(bracket.get("Date", ""), "%Y-%m-%d").date()
            if bracket_date <= today:
                past_brackets.append(bracket)
        except (ValueError, TypeError):
            # Skip brackets with invalid dates
            continue

    if not past_brackets:
        raise click.ClickException("No past brackets found")

    # Sort by date (most recent first)
    sorted_brackets = sorted(
        past_brackets, key=lambda x: x.get("Date", ""), reverse=True
    )
    return sorted_brackets[0]


def choose_bracket(latest: bool = False) -> Bracket:
    """Choose a bracket from the available ones"""
    if latest:
        return get_latest_bracket()

    brackets = get_brackets()
    chosen = fzf_choose(
        brackets,
        display_func=lambda x: f"{x.get('relativeDate'):12} - {x.get('title', '')}",
    )
    return chosen


def is_kevbot_set(s):
    """Check if a set contains kevbot"""
    if not s["slots"][0]["entrant"] or not s["slots"][1]["entrant"]:
        return False

    for slot in s["slots"]:
        if slot["entrant"] and slot["entrant"]["participants"]:
            for participant in slot["entrant"]["participants"]:
                if participant and (
                    "kevbot" in participant.get("gamerTag", "").lower()
                    or (
                        participant.get("user")
                        and participant.get("user", {}).get("id") == KEVBOT_SGG_ID
                    )
                ):
                    return True
    return False


@cli.command()
@click.option("--bracket", "bracket_url_or_slug", help="URL or slug of the bracket")
@click.option("--latest", is_flag=True, help="Choose the most recent bracket")
@click.option("--upload", is_flag=True, help="Upload a new bracket")
@click.option("--execute", is_flag=True, help="execute Uploading a new bracket")
@click.option("--nocleanup", is_flag=True, default=False, help="keep vid file around")
@click.option(
    "--local-video-file",
    type=click.Path(exists=True, dir_okay=False),
    help="Use a local video file instead of the bracket's VOD URL",
)
@click.option(
    "--stream/--no-stream",
    default=True,
    help="Pipe the VOD straight to YouTube without saving it to disk (default: on)",
)
@click.option(
    "--background", is_flag=True, help="Run vodbackup.py detached, logging to a file"
)
@click.option(
    "--skip",
    multiple=True,
    metavar="START-END",
    help="Cut out a section, e.g. --skip 2:10:00-2:45:30. Can be given more than once",
)
@click.option(
    "--multi-vod",
    type=click.Choice(["separate", "serial", "concatenate"]),
    help="How to upload a bracket with several VODs, instead of being asked. "
    "serial is separate, but with --background the uploads run one at a time instead of all at once",
)
def bracket(
    bracket_url_or_slug: str = None,
    latest: bool = False,
    upload: bool = False,
    execute: bool = False,
    nocleanup: bool = False,
    local_video_file: str = None,
    stream: bool = True,
    background: bool = False,
    skip: tuple[str, ...] = (),
    multi_vod: str = None,
) -> Bracket:
    """List available brackets, choose one

    If the bracket has more than one VOD, you choose between uploading them as
    separate videos or concatenating them first.
    """
    if bracket_url_or_slug:
        bracket = find_bracket_by_url(bracket_url_or_slug)
    else:
        bracket = choose_bracket(latest=latest)
    if upload or execute:
        title = bracket.get("title", "")
        title = title.replace("'", "")
        bracket_url = bracket.get("BracketUrl")
        cleanup_arg = "" if nocleanup else "--cleanup"
        description_arg = ""
        if not local_video_file and len(bracket.get("VODs", [])) > 1:
            metas, vod_urls = order_bracket_vods(bracket)
            mode = multi_vod or choose_multi_vod_mode(metas, vod_urls)
            if mode in ("separate", "serial"):
                if skip:
                    raise click.ClickException("--skip can't be used when uploading VODs separately")
                # serial + --background: one detached job uploads the VODs one at a time,
                # instead of each vodbackup.py detaching and all of them running at once
                serial_bg = mode == "serial" and background
                cmds = []
                for i, url in enumerate(vod_urls):
                    suffix = f" [VOD {i + 1} of {len(vod_urls)}]"
                    vod_title = title[: 100 - len(suffix)] + suffix
                    stream_arg = "--stream " if stream else "--no-stream "
                    bg_arg = "--background " if background and not serial_bg else ""
                    cmds.append(
                        f"vodbackup.py {cleanup_arg} --title {shlex.quote(vod_title)} "
                        f"--bracket-url {shlex.quote(bracket_url)} {bg_arg}{stream_arg}{shlex.quote(url)}"
                    )
                if upload:
                    for cmd in cmds:
                        click.echo(cmd)
                    if serial_bg:
                        click.echo("(run one after another in a single background job)")
                if execute:
                    if serial_bg:
                        run_serial_in_background(cmds)
                    else:
                        for cmd in cmds:
                            click.echo(f"executing: {cmd}")
                            subprocess.run(cmd, shell=True, check=True)
                return Bracket
            # Concatenating can't be streamed; download and join first
            local_video_file = concat_bracket_vods(
                bracket, metas, vod_urls, execute=execute, nocleanup=nocleanup, dry_run=not execute
            )
            description_arg = f" --description {shlex.quote(vod_description(metas, vod_urls))}"
        if local_video_file:
            video_arg = f"--local-video-file '{local_video_file}'"
        else:
            vod = bracket["VODs"][0]["url"]
            video_arg = f"'{vod}'"
            video_arg = f"--{'stream' if stream else 'no-stream'} {video_arg}"
        if background:
            video_arg = f"--background {video_arg}"
        for section in skip:
            video_arg = f"--skip '{section}' {video_arg}"
        cmd = f"vodbackup.py {cleanup_arg} --title '{title}' --bracket-url '{bracket_url}'{description_arg} {video_arg}"
        if upload:
            click.echo(cmd)
        if execute:
            click.echo(f"executing: {cmd}")
            subprocess.run(cmd, shell=True, check=True)
    else:
        click.echo(json.dumps(bracket, indent=2))
    return Bracket


@cli.command()
@click.option("--tournament-url", required=True, help="URL of the tournament")
@click.option("--event-name", required=True, help="Name of the event")
def tourney2slug(tournament_url, event_name):
    """Find event by name in tournament and return the full slug"""
    # Extract tournament slug from URL
    tournament_slug = url2slug(tournament_url)

    # Query start.gg API to get tournament and find event by name
    query = """
    query GetTournamentEvents($slug: String!) {
        tournament(slug: $slug) {
            id
            name
            slug
            events {
                id
                name
                slug
            }
        }
    }
    """

    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}
    response = requests.post(
        "https://api.start.gg/gql/alpha",
        json={"query": query, "variables": {"slug": tournament_slug}},
        headers=headers,
    )

    if response.status_code != 200:
        click.echo(f"Error: {response.status_code}", err=True)
        click.echo(response.text, err=True)
        raise click.Abort()

    data = response.json()
    if "errors" in data:
        click.echo("GraphQL Errors:", err=True)
        for error in data["errors"]:
            click.echo(error["message"], err=True)
        raise click.Abort()

    tournament = data["data"]["tournament"]
    if not tournament:
        click.echo(f"Tournament not found: {tournament_slug}", err=True)
        raise click.Abort()

    # Find event by name (case-insensitive)
    matching_events = []
    for event in tournament["events"]:
        if event["name"].lower() == event_name.lower():
            matching_events.append(event)

    if not matching_events:
        click.echo(
            f"Event '{event_name}' not found in tournament '{tournament['name']}'",
            err=True,
        )
        click.echo("Available events:", err=True)
        for event in tournament["events"]:
            click.echo(f"  - {event['name']}", err=True)
        raise click.Abort()

    if len(matching_events) > 1:
        click.echo(f"Multiple events found with name '{event_name}':", err=True)
        for event in matching_events:
            click.echo(f"  - {event['name']} (slug: {event['slug']})", err=True)
        raise click.Abort()

    # Return the full slug
    event_slug = matching_events[0]["slug"]

    # Check if event_slug already contains the tournament part
    if event_slug.startswith(tournament_slug):
        full_slug = event_slug
    else:
        full_slug = f"{tournament_slug}/event/{event_slug}"

    click.echo(full_slug)
    return full_slug


def find_bracket_by_url(url_or_slug: str) -> "Bracket":
    """Find a bracket in the API by matching URL or slug"""
    brackets = get_brackets()
    try:
        target_slug = url2slug(url_or_slug) if url_or_slug.startswith("http") else url_or_slug
    except (ValueError, IndexError):
        target_slug = url_or_slug
    for bracket in brackets:
        try:
            if url2slug(bracket["BracketUrl"]) == target_slug:
                return bracket
        except (ValueError, KeyError):
            continue
    raise click.ClickException(f"Bracket not found: {url_or_slug}")


def get_vod_metadata(url: str) -> dict:
    """Fetch upload date and title from a VOD URL using yt-dlp (no download)"""
    result = subprocess.run(
        ["uvx", "--no-cache", "yt-dlp", "--skip-download", "--print", "%(upload_date)s\t%(title)s", url],
        capture_output=True,
        text=True,
    )
    output = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    if "\t" in output:
        date, title = output.split("\t", 1)
        return {"date": date.strip(), "title": title.strip()}
    return {"date": "", "title": url}


def download_vod(url: str) -> str:
    """Download a VOD with yt-dlp and return the filepath"""
    result = subprocess.run(
        ["uvx", "--no-cache", "yt-dlp", "--print", "after_move:filepath", url],
        capture_output=True,
        text=True,
    )
    filepath = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else None
    if not filepath or not os.path.exists(filepath):
        raise click.ClickException(f"Failed to download: {url}")
    return filepath


def ffmpeg_concat(files: list, output: str) -> None:
    """Concatenate video files with ffmpeg concat demuxer (no re-encode)"""
    fd, filelist_path = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w") as f:
            for file in files:
                f.write(f"file '{os.path.abspath(file)}'\n")
        subprocess.run(
            ["ffmpeg", "-f", "concat", "-safe", "0", "-i", filelist_path, "-c", "copy", output],
            check=True,
        )
    finally:
        if os.path.exists(filelist_path):
            os.remove(filelist_path)


def is_twitch_url(url: str) -> bool:
    """Check if a URL points at twitch.tv (including subdomains like m.twitch.tv)"""
    host = (urlparse(url).hostname or "").lower()
    return host == "twitch.tv" or host.endswith(".twitch.tv")


def order_bracket_vods(full_bracket: Bracket) -> tuple[list[dict], list[str]]:
    """Fetch metadata for a bracket's VODs and let the user confirm their order.

    Returns (metas, urls), both in the confirmed order. Each meta has date and title.
    """
    vod_urls = [v["url"] for v in full_bracket.get("VODs", [])]

    click.echo("Fetching VOD metadata...", err=True)
    metas = [get_vod_metadata(url) for url in vod_urls]

    # Auto-sort by upload date when every VOD has a date and they aren't all the same
    dates = [m["date"] for m in metas]
    if all(dates) and len(set(dates)) > 1:
        paired = sorted(zip(metas, vod_urls), key=lambda x: x[0]["date"])
        metas, vod_urls = [p[0] for p in paired], [p[1] for p in paired]

    while True:
        click.echo("\nProposed VOD order:")
        for i, (meta, url) in enumerate(zip(metas, vod_urls)):
            click.echo(f"  {i + 1}. {meta['date'] or 'unknown date'} - {meta['title']}")
            click.echo(f"     {url}")

        if click.confirm("\nUse this order?", default=True):
            break

        if len(vod_urls) == 2:
            order = [2, 1]
        else:
            answer = click.prompt(
                f"Enter new order as space-separated numbers (e.g. {' '.join(str(n) for n in range(len(vod_urls), 0, -1))})"
            )
            try:
                order = [int(n) for n in answer.split()]
            except ValueError:
                order = []
            if sorted(order) != list(range(1, len(vod_urls) + 1)):
                click.echo("Invalid order, try again.")
                continue
        metas = [metas[n - 1] for n in order]
        vod_urls = [vod_urls[n - 1] for n in order]
    return metas, vod_urls


def vod_description(metas: list[dict], vod_urls: list[str]) -> str:
    """Description text crediting the original VOD titles and links"""
    lines = ["Original videos:"]
    for i, (meta, url) in enumerate(zip(metas, vod_urls)):
        lines.append(f"{i + 1}. {meta['title']}")
        lines.append(f"   {url}")
    return "\n".join(lines)


def choose_multi_vod_mode(metas: list[dict], vod_urls: list[str]) -> str:
    """Ask whether to upload a bracket's several VODs separately or joined"""
    click.echo(f"\nThis bracket has {len(vod_urls)} VODs:")
    for i, (meta, url) in enumerate(zip(metas, vod_urls)):
        click.echo(f"  {i + 1}. {meta['title']}")
        click.echo(f"     {url}")
    return click.prompt(
        "Upload as separate videos or concatenate into one?",
        type=click.Choice(["separate", "serial", "concatenate"]),
        default="concatenate",
    )


def run_serial_in_background(cmds: list[str]) -> None:
    """Run shell commands one after another in a detached job, logging to a file.

    A failed command doesn't stop the ones after it.
    """
    log_dir = os.path.expanduser("~/.local/state/vodbackup")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, f"{datetime.now():%Y%m%d-%H%M%S}-serial.log")
    script = "\n".join(
        f"echo {shlex.quote(f'executing: {cmd}')}\n{cmd} || echo 'FAILED (exit '$?')'"
        for cmd in cmds
    )
    with open(log_path, "w") as log:
        proc = subprocess.Popen(
            ["sh", "-c", script],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    click.echo(f"Uploading {len(cmds)} VODs one at a time in the background (pid {proc.pid}). Follow with:")
    click.echo(f"  tail -f {log_path}")


def concat_bracket_vods(
    full_bracket: Bracket,
    metas: list[dict],
    vod_urls: list[str],
    execute: bool,
    nocleanup: bool,
    dry_run: bool = False,
) -> str | None:
    """Download and concatenate an ordered list of a bracket's VODs; return the output path.

    Without execute, nothing is downloaded: with dry_run the commands are printed
    and the would-be output path is returned, otherwise None is returned.
    """
    if len(vod_urls) < 2:
        raise click.ClickException(f"Need at least 2 VODs to concatenate, found {len(vod_urls)}")

    title = full_bracket.get("title", "").replace("'", "")

    if execute:
        non_twitch = [url for url in vod_urls if not is_twitch_url(url)]
        if non_twitch:
            raise click.ClickException(
                "All VODs must be Twitch VODs to concatenate, but these are not:\n  "
                + "\n  ".join(non_twitch)
            )

    sanitized_title = "".join(
        c for c in title if c.isalnum() or c in " -_.$@[]"
    ).strip()
    concat_filename = f"{sanitized_title[:80]}_concat.mp4"

    concat_path = os.path.abspath(concat_filename)

    if not execute:
        if not dry_run:
            click.echo(f"\nWould download and concatenate to: {concat_filename}")
            click.echo("Run with --execute to proceed.")
            return None
        click.echo("\nWould run:")
        for i, url in enumerate(vod_urls):
            click.echo(f"  uvx --no-cache yt-dlp --print after_move:filepath '{url}'   # -> <vod{i + 1}>")
        inputs = " ".join(f"<vod{i + 1}>" for i in range(len(vod_urls)))
        click.echo(f"  ffmpeg -f concat -safe 0 -i <list of {inputs}> -c copy '{concat_path}'")
        if not nocleanup:
            click.echo(f"  rm {inputs}")
        return concat_path

    files = []
    for i, url in enumerate(vod_urls):
        click.echo(f"\nDownloading VOD {i + 1}/{len(vod_urls)}...")
        files.append(download_vod(url))
        click.echo(f"Downloaded: {files[-1]}")

    click.echo(f"\nConcatenating to {concat_filename}...")
    ffmpeg_concat(files, concat_filename)
    click.echo(f"Concatenated: {concat_filename}")

    if not nocleanup:
        for f in files:
            try:
                os.remove(f)
            except Exception as e:
                click.echo(f"Warning: could not delete {f}: {e}", err=True)
    return concat_path


@cli.command()
@click.option("--bracket", help="URL or slug of the bracket")
@click.option("--latest", is_flag=True, help="Choose the most recent bracket")
@click.option("--execute", is_flag=True, help="Execute the download, concat, and upload")
@click.option("--concatenate", is_flag=True, help="Concatenate all of the bracket's VODs (2 or more) before uploading")
@click.option("--nocleanup", is_flag=True, default=False, help="Keep video files around after upload")
@click.option("--dry-run", is_flag=True, help="Print the commands --execute would run, without running them")
def sets(bracket, latest, execute, concatenate, nocleanup, dry_run):
    """Show kevbot's sets with win/loss format"""
    if concatenate:
        if bracket:
            full_bracket = find_bracket_by_url(bracket)
        else:
            full_bracket = choose_bracket(latest=latest)

        title = full_bracket.get("title", "").replace("'", "")
        bracket_url = full_bracket.get("BracketUrl", "")
        metas, vod_urls = order_bracket_vods(full_bracket)
        concat_path = concat_bracket_vods(
            full_bracket,
            metas,
            vod_urls,
            execute=execute and not dry_run,
            nocleanup=nocleanup,
            dry_run=dry_run,
        )
        if concat_path is None:
            return

        cleanup_arg = "" if nocleanup else "--cleanup"
        cmd = f"vodbackup.py {cleanup_arg} --title '{title}' --bracket-url '{bracket_url}' --description {shlex.quote(vod_description(metas, vod_urls))} '{concat_path}'"
        if dry_run:
            click.echo(f"\nWould upload: {cmd}")
            return
        click.echo(f"\nUploading: {cmd}")
        subprocess.run(cmd, shell=True, check=True)
        return

    if bracket:
        bracket_url = bracket
    else:
        bracket_url = choose_bracket(latest=latest)["BracketUrl"]

    if is_parry_url(bracket_url):
        print_and_copy_sets(get_parry_kevbot_sets(bracket_url, load_char_lookup()))
        return

    # If it's a URL, convert to slug
    slug = url2slug(bracket_url) if bracket_url.startswith("http") else bracket_url

    # First get phase and phase group IDs
    structure_query = """
        query EventStructure($slug: String!) {
            event(slug: $slug) {
                name
                phases {
                    id
                    name
                    phaseGroups {
                        nodes {
                            id
                            displayIdentifier
                        }
                    }
                }
            }
        }
    """

    # Query for sets from a specific phase
    phase_sets_query = """
        query GetPhaseSets($phaseId: ID!, $perPage: Int!, $page: Int!) {
            phase(id: $phaseId) {
                sets(perPage: $perPage, page: $page) {
                    pageInfo {
                        totalPages
                    }
                    nodes {
                        id
                        round
                        fullRoundText
                        winnerId
                        displayScore
                        completedAt
                        slots {
                            entrant {
                                id
                                name
                                participants {
                                    gamerTag
                                    user {
                                        id
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    """

    # Query for sets from a specific phase group
    phase_group_sets_query = """
        query GetPhaseGroupSets($phaseGroupId: ID!, $perPage: Int!, $page: Int!) {
            phaseGroup(id: $phaseGroupId) {
                sets(perPage: $perPage, page: $page) {
                    pageInfo {
                        totalPages
                    }
                    nodes {
                        id
                        round
                        fullRoundText
                        winnerId
                        displayScore
                        completedAt
                        slots {
                            entrant {
                                id
                                name
                                participants {
                                    gamerTag
                                    user {
                                        id
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    """

    headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}

    # Get event structure
    response = requests.post(
        "https://api.start.gg/gql/alpha",
        json={"query": structure_query, "variables": {"slug": slug}},
        headers=headers,
    )

    if response.status_code != 200:
        click.echo(f"Error: {response.status_code}", err=True)
        click.echo(response.text, err=True)
        raise click.Abort()

    data = response.json()
    if "errors" in data:
        click.echo("GraphQL Errors:", err=True)
        for error in data["errors"]:
            click.echo(error["message"], err=True)
        raise click.Abort()

    event = data["data"]["event"]
    if not event["phases"]:
        click.echo("No phases found for this event.")
        return

    # Collect all sets (deduplicate by set ID)
    all_sets_dict = {}
    per_page = 50  # Lower to avoid complexity issues

    # Fetch sets from each phase and phase group with pagination
    for phase in event["phases"]:
        # Fetch phase sets if no phase groups (e.g., single elimination brackets)
        if not phase["phaseGroups"]["nodes"]:
            click.echo(f"Fetching sets from phase {phase['name']}...", err=True)
            page = 1
            while True:
                response = requests.post(
                    "https://api.start.gg/gql/alpha",
                    json={
                        "query": phase_sets_query,
                        "variables": {
                            "phaseId": phase["id"],
                            "perPage": per_page,
                            "page": page,
                        },
                    },
                    headers=headers,
                )

                if response.status_code != 200:
                    break

                data = response.json()
                if "errors" in data:
                    break

                if not data["data"]["phase"]:
                    break

                phase_sets = data["data"]["phase"]["sets"]["nodes"]
                if not phase_sets:
                    break

                click.echo(f"  Page {page}: {len(phase_sets)} sets", err=True)

                # Add sets and check for kevbot
                for s in phase_sets:
                    all_sets_dict[s["id"]] = s

                # Stop if we got less than a full page
                if len(phase_sets) < per_page:
                    break

                page += 1

        # Fetch from each phase group
        for phase_group in phase["phaseGroups"]["nodes"]:
            click.echo(
                f"Fetching sets from {phase['name']} - Pool {phase_group['displayIdentifier']}...",
                err=True,
            )
            page = 1
            while True:
                response = requests.post(
                    "https://api.start.gg/gql/alpha",
                    json={
                        "query": phase_group_sets_query,
                        "variables": {
                            "phaseGroupId": phase_group["id"],
                            "perPage": per_page,
                            "page": page,
                        },
                    },
                    headers=headers,
                )

                if response.status_code != 200:
                    break

                data = response.json()
                if "errors" in data:
                    break

                if not data["data"]["phaseGroup"]:
                    break

                pg_sets = data["data"]["phaseGroup"]["sets"]["nodes"]
                if not pg_sets:
                    break

                click.echo(f"  Page {page}: {len(pg_sets)} sets", err=True)

                # Add sets
                for s in pg_sets:
                    all_sets_dict[s["id"]] = s

                # Stop if we got less than a full page
                if len(pg_sets) < per_page:
                    break

                page += 1

    all_sets = list(all_sets_dict.values())
    click.echo(f"Total sets processed: {len(all_sets)}", err=True)

    char_lookup = load_char_lookup()

    # Filter for kevbot sets
    kevbot_sets = []
    for s in all_sets:
        if s["slots"][0]["entrant"] and s["slots"][1]["entrant"]:
            # Check if kevbot is in the set
            kevbot_slot = None
            opponent_slot = None

            for i, slot in enumerate(s["slots"]):
                if slot["entrant"] and slot["entrant"]["participants"]:
                    for participant in slot["entrant"]["participants"]:
                        if participant and (
                            "kevbot" in participant.get("gamerTag", "").lower()
                            or (
                                participant.get("user")
                                and participant.get("user", {}).get("id")
                                == KEVBOT_SGG_ID
                            )
                        ):
                            kevbot_slot = i
                            opponent_slot = 1 - i
                            break
                if kevbot_slot is not None:
                    break

            if kevbot_slot is not None:
                opponent_name = s["slots"][opponent_slot]["entrant"]["name"].split(
                    " | "
                )[-1]
                # Look up character from historical data
                char = char_lookup.get(opponent_name.lower())
                if char:
                    opponent_name = f"{opponent_name} {char}"

                round_text = abbreviate_round(s["fullRoundText"] or f"Round {s['round']}")

                # Determine win/loss and format score
                if s["winnerId"] and s["displayScore"]:
                    kevbot_won = (
                        s["winnerId"] == s["slots"][kevbot_slot]["entrant"]["id"]
                    )

                    # Parse the actual score from displayScore
                    score_text = s["displayScore"]

                    # displayScore format is "PlayerName score - PlayerName score"
                    # Split on " - " and take the trailing number from each half
                    # so numbers in player names/sponsors don't get picked up as scores
                    parts = re.split(r"\s+-\s+", score_text, maxsplit=1)
                    if len(parts) == 2:
                        m1 = re.search(r"(\d+)\s*$", parts[0])
                        m2 = re.search(r"(\d+)\s*$", parts[1])
                        score1 = m1.group(1) if m1 else None
                        score2 = m2.group(1) if m2 else None
                    else:
                        score1, score2 = None, None

                    if score1 and score2:
                        # Determine which score is kevbot's based on slot position
                        if kevbot_slot == 0:
                            kevbot_score = score1
                            opponent_score = score2
                        else:
                            kevbot_score = score2
                            opponent_score = score1
                        formatted_score = f"{kevbot_score}-{opponent_score}"
                    else:
                        # Show the raw score if we can't parse it
                        formatted_score = f"[{score_text}]"

                    status = ""
                else:
                    status = ""
                    formatted_score = "?-?"

                kevbot_sets.append(
                    {
                        "opponent": opponent_name,
                        "status": status,
                        "score": formatted_score,
                        "round": round_text,
                        "round_num": s["round"],
                        "completedAt": s.get("completedAt", 0) or 0,
                    }
                )

    print_and_copy_sets(kevbot_sets)


@cli.command()
@click.option("--bracket", help="URL or slug of the bracket")
@click.option("--latest", is_flag=True, help="Choose the most recent bracket")
@click.option(
    "--num", default=512, help="Number of seeds to fetch (default: 512, max: 512)"
)
def entrants(bracket, latest, num):
    if num > 512:
        click.echo("Error: --num cannot exceed 512", err=True)
        raise click.Abort()
    """Get entrants for a bracket"""
    if bracket and is_parry_url(bracket):
        name, parry_entrants = get_parry_entrants(bracket)
        click.echo(f"\nEvent: {name}")
        click.echo(f"Tournament: {bracket}")
        click.echo(f"Total Entrants: {len(parry_entrants)}")
        click.echo("\nSeeds (ordered by seed number):")
        for e in sorted(parry_entrants, key=lambda e: (e["seed"] == 0, e["seed"])):
            click.echo(f"{e['seed']:03d} - {e['name']}")
        return
    if bracket:
        # If it's a URL, convert to slug
        if bracket.startswith("http"):
            slug = url2slug(bracket)
        else:
            slug = bracket
    else:
        chosen = choose_bracket(latest=latest)
        slug = url2slug(chosen["BracketUrl"])

    event = get_entrants(slug, num)
    click.echo(f"\nEvent: {event['name']}")

    # Get seeds from the first phase
    if event["phases"] and event["phases"][0]["seeds"]["nodes"]:
        seeds = event["phases"][0]["seeds"]["nodes"]
        click.echo(f"Tournament: https://start.gg/{slug}")
        click.echo(f"Total Seeds: {len(seeds)}")
        click.echo("\nSeeds (ordered by seed number):")
        # Sort by seed number
        sorted_seeds = sorted(seeds, key=lambda x: x["seedNum"])
        for seed in sorted_seeds:
            name = seed["entrant"]["name"]
            # Split name on | and take the right part if it exists, otherwise keep full name
            name = name.split(" | ")[-1]
            click.echo(f"{seed['seedNum']:03d} - {name}")
    elif event.get("entrants") and event["entrants"]["nodes"]:
        entrants_list = event["entrants"]["nodes"]
        click.echo(f"Tournament: https://start.gg/{slug}")
        click.echo(f"Total Entrants: {len(entrants_list)}")
        click.echo("\nEntrants (seeds not available):")
        for entrant in entrants_list:
            name = entrant["name"].split(" | ")[-1]
            click.echo(name)
    else:
        click.echo("No seeds or entrants found for this event.")


if __name__ == "__main__":
    cli()
