"""Daily map shuffle: pick new rotation maps from the map aliases.

Pure logic only (no Discord or RCON) so it can be unit tested.
The polling cog applies the plan to a server.
"""
import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from bot.utils.aliases import MAP_NAME_REGEX

DEFAULT_MAP_COUNT = 6
DEFAULT_GAME_MODE = "PUSH"


@dataclass
class ShufflePlan:
    picks: List[Tuple[str, str]]  # (alias, map_id) chosen for the new rotation
    to_add: List[str]  # map_ids to AddMapRotation (picks not already in the rotation)
    to_remove: List[Tuple[str, str]]  # (map_id, game_mode) to RemoveMapRotation
    warnings: List[str] = field(default_factory=list)


def eligible_maps(pool: Dict[str, str], exclude: Iterable[str] = ()) -> Dict[str, str]:
    """Workshop maps (UGC ids) from the alias pool, as map_id -> alias.

    Skips excluded aliases (case-insensitive) and anything that isn't a UGC map id,
    and keeps one alias per map when several aliases point at the same map.
    """
    excluded = {e.casefold() for e in exclude}
    maps = {}
    for alias in sorted(pool):
        map_id = str(pool[alias])
        if alias.casefold() in excluded or not re.fullmatch(MAP_NAME_REGEX, map_id):
            continue
        maps.setdefault(map_id, alias)
    return maps


def plan_shuffle(
    current: List[Tuple[str, str]],
    pool: Dict[str, str],
    count: int = DEFAULT_MAP_COUNT,
    game_mode: str = DEFAULT_GAME_MODE,
    exclude: Iterable[str] = (),
    avoid_repeats: bool = True,
    rng: Optional[random.Random] = None,
) -> ShufflePlan:
    """Work out the new rotation and the RCON changes needed to get there.

    current: the server's rotation as (map_id, game_mode) pairs, from MapList.
    Every current entry that isn't one of the picks in game_mode is removed,
    including stock maps and maps in other modes.
    """
    rng = rng or random.Random()
    mode = game_mode.upper()
    candidates = eligible_maps(pool, exclude)
    ids = sorted(candidates)
    current_ids = {map_id for map_id, _ in current}
    warnings = []

    if not ids:
        return ShufflePlan([], [], [], ["No workshop maps (UGC…) found in the map aliases; rotation left unchanged."])

    if len(ids) <= count:
        if len(ids) < count:
            warnings.append(f"Only {len(ids)} eligible maps in the aliases; using all of them instead of {count}.")
        picked = list(ids)
        rng.shuffle(picked)
    elif avoid_repeats:
        fresh = [m for m in ids if m not in current_ids]
        if len(fresh) >= count:
            picked = rng.sample(fresh, count)
        else:
            repeats = rng.sample([m for m in ids if m in current_ids], count - len(fresh))
            picked = fresh + repeats
            warnings.append(
                f"Not enough maps outside the current rotation; kept {len(repeats)} from today."
            )
    else:
        picked = rng.sample(ids, count)

    current_keys = {(map_id, m.upper()) for map_id, m in current}
    wanted_keys = {(map_id, mode) for map_id in picked}
    to_add = [m for m in picked if (m, mode) not in current_keys]
    to_remove = []
    for map_id, m in current:
        entry = (map_id, m)
        if (map_id, m.upper()) not in wanted_keys and entry not in to_remove:
            to_remove.append(entry)

    picks = [(candidates[m], m) for m in picked]
    return ShufflePlan(picks, to_add, to_remove, warnings)


def parse_shuffle_time(value: str) -> Tuple[int, int]:
    """'HH:MM' (24-hour, UTC) -> (hour, minute). Raises ValueError if invalid."""
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value).strip())
    if not match:
        raise ValueError(f"shuffle_time must be HH:MM (24-hour, UTC), got {value!r}")
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        raise ValueError(f"shuffle_time must be HH:MM (24-hour, UTC), got {value!r}")
    return hour, minute


def next_run_delay(shuffle_time: str, now: Optional[datetime] = None) -> float:
    """Seconds from now until the next shuffle_time (UTC). Always > 0:
    if it is exactly shuffle_time now, the next run is tomorrow."""
    hour, minute = parse_shuffle_time(shuffle_time)
    now = now or datetime.now(timezone.utc)
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def mapshuffle_settings(poll_config: dict) -> dict:
    """Job settings from polling.json with defaults applied; validates shuffle_time."""
    parse_shuffle_time(poll_config.get("shuffle_time", ""))
    return {
        "shuffle_time": poll_config["shuffle_time"],
        "count": int(poll_config.get("map_count", DEFAULT_MAP_COUNT)),
        "game_mode": str(poll_config.get("game_mode", DEFAULT_GAME_MODE)),
        "exclude": list(poll_config.get("exclude_aliases", [])),
        "avoid_repeats": bool(poll_config.get("avoid_repeats", True)),
        "dry_run": bool(poll_config.get("dry_run", False)),
        "channel": poll_config.get("polling_channel"),
    }
