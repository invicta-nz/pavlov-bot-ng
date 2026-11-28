# Discord Library Migration Plan

Review date: 2026-11-28 · Bot version: 0.7.3 (`bot/__init__.py:20`) · No code was changed for this review.

**Status (2026-11-28):** Phases 0–1 shipped as v0.8.0; Phases 2–4 done as v0.9.0 (Python 3.12, discord.py 2.7.1). Phase 5 (slash commands) is optional and not started.

**Decision (2026-11-28):** the buttons and dropdowns are rarely used, so they are **removed instead of ported**. That takes the largest and riskiest part out of the migration, and the security issue in the current menus goes with it.

## 1. Current stack

| Component | Locked version (`Pipfile.lock`) | Status |
|---|---|---|
| **discord.py** | **1.7.3** (May 2021) | End of life. 2.x has replaced it. Talks to **REST API v7** (`discord/http.py: BASE = 'https://discord.com/api/v7'`) and **gateway v6** (`get_bot_gateway(v=6)`). Discord marks both versions as deprecated. |
| **discord-components** | **2.1.2**, installed from a GitHub tarball | Abandoned third-party add-on that patches discord.py 1.7 internals to support buttons and selects. Works only with discord.py 1.7.x. **Removed by this plan.** |
| aiohttp | 3.7.4.post0 | Pulled in by discord.py 1.7.3. No wheels for Python 3.10+, and it doesn't build on 3.12. |
| pillow | 9.2.0 | No wheels for Python 3.12. |
| async-pavlov | 0.4.0 | RCON client, not Discord-related. Needs testing on a newer Python. |
| Python | README says 3.8 | 3.8 reached end of life in Oct 2024 and 3.9 in Oct 2025. The dev machine has 3.12.3, which can't install the current lock file. |

The bot uses prefix commands only (`commands.AutoShardedBot`, `command_prefix=get_prefix`) and has no slash commands. The discord.py and discord-components claims above were checked against the source tarballs of those exact versions.

## 2. Findings ranked by risk

"Today" means it affects the running bot now. "At migration" means it only matters once the library is upgraded. Findings marked **[removed]** go away with the buttons and dropdowns in Phase 1.

### Critical

**C1. discord.py 1.7.3 runs on deprecated Discord API versions (REST v7 / gateway v6).** *Today.*
- Where: the whole bot (`Pipfile`, `bot/__init__.py:32`).
- Impact: if Discord decommissions v6/v7, the bot can't connect at all. The code can't do anything about that. 1.7.3 will never get fixes for API changes, new payload fields or security issues.
- Before scheduling, check the current status of these versions on Discord's API versioning page.

**C2. discord-components 2.1.2 patches library internals and makes raw HTTP calls.** **[removed]**
- What it does:
  - Replaces `Messageable.send`, `fetch_message`, `HTTPClient.send_message` / `send_files` and `Message.edit`.
  - Sends its own raw `Route` requests to the interaction callback and webhook endpoints.
  - Reads `INTERACTION_CREATE` straight off the websocket through `on_socket_response`.
- Why it matters: this was the one thing blocking any discord.py upgrade. Deleting the button code lets the package be dropped, along with every patched internal.

**C3. The lock file can't be installed on any supported Python.** *Today.*
- Where: `Pipfile`, `Pipfile.lock`.
- Impact: a new install on a current distro (Ubuntu 24.04 ships Python 3.12) fails on aiohttp 3.7.4 and pillow 9.2.0. Existing installs run on an end-of-life Python with an old aiohttp that has known security advisories.

### High

**H1. Anyone in the channel can operate button menus with the permissions of the person who opened them.** **[removed]**
- `;gamesetup` never checks who clicks. `;menu` checks only the first dropdown. Every `components_manager.wait_for` call has no user filter.
- Callbacks run with the opener's `ctx` and stay live until the bot restarts, so any channel member could press Kick or Ban as an admin.
- This is a live security issue. If Phase 1 can't ship soon, a stop-gap is to disable `;menu` and `;gamesetup` (e.g. `hidden=True` plus an early `return`).

**H2. Blocking `curl` calls run inside the event loop.** *Today.*
- Where:
  - `pavlov.py:67-69` (`get_map_alias`, mod.io API).
  - `pavlov.py:487-489` (`;pushservers`, master server list).
