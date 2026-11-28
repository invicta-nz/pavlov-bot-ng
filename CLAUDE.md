# CLAUDE.md


This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.



Done: the migration from discord.py 1.7.3 to discord.py 2.x / Discord API v10, with all dependencies updated, shipped in v0.9.0 (see `docs/MIGRATION_PLAN.md`).
Keep the existing behaviour of commands unless I say otherwise.
Work on one feature at a time.
Never put tokens in code. Read them from the environment.


## What this is

A Discord bot (discord.py) that controls Pavlov VR dedicated servers over RCON, using the `async-pavlov` library's `PavlovRCON`. Commands are prefix-based (default `;`); there are no slash commands.

## Commands

```bash
pipenv --python 3.12 sync         # install exactly what Pipfile.lock pins
pipenv run python run.py          # run the bot; must be run from the repo root (font path is relative)
pipenv install --dev && pipenv run pytest   # unit tests (tests/); run a single one with -k <name>
```

Tests cover the map shuffle (`bot/utils/mapshuffle.py`, and the apply step against a fake RCON server) and the permission checks / `;ban all` (fake users, servers and RCON). `tests/conftest.py` runs them from a temp directory because importing the `bot` package creates config files in the working directory. Everything else still needs a live check against a Discord token and a real Pavlov RCON server. There is no linter config or CI.

**Versions:** Python 3.12, `discord-py==2.7.1` (pinned exactly; API v10). Cogs use the 2.x async API: `async def setup(bot)` / `await bot.add_cog(...)`, and one-time startup work belongs in `PavlovBot.setup_hook` or a cog's `cog_load`, never `on_ready` (it fires again on every reconnect). There are no buttons or dropdowns (removed in 0.8.0); if you add any, use `discord.ui` with an `interaction_check` that verifies the clicking user. Outbound HTTP goes through the shared `bot.aiohttp` session (10 s timeout), never `subprocess`/`curl`.

## Runtime config (JSON files in the working directory)

Each `bot/utils/*` loader reads its file from the current working directory and creates an empty default if it's missing. All of these files are gitignored; templates live in `Examples/*.json.default`.

- `config.json`: `prefix`, `token`, `default_server`, plus the mod.io keys `apiPATH`, `apiKEY` and `pav_push_URL` (master-server list for `;pushservers`). The env vars `DISCORD_TOKEN` and `MODIO_API_KEY` override `token` and `apiKEY`; `pipenv run` loads them from a gitignored `.env`. Never put secrets in code.
- `servers.json`: server name → `{ip, port, password, admins: [discord user ids]}`. Lookups are case-insensitive.
- `aliases.json`: map, player and team aliases.
- `commands.json`: shell commands that `;command` runs on the host.
- `polling.json`: background jobs: player-count alerts, autobalance, and the daily map shuffle (`mapshuffle`, scheduled in UTC).


## Architecture

- `run.py` → `bot.run()` in `bot/__init__.py`, which builds an `AutoShardedBot`. It loads every `bot/cogs/*.py` as an extension; a cog that fails to load is only logged, so the bot keeps running without it. New cogs follow `bot/cogs/cog.template`.
- `bot/utils/__init__.py` creates module-level singletons (`config`, `servers`, `aliases`, `polling`) when it is imported. Cogs import these directly, so the JSON files are read once at startup and edits need a restart.
- **RCON:** every server call goes through `exec_server_command(ctx, server_name, command)` in `bot/utils/pavlov.py`. It caches one `PavlovRCON` connection per server on `ctx.pavlov` for the duration of a command. It also accepts `None` or a `PavlovRCON` in place of `ctx`, which is how the polling loops call it.
- **Permissions** (`bot/utils/pavlov.py`) form a hierarchy: admin ⊃ moderator ⊃ captain. Admins are the Discord user IDs in `servers.json`. Mods and captains are Discord roles named `Mod-<server>` / `Captain-<server>`, and `Mod-bot` / `Captain-bot` grant that level on every server. Cogs are split by permission level: `pavlov.py` (everyone), `pavlov_captain.py`, `pavlov_mod.py`, `pavlov_admin.py`.
- **`ctx.batch_exec`:** `before_invoke` resets it to False. `;batch` and `;repeat` (and `;anyoneplaying`) set it before re-invoking other commands, and commands then return their result instead of sending an embed. New commands must check it the way the existing ones do.
- **Errors:** `on_command_error` in `bot/__init__.py` turns `ServerNotFoundError`, `AliasNotFoundError` and connection errors into user-facing embeds. Raise those from utils rather than handling them in each command.
- **Players and maps:** `SteamPlayer.convert` is a discord.py argument converter that resolves player aliases. IDs that aren't aliases need a `q-` prefix. Map names and images come from the mod.io API (Pavlov game id 3959) in `Pavlov.get_map_alias`, through `bot.aiohttp`, cached for 24 h.
- Every command invocation is appended to `user_action_log.txt` in the working directory.

## Repo conventions

- `master` is the only branch and is expected to stay stable, because the README tells server operators to `git pull` it straight into production.
- When the user asks Claude to remember something about this project, record it in this file.
