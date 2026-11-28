# Daily Map Shuffle: Plan for v0.10.0

Status: **implemented in v0.10.0** (2026-11-28) and tested on a live server by the maintainer before release.

## Goal

Once a day, on selected servers:
1. Read the server's current map rotation (`MapList`).
2. Remove every map in it.
3. Add 6 maps picked at random from the map aliases in `aliases.json`.

## What already exists

| Need | Already in the bot |
|---|---|
| Read the rotation | RCON `MapList` returns `[{"MapId": "UGC123", "GameMode": "PUSH"}, …]` (used by `;maplist`, `cogs/pavlov.py`) |
| Change the rotation | RCON `AddMapRotation <map> <mode>` / `RemoveMapRotation <map> <mode>` (used by `;addmap` / `;removemap`, `cogs/pavlov_mod.py`) |
| Map pool | `aliases.get_maps()` → `{"alias": "UGC…"}` (`utils/aliases.py`) |
| Background jobs | `cogs/polling.py`: one asyncio task per (job, server) from `polling.json`, started in `cog_load`, reporting to a Discord channel |
| RCON without a command | `exec_server_command(None, server, cmd)` (what polling already uses) |

## Design

### 1. Configuration: a new job type in `polling.json`

A new `"type": "mapshuffle"` sits alongside `player` and `autobalance`. It reuses the same loader, task start-up and channel reporting, and operators already know the file.

```json
"dailymaps": {
    "type": "mapshuffle",
    "servers": ["push1", "push2"],
    "shuffle_time": "05:00",
    "map_count": 6,
    "polling_channel": 721148700868608142,
    "exclude_aliases": ["quest_items"],
    "avoid_repeats": true,
    "dry_run": false
}
```

- `shuffle_time`: time of day in **UTC** (HH:MM). A fixed time is better than "every 24 hours", which drifts and resets every time the bot restarts.
- `game_mode`: optional, defaults to `PUSH`. Aliases carry no mode, and `AddMapRotation` needs one.
- `map_count`: defaults to 6.
- `exclude_aliases`: aliases never picked. Aliases whose value isn't a workshop map (`UGC…`) are always skipped.
- `avoid_repeats`: don't pick a map that is in today's rotation, unless there aren't enough other maps.
- `dry_run`: log and post what would change, without changing anything. Matches `autobalance_testing`.

### 2. The selection logic is a pure function

`bot/utils/mapshuffle.py`:

```python
def plan_shuffle(current: list[tuple[str, str]],   # [(map_id, mode)] from MapList
                 pool: dict[str, str],              # alias -> map_id
                 count: int, mode: str,
                 exclude: set[str], avoid_repeats: bool,
                 rng: random.Random) -> ShufflePlan:  # .to_add, .to_remove, .warnings
```

It has no Discord or RCON dependency, so it can be unit-tested with a seeded `random.Random`.

Rules:
- Pool = aliases whose value matches `MAP_NAME_REGEX` (`UGC…`), minus `exclude_aliases`, de-duplicated by map id, because two aliases can point at the same map.
- If the pool has fewer than `count` maps, pick all of them and add a warning.
- With `avoid_repeats`, prefer maps not in the current rotation, and top up from current maps only if needed.
- `to_remove` = current entries **not** in the new picks. `to_add` = picks not already present. Maps that stay are left alone.

### 3. Applying it: add first, then remove

In `cogs/polling.py`, `mapshuffle_polling(...)`:
1. `MapList` → current rotation.
2. `plan_shuffle(...)`.
3. **`AddMapRotation` for each new map first, then `RemoveMapRotation` for each old one.** Removing first would empty the rotation for a moment. If the bot crashes or the server rejects a command partway through, the server could be left with no maps.
4. Pause briefly between commands (`RCON_COMMAND_PAUSE`, 100 ms, as `;matchsetup` does).
5. `MapList` again, to confirm the result matches the plan.
6. Post a summary embed to `polling_channel`: new maps (alias plus mod.io name through `get_map_alias`), removed maps, and any warnings or RCON failures.