- How it happens: synchronous `subprocess.Popen(..., shell=True).communicate()` called from async code, with no curl timeout.
- Impact:
  - A slow or hanging response stalls the whole bot. Discord heartbeats stop, the gateway drops the connection, and polling stops.
  - The mod.io API key appears in the process list.
  - `shell=True` builds the command from server-reported map labels.
- Related:
  - `self._map_aliases` is read (`pavlov.py:61`) but never written, so every `;anyoneplaying` / `;maps` call makes one mod.io request per server or map.
  - `bot.aiohttp` (`bot/__init__.py:41`) is created but never used.

**H3. Interactions miss Discord's 3-second acknowledgement window.** **[removed]**
- Button and dropdown callbacks made RCON calls before responding, so users saw "This interaction failed" whenever a server was slow. With no interactions left, this can't happen.

### Medium

**M1. Extension and cog loading uses the synchronous 1.x API.** *At migration.*
- Where:
  - `bot/__init__.py:92-101`: synchronous `load_extension`, called before `bot.run`.
  - `def setup(bot): bot.add_cog(...)` in all 9 cogs (`commands.py:31`, `help.py:78`, `pavlov.py:516`, `pavlov_admin.py:510`, `pavlov_captain.py:464`, `pavlov_mod.py:445`, `polling.py:230`, `teams.py:139`, `utility.py:74`) and in `cog.template:16`.
- Impact: in 2.x, `load_extension`, `add_cog` and `setup` are all async. The loader swallows exceptions (`:96-97`), so the bot starts with **no commands** and only logs errors.

**M2. The message content intent is never requested.** *At migration.*
- Where: `bot/__init__.py:30-31`. The code requests `Intents.default()` plus `messages = True`, and `messages` is already part of the default set.
- Impact: 2.x uses API v10, where `intents.message_content = True` must be set in code as well as enabled in the developer portal. Without it every prefix command silently stops responding.

**M3. `on_ready` does one-time setup.** *Today.*
- Where:
  - `polling.py:18-33` creates the polling tasks.
  - `bot/__init__.py:40-42` creates an aiohttp session and sets presence.
- Impact: `on_ready` fires again after every gateway reconnect. Each reconnect starts duplicate polling loops, so channels get duplicate player-count posts and duplicate autobalance kicks, and leaks another session.

**M4. The bot depends on prefix commands only.** *Today, as a strategic risk.*
- Where: all commands.
- Impact: prefix commands are fully supported in discord.py 2.x but need the privileged message content intent. An unverified bot in under 100 servers can simply turn that on, and each operator runs their own application. Slash commands are worthwhile later but not urgent (Phase 5).

### Low (mostly mechanical renames for 2.x)

| # | Pattern | Location | 2.x replacement |
|---|---|---|---|
| L1 | `User.avatar_url` | `cogs/utility.py:53` (the other use, in `utils/interactions.py`, goes in Phase 1) | `.display_avatar.url` |
| L2 | `ctx.trigger_typing()` | `bot/__init__.py:82` (runs on every command) | `await ctx.typing()` |
| L3 | `ctx.author.discriminator`: Discord removed discriminators in 2023, so most users now log as `name#0` | `utils/__init__.py:22` | `ctx.author.name` / `global_name` |
| L4 | `ctx.bot.loop.create_task` | `utils/paginator.py:109` | `asyncio.create_task` |
| L5 | `pass_context=True` (removed in 1.0, ignored since) | `cogs/pavlov.py:85`, `cogs/teams.py:19` | delete it |
| L6 | `bot.remove_command("help")` | `bot/__init__.py:34` | `help_command=None` in the constructor |
| L7 | `ctx.guild.shard_id` crashes when `;info` is used in a DM | `cogs/utility.py:60` | guard for `ctx.guild is None` |
| L8 | `len(bot.users)` undercounts without the members intent | `bot/__init__.py:45`, `cogs/utility.py:58` | drop it or label it "cached users" |
| L9 | `AutoShardedBot` is unnecessary for single-community bots | `bot/__init__.py:32` | `commands.Bot` (optional) |
| L10 | Commands re-invoked by calling `Command.__call__` directly (`await command(ctx, ...)`), which skips converters, checks and `before_invoke`, hence the `batch_exec` flag | `pavlov.py:404`, `pavlov_admin.py:503` | still works in 2.x; leave as is |

