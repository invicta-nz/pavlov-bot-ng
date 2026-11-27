# CLAUDE.md


This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.



Goal: migrate from discord-py 1.7.3 to discord.py 2.x and Discord API v10 and update all dependencies
Keep the existing behaviour of commands unless I say otherwise.
Work on one feature at a time.
Never put tokens in code. Read them from the environment.


## What this is

A Discord bot (discord.py) that controls Pavlov VR dedicated servers over RCON, using the `async-pavlov` library's `PavlovRCON`. Commands are prefix-based (default `;`); there are no slash commands.

## Commands

```bash
pipenv install                    # install deps (pipenv sync to match Pipfile.lock exactly)
pipenv run python3 run.py         # run the bot; must be run from the repo root
python3 -m py_compile bot/cogs/*.py bot/utils/*.py   # quick syntax check
```

There is no test suite, linter config or CI. The only way to verify behaviour is to run the bot against a Discord token and a real Pavlov RCON server.

**Dependency pins matter:** `discord-py==1.7.3` and `discord-components` 2.1.2 (installed from a GitHub archive) are pinned on purpose. That code uses the 1.x API (sync `load_extension`, `def setup(bot)`, `bot.add_cog`) and discord-components buttons/selects. Upgrading to discord.py 2.x breaks the whole bot. The README targets Python 3.8.

## Runtime config (JSON files in the working directory)

Each `bot/utils/*` loader reads its file from the current working directory and creates an empty default if it's missing. All of these files are gitignored; templates live in `Examples/*.json.default`.

- `config.json`: `prefix`, `token`, `default_server`, plus the mod.io keys `apiPATH`, `apiKEY` and `pav_push_URL` (master-server list for `;pushserver`). The mod.io keys aren't in the example file yet.
- `servers.json`: server name → `{ip, port, password, admins: [discord user ids]}`. Lookups are case-insensitive.
- `aliases.json`: map, player and team aliases.
- `commands.json`: shell commands that `;command` runs on the host.
- `polling.json`: background polling and autobalance jobs.
- `lists.json`: dropdown contents for the `;menu`/`;gamesetup` button UIs.

`Config.store()` writes back only `prefix` and `token`, so calling it drops every other key.

## Architecture

- `run.py` → `bot.run()` in `bot/__init__.py`, which builds an `AutoShardedBot`. It loads every `bot/cogs/*.py` as an extension; a cog that fails to load is only logged, so the bot keeps running without it. New cogs follow `bot/cogs/cog.template`.
- `bot/utils/__init__.py` creates module-level singletons (`config`, `servers`, `aliases`, `polling`, `lists`) when it is imported. Cogs import these directly, so the JSON files are read once at startup and edits need a restart.
- **RCON:** every server call goes through `exec_server_command(ctx, server_name, command)` in `bot/utils/pavlov.py`. It caches one `PavlovRCON` connection per server on `ctx.pavlov` for the duration of a command. It also accepts `None` or a `PavlovRCON` in place of `ctx`, which is how the polling loops call it.
- **Permissions** (`bot/utils/pavlov.py`) form a hierarchy: admin ⊃ moderator ⊃ captain. Admins are the Discord user IDs in `servers.json`. Mods and captains are Discord roles named `Mod-<server>` / `Captain-<server>`, and `Mod-bot` / `Captain-bot` grant that level on every server. Cogs are split by permission level: `pavlov.py` (everyone), `pavlov_captain.py`, `pavlov_mod.py`, `pavlov_admin.py`.
- **`ctx.batch_exec` / `ctx.interaction_exec`:** `before_invoke` resets both to False. Commands are re-invoked internally by `;batch`/`;repeat` and by the button menus (`bot/utils/interactions.py`, `teams.py`). These flags make commands return data or stay quiet instead of sending embeds, so new commands must check them the way the existing ones do.
- **Errors:** `on_command_error` in `bot/__init__.py` turns `ServerNotFoundError`, `AliasNotFoundError` and connection errors into user-facing embeds. Raise those from utils rather than handling them in each command.
- **Players and maps:** `SteamPlayer.convert` is a discord.py argument converter that resolves player aliases. IDs that aren't aliases need a `q-` prefix. Map names and images come from the mod.io API (Pavlov game id 3959) in `Pavlov.get_map_alias`, which shells out to `curl`.
- Every command invocation is appended to `user_action_log.txt` in the working directory.

## Repo conventions

- `master` is the only branch and is expected to stay stable, because the README tells server operators to `git pull` it straight into production.
- When the user asks Claude to remember something about this project, record it in this file.