Failure handling: if any add fails, **don't remove anything**, so the server keeps a working rotation. Post the error instead. Remove failures are reported but not retried.

### 4. Scheduling

The existing `new_poll` loop sleeps for a fixed interval. For `mapshuffle`, sleep until the next `shuffle_time` instead:
- Compute seconds until the next HH:MM in UTC, then sleep.
- Recompute after each run, so a slow run or a clock change doesn't cause drift.
- If the bot is offline at `shuffle_time`, that day is skipped. There is no catch-up run on start-up, which avoids surprise shuffles when the bot restarts.

`discord.ext.tasks.loop(time=…)` could do the scheduling, but polling jobs are created dynamically from `polling.json`. Using the same hand-written task as the other job types keeps one pattern.

### 5. Manual command for testing and one-off use

`;shufflemaps <job> [server] [dry]` (moderator or above):
- Runs one shuffle now, using a job's settings.
- Without a server it uses `default_server` from config.json; `all` runs on every server in the job. The server must be one of the job's servers.
- `dry` shows the plan without changing anything.

It reuses the same function as the scheduled run. The name avoids clashing with the existing `;rotatemap` / `;next`, which skips to the next map.

## Things to check on a test server before building

These are Pavlov RCON behaviours the code depends on. None of them is visible from the bot's code.
1. Does `RemoveMapRotation` on the **currently playing** map succeed? Does it end the match? (Expected: rotation only, the match carries on.)
2. Do rotation changes **persist across a Pavlov server restart**? If they don't, a restart reverts to Game.ini until the next shuffle. That may be acceptable, but it should be documented.
3. Does `AddMapRotation` accept a map the server hasn't downloaded yet, and download it when it comes up?
4. Does the server reject an empty rotation, or anything else, that would change the "add first" assumption?
5. Exact `MapList` output for a stock (non-UGC) map. This decides whether stock maps in the current rotation are removed too. The plan says yes: "deletes all maps".

## Files touched

| File | Change |
|---|---|
| `bot/utils/mapshuffle.py` | new: `plan_shuffle`, `next_run_delay` |
| `bot/cogs/polling.py` | `mapshuffle` type: schedule, apply, report; `;shufflemaps` command (next to the job it runs) |
| `Examples/polling.json.default` | example `mapshuffle` job |
| `tests/test_mapshuffle.py` | new: first unit tests in the repo (pytest as a dev dependency) |
| README, CHANGELOG, `bot/__init__.py` | docs and version 0.10.0 |

## Testing

1. **Unit tests** (`pipenv run pytest`) for `plan_shuffle`:
   - normal pick;
   - pool smaller than `count`;
   - duplicate map ids;
   - non-UGC aliases skipped;
   - `exclude_aliases`;
   - `avoid_repeats`, including a pool so small that repeats are unavoidable;
   - overlap between today's and tomorrow's maps, where nothing is removed and re-added;
   - a seeded run that gives the same result every time.

   Unit tests for `next_run_delay`: before and after the time of day, and exactly at it.
2. **Offline:** the apply step against a fake RCON object. Check the order (all adds before any removes) and that nothing is removed after a failed add.
3. **Live, on a test server:** answer the questions above, then run `;shufflemaps <job> <server> dry`, then a real `;shufflemaps`, then a scheduled run with `shuffle_time` set a few minutes ahead.

## Decisions (2026-11-28)

1. **Game mode:** all maps use PUSH, so `game_mode` defaults to `PUSH` and can be left out of the job.
2. **Time zone:** `shuffle_time` is UTC.
3. **Stock maps:** every map in the rotation is removed, workshop and stock alike.
4. **Avoid repeats:** on by default (`avoid_repeats` defaults to true).
5. **Version:** 0.10.0.