These don't change: reaction-based pagination (`utils/paginator.py`) uses emoji reactions, not components, so it stays as it is and works the same in 2.x. `Embed`, `discord.File` and `get_channel` usage is compatible.

## 3. Target

- **Python 3.12.** It's supported until 2028 and is the default on Ubuntu 24.04.
- **discord.py: latest stable 2.x**, pinned exactly. Check PyPI when starting.
- **Current aiohttp and pillow.** **No discord-components.**
- **Prefix commands kept.** No buttons or dropdowns. If interactive UI is wanted later, rebuild it on discord.py 2.x's built-in `discord.ui`, with an owner/permission check in `interaction_check`.

## 4. Step-by-step plan

Two releases, each runnable and testable on its own:
- **v0.8.0** removes the button UI while staying on discord.py 1.7.3. It is a small deletion-only change and fixes H1 straight away.
- **v0.9.0** is the library and Python upgrade. Without the button code it's mostly mechanical.

### Phase 0: Preparation (no behaviour change)
1. Tag the current master `v0.7.3` and push the tag, so operators can roll back with `git checkout v0.7.3`. The README tells operators to `git pull` master into production, so do each release on a short-lived branch and merge only when complete.
2. Set up a test environment: a separate Discord application/token, a private test guild, and at least one Pavlov test server reachable over RCON.
3. Write a manual smoke-test checklist covering:
   - one command from each cog;
   - `;batch`, `;repeat`, `;switchmap`, `;matchsetup`, `;teamsetup`, `;ringers`, and paginated `;aliases`;
   - polling posts;
   - an error path (unknown server, offline server).
   Run it against 0.7.3 to record the baseline.

### Phase 1: Remove buttons and dropdowns (release v0.8.0, still on discord.py 1.7.3)
Deletion only. The typed versions of every command keep working.

1. **Delete the menu commands:**
   - `;menu` in `cogs/pavlov_admin.py` (about lines 33-153).
   - `;gamesetup` in `cogs/pavlov_captain.py` (about lines 37-187).
   - The typed commands they called (`;matchsetup`, `;switchmap`, `;resetsnd`, `;kick`, `;ban`, `;giveitem` and so on) stay.
2. **Delete `bot/utils/interactions.py`** (all the `spawn_*_select` helpers) and **`bot/utils/lists.py`**. Remove `Lists` / `lists` from `bot/utils/__init__.py:6,18,37`. `lists.json` was only used by those dropdowns.
3. **Remove the follow-up buttons** from:
   - `;switchmap`: the "Go to gamesetup" / "ResetSND" buttons, `cogs/pavlov_captain.py` about lines 225-240.
   - `;teamsetup`: the "Go to gamesetup" button, `cogs/teams.py:37-46`. Send the embed on its own.
4. **Strip the interaction code path from these commands.** Delete the `__interaction` parameter, every `if ctx.interaction_exec:` branch (keep the typed/`else` path), and the `spawn_*` calls:
   - `cogs/pavlov.py`: `players`, `playerinfo`
   - `cogs/pavlov_mod.py`: `ban`, `kick`, `kill`, `slap`, `tttsetkarma`, `tttflushkarma`
   - `cogs/pavlov_admin.py`: `giveitem`, `givevehicle`, `setplayerskin`
   - `cogs/pavlov_captain.py`: `flush`, `matchsetup`, `resetsnd`, `switchmap`
5. **Remove the flag and the library:**
   - Remove `ctx.interaction_exec = False` from `before_invoke` (`bot/__init__.py:81`).
   - Remove `from discord_components import DiscordComponents` and `DiscordComponents(bot)` (`bot/__init__.py:8,35`), and every remaining `import discord_components` / `Button` / `Select` import.
   - Remove `discord-components` from `Pipfile` and regenerate the lock file. The other pins stay as they are, so this release still installs where 0.7.3 did.
   - Keep `batch_exec`: `;batch`, `;repeat`, `;anyoneplaying` and polling depend on it.
6. **Check:** `grep -rn "discord_components\|interaction_exec\|__interaction\|components_manager\|spawn_" bot` returns nothing. All files compile. The smoke checklist passes, minus the removed features.
7. **Docs:**
   - README: remove the `;menu` / `;gamesetup` sections, the "known issues with the menu" note, the `;teamsetup` mention of gamesetup, and the `lists.json` setup step. Delete `Examples/lists.json.default`.
   - CHANGELOG: "Removed button/dropdown UI (`;menu`, `;gamesetup`); use typed commands." Bump to 0.8.0, tag, and tell operators.

### Phase 2: Runtime and dependencies (start of v0.9.0)
1. `Pipfile`: add `[requires] python_version = "3.12"`, set `discord-py` to the chosen 2.x version, and unpin `pillow` / `beautifulsoup4` to current versions. Regenerate `Pipfile.lock`.
2. Check that `async-pavlov` imports and connects on Python 3.12.

### Phase 3: Core lifecycle (fixes M1, M2, M3, L1–L8)
1. `bot/__init__.py`:
   - Subclass `commands.Bot` and override `async def setup_hook(self)`. Inside it, create one shared `aiohttp.ClientSession` with a timeout, then `await self.load_extension(...)` for each cog. Close the session in `async def close()`.
   - Make extension loading fail loudly: log with a traceback, and preferably exit if a cog fails to load.
   - Set `intents.message_content = True`, and keep the README note about the portal toggle.
   - Pass `help_command=None` and drop `remove_command`.
   - Replace `await ctx.trigger_typing()` with `await ctx.typing()`.
   - Keep `on_ready` for logging and presence only.
2. Every cog and `cog.template`: `async def setup(bot): await bot.add_cog(X(bot))`.
3. `cogs/polling.py`: move task creation from `on_ready` to `async def cog_load(self)`. Wait for the bot to be ready inside each task (`await self.bot.wait_until_ready()`) and cancel the tasks in `cog_unload`. Key `_tasks` by `(poll, server)`; today a poll with several servers overwrites its own entries.
4. Rename the L1/L3/L4/L5/L7 items.

### Phase 4: Replace the curl calls with async HTTP (fixes H2), then release v0.9.0
1. `get_map_alias` (`pavlov.py:59-75`) and `;pushservers` (`pavlov.py:487`): use the shared `aiohttp` session with `params={"api_key": ...}` and an explicit timeout. Remove `subprocess`.
2. Fill the `_map_aliases` cache after a successful lookup, with an expiry time.
3. Add `apiPATH`, `apiKEY` and `pav_push_URL` to `Examples/config.json.default`, and keep them when `Config.store()` saves the file (today it writes back only `prefix` and `token`).
4. **Test:** run the smoke checklist on the test guild, plus a forced reconnect to confirm polling isn't duplicated.
5. **Docs:**
   - README: replace the Python 3.8/deadsnakes instructions and the systemd `ExecStart python3.8` line with 3.12, and document `intents.message_content`.
   - CHANGELOG, bump to **0.9.0**, and update `CLAUDE.md` (dependency pins section).
6. **Release:** merge, tag `v0.9.0`, and tell operators it's a breaking upgrade. They need Python 3.12, then `pipenv --rm && pipenv install` (not just `pipenv sync`), and `config.json` gains the mod.io keys. `v0.8.0` is the rollback point.

### Phase 5 (optional, later): Slash / hybrid commands (addresses M4)
1. Convert commands to `@commands.hybrid_command`, so one function serves both `;kick` and `/kick`. Add `app_commands.autocomplete` for server names, map aliases and player IDs. This partly replaces what the dropdowns offered.
2. Sync the command tree in `setup_hook`, and add `applications.commands` to the invite link (`bot/__init__.py:22`).
3. Keep `;batch` / `;repeat` as prefix commands or turn them into a modal, since they take free-text input.

## 5. Effort estimate

| Phase | Size | Notes |
|---|---|---|
| 0 | S | setup and the checklist |
| 1 | S–M | deletion across 6 files, about 600 lines; low risk because only unused paths go |
| 2–3 | S–M | mechanical, about 13 files |
| 4 | S | two call sites plus release |
| 5 | M–L | optional |

Compared with porting the buttons, this removes the largest phase (about 40 component sites plus refactoring about 15 commands) and two of the three high-risk findings.

If C1's deprecated API versions get a decommission date, Phases 2–4 can start straight after Phase 1. Nothing in them depends on Phase 5.
