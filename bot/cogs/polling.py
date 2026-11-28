import asyncio
import logging
import random
from typing import Optional

import discord
from discord.ext import commands

from bot.utils import aliases, config, polling, players
from bot.utils.mapshuffle import mapshuffle_settings, next_run_delay, plan_shuffle
from bot.utils.pavlov import check_perm_moderator, exec_server_command

RCON_COMMAND_PAUSE = 0.1  # seconds between rotation changes, as ;matchsetup does
EMBED_FIELD_LIMIT = 1000  # Discord allows 1024 characters per embed field


class Polling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._tasks = dict()

    async def cog_load(self):
        # Runs once when the cog is loaded. Starting the polls in on_ready would
        # start a duplicate set after every gateway reconnect.
        polls = polling.get_names()
        for poll in polls:
            poll_config = polling.get(poll)
            if str(poll_config.get("type", "")).lower() == "mapshuffle":
                try:
                    mapshuffle_settings(poll_config)
                except (ValueError, KeyError) as ex:
                    logging.error(f"Task {poll} not started: {ex}")
                    continue
            poll_servers = poll_config.get("servers")
            for server in poll_servers:
                logging.info(f"Task {poll} created for server {server}")
                task = asyncio.create_task(
                    self.new_poll(
                        poll_config,
                        server,
                        poll,
                    )
                )
                self._tasks[(poll, server)] = task

    async def cog_unload(self):
        for task in self._tasks.values():
            task.cancel()
        self._tasks.clear()

    @commands.Cog.listener()
    async def on_ready(self):
        logging.info(f"{type(self).__name__} Cog ready.")

    async def new_poll(self, poll_config: dict, server: str, name: str):
        await self.bot.wait_until_ready()
        polling_type = poll_config.get("type").lower()
        if polling_type == "mapshuffle":
            await self.mapshuffle_loop(poll_config, server, name)
            return
        interval = poll_config.get("polling_interval") * 60
        state = None
        ctx = None
        while True:
            try:
                await asyncio.sleep(interval)
                logging.info(f"Executing Task {name} on server {server}")
                if polling_type == "player":
                    state, ctx = await self.player_polling(ctx, poll_config, server, state)
                elif polling_type == "autobalance":
                    ctx = await self.autobalance_polling(ctx, poll_config, server, name)
            except Exception as e:
                logging.info(
                    f"Exception occurred while trying to execute {name} on server {server}! Exception: {e}"
                )
                await asyncio.sleep(1)

    async def mapshuffle_loop(self, poll_config: dict, server: str, name: str):
        settings = mapshuffle_settings(poll_config)
        while True:
            delay = next_run_delay(settings["shuffle_time"])
            logging.info(
                f"Task {name}: next map shuffle on {server} at {settings['shuffle_time']} UTC "
                f"(in {delay / 3600:.1f} h)"
            )
            await asyncio.sleep(delay)
            logging.info(f"Executing Task {name} on server {server}")
            try:
                embed = await self.run_map_shuffle(server, settings, dry_run=settings["dry_run"])
            except Exception as ex:
                logging.exception(f"Task {name}: map shuffle on {server} failed")
                embed = discord.Embed(
                    title=f"Map shuffle on `{server}` failed",
                    description=f"{type(ex).__name__}: {ex}. The rotation may be unchanged.",
                )
            channel = self.bot.get_channel(int(settings["channel"])) if settings["channel"] else None
            if channel:
                await channel.send(embed=embed)

    async def run_map_shuffle(self, server: str, settings: dict, dry_run: bool = False) -> discord.Embed:
        """Replace a server's map rotation with a random pick from the map aliases.

        New maps are added before old ones are removed, so the rotation is never
        empty; if any add fails, nothing is removed.
        """
        mode = settings["game_mode"].upper()
        rcon = None
        try:
            data, rcon = await exec_server_command(None, server, "MapList")
            current = [(m.get("MapId"), m.get("GameMode", "")) for m in data.get("MapList", [])]
            plan = plan_shuffle(
                current,
                aliases.get_maps(),
                count=settings["count"],
                game_mode=mode,
                exclude=settings["exclude"],
                avoid_repeats=settings["avoid_repeats"],
            )
            title = f"Map shuffle on `{server}`" + (" (dry run, nothing changed)" if dry_run else "")
            embed = discord.Embed(title=title)
            _add_list_field(embed, f"New rotation ({mode})", [f"`{a}` {m}" for a, m in plan.picks])
            _add_list_field(embed, "Removed", [f"{m} <{gm}>" for m, gm in plan.to_remove])
            problems = list(plan.warnings)
            if dry_run or not plan.picks:
                _add_list_field(embed, "Warnings", problems)
                return embed

            failed_adds = []
            for map_id in plan.to_add:
                data, rcon = await exec_server_command(rcon, server, f"AddMapRotation {map_id} {mode}")
                if not _succeeded(data):
                    failed_adds.append(map_id)
                await asyncio.sleep(RCON_COMMAND_PAUSE)
            if failed_adds:
                embed.title = f"Map shuffle on `{server}` stopped: adding maps failed"
                embed.set_field_at(1, name="Removed", value="Nothing removed, old maps kept.")
                problems.append(f"Server rejected AddMapRotation for: {', '.join(failed_adds)}")
                _add_list_field(embed, "Warnings", problems)
                return embed

            failed_removes = []
            for map_id, map_mode in plan.to_remove:
                data, rcon = await exec_server_command(
                    rcon, server, f"RemoveMapRotation {map_id} {map_mode}"
                )
                if not _succeeded(data):
                    failed_removes.append(f"{map_id} <{map_mode}>")
                await asyncio.sleep(RCON_COMMAND_PAUSE)
            if failed_removes:
                problems.append(f"Server rejected RemoveMapRotation for: {', '.join(failed_removes)}")

            data, rcon = await exec_server_command(rcon, server, "MapList")
            final = {(m.get("MapId"), str(m.get("GameMode", "")).upper()) for m in data.get("MapList", [])}
            expected = {(m, mode) for _, m in plan.picks}
            if final != expected:
                problems.append(
                    f"Rotation after the shuffle has {len(final)} entries and doesn't match the plan; "
                    f"check `;maplist {server}`."
                )
            _add_list_field(embed, "Warnings", problems)
            return embed
        finally:
            if rcon is not None:
                await rcon.close()

    @commands.command()
    async def shufflemaps(
        self, ctx, job_name: str, server_name: str = config.default_server, dry: str = None
    ):
        """`{prefix}shufflemaps <job> [server/all] [dry]` - *Run a daily map shuffle now*
        **Description**: Runs a `mapshuffle` job from polling.json immediately: picks new maps from the map aliases and replaces the rotation. Without a server, uses the default server; `all` runs on every server in the job. Add `dry` to only show what would change.
        **Requires**: Moderator permissions or higher for the server
        **Example**: `{prefix}shufflemaps dailymaps push1 dry`
        """
        if server_name.lower() == "dry":  # ;shufflemaps <job> dry -> default server
            server_name, dry = config.default_server, "dry"
        dry_run = dry is not None and dry.lower() == "dry"
        try:
            poll_config = polling.get(job_name)
        except polling.PollingSettingsNotFoundError:
            poll_config = None
        if not poll_config or str(poll_config.get("type", "")).lower() != "mapshuffle":
            embed = discord.Embed(description=f"No `mapshuffle` job named `{job_name}` in polling.json.")
            if ctx.batch_exec:
                return embed.description
            await ctx.send(embed=embed)
            return
        settings = mapshuffle_settings(poll_config)
        job_servers = poll_config.get("servers", [])
        if server_name.lower() == "all":
            targets = job_servers
        else:
            targets = [s for s in job_servers if s.lower() == server_name.lower()]
            if not targets:
                embed = discord.Embed(
                    description=f"`{server_name}` isn't one of job `{job_name}`'s servers: {', '.join(job_servers)}"
                )
                if ctx.batch_exec:
                    return embed.description
                await ctx.send(embed=embed)
                return
        results = []
        for server in targets:
            if not await check_perm_moderator(ctx, server):
                continue
            try:
                embed = await self.run_map_shuffle(server, settings, dry_run=dry_run)
            except (ConnectionRefusedError, OSError, TimeoutError) as ex:
                embed = discord.Embed(
                    title=f"Map shuffle on `{server}` failed",
                    description=f"Couldn't reach the server ({type(ex).__name__}). Rotation unchanged.",
                )
            results.append(embed)
            if not ctx.batch_exec:
                await ctx.send(embed=embed)
        if ctx.batch_exec:
            return "\n".join(e.title for e in results) or None

    async def player_polling(
        self,
        ctx,
        poll_config: dict,
        server: str,
        old_state: Optional[str],
    ):
        channel = self.bot.get_channel(poll_config.get("polling_channel"))
        logging.info(f"Starting poll on {server} with state: {old_state}")
        data, ctx = await exec_server_command(ctx, server, "RefreshList")
        player_count = len(data.get("PlayerList"))
        p_role = "<@&" + str(poll_config.get("polling_role")) + ">"
        logging.info(f"{server} has {player_count} players")
        lows, meds, highs = (
            poll_config.get("low_threshold"),
            poll_config.get("medium_threshold"),
            poll_config.get("high_threshold"),
        )
        if player_count > highs:
            new_state = "high"
        elif player_count > meds:
            new_state = "medium"
        elif player_count > lows:
            new_state = "low"
        else:
            return None, ctx
        if old_state == new_state:
            logging.info(f"State has not changed.")
            return new_state, ctx
        logging.info(f"New state for server is {new_state}")
        embed = discord.Embed(
            title=f"`{server}` has {new_state} population! {player_count} players are on!"
        )
        if poll_config.get("show_scoreboard"):
            players_command = self.bot.all_commands.get("players")
            scoreboard = await players_command(ctx, server)
            embed.description = scoreboard
        await channel.send(p_role, embed=embed)
        return new_state, ctx

    async def autobalance_polling(self, ctx, poll_config: dict, server: str, poll_name: str):
        channel = self.bot.get_channel(int(poll_config.get("polling_channel")))
        teamblue, teamred, _, _, scoredict, ctx = await players.get_stats(ctx, server)
        for player, score in scoredict.items():
            try:
                score = int(score)

            except ValueError:
                score = 0
            if score < int(poll_config.get("tk_threshold")):
                logging.info(f"Task {poll_name}: TK threshold triggered for {player} on {server}")

                tk_action = poll_config.get("tk_action")
                logging.info(f"Task {poll_name}: Performing tk action {tk_action} on {server}")

                if tk_action.casefold() == "kick":
                    _, ctx = await exec_server_command(ctx, server, f"Kick {player}")
                    logging.info(
                        f"Player {player} kicked for TK from server {server} at score {score}"
                    )
                    embed = discord.Embed(
                        title=f"`TK threshold triggered for {player} on {server} at score {score}. Performing tk action {tk_action}`"
                    )
                    p_role = "<@&" + str(poll_config.get("polling_role")) + ">"
                    await channel.send(p_role, embed=embed)
                    return ctx
                elif tk_action.casefold() == "ban":
                    _, ctx = await exec_server_command(ctx, server, f"Ban {player}")
                    logging.info(
                        f"Player {player} banned for TK from server {server} at score {score}"
                    )
                    embed = discord.Embed(
                        title=f"`TK threshold triggered for {player} on {server} at score {score}. Performing tk action {tk_action}`"
                    )
                    p_role = "<@&" + str(poll_config.get("polling_role")) + ">"
                    await channel.send(p_role, embed=embed)
                    return ctx
                elif tk_action.casefold() == "test":
                    logging.info(
                        f"Player {player} would have been actioned for TK from server {server} at score {score}"
                    )
##        for red_player in teamred:
#            logging.info(f"Red: {red_player}")
#        for blue_player in teamblue:
#            logging.info(f"Blue: {blue_player}")
#        for player, score in scoredict.items():
#            logging.info(f"{player}:{score}")

        scorelist_sorted = sorted(scoredict.items(), key=lambda x: int(x[1]))
#        for player in scorelist_sorted:
#           logging.info(f"{player}")

        playerlist_sorted = [player[0] for player in scorelist_sorted]
#        for player in playerlist_sorted:
#           logging.info(f"{player}")

        blue_count = len(teamblue)
        red_count = len(teamred)
        tolerance = int(poll_config.get("autobalance_tolerance"))
        min_players = int(poll_config.get("autobalance_min_players"))
        logging.info(f"Starting autobalance at {blue_count}/{red_count}")
        while True:
            try:
                if blue_count == red_count:
                    logging.info(f"Exiting autobalance on {server} on equal teams")
                    return ctx
                elif (blue_count + red_count) < min_players:
                    logging.info(f"Exiting autobalance on {server}, not enough players")
                    return ctx
                elif abs(blue_count - red_count) <= tolerance:
                    logging.info(
                        f"Exiting autobalance on {server} Blue:{blue_count} Red: {red_count} within tolerance"
                    )
                    return ctx
                else:
                    logging.info(f"Blue:{blue_count} Red: {red_count} on {server}")
                    if blue_count > red_count:
                        blue_count_int = int(blue_count)
                        logging.info(f"{blue_count_int}")
                        median_number = int(blue_count_int / 2)
#                        logging.info(f"Median: {median_number}")

                        for red_player in teamred:
                            playerlist_sorted.remove(red_player)
                            logging.info(f"Popping reds {red_player}")
                        while median_number > 0:
                            median_pop = playerlist_sorted.pop()
                            median_number -= 1
                            logging.info(f"Pop median: {median_pop}")
                        to_switch = playerlist_sorted.pop()
                        logging.info(f"to_switch: {to_switch}")
                        sw_command = f"SwitchTeam {to_switch} 1"
                        logging.info(
                            f"Player {to_switch} moved from blue to red on {server} at player count"
                            f" {blue_count + red_count} ratio {blue_count}/{red_count} "
                            f"Median number was {median_number}"
                        )
                    else:
                        red_count_int = int(red_count)
                        logging.info(f"{red_count_int}")
                        median_number = int(red_count_int / 2)
#                        logging.info(f"Median: {median_number}")

                        for blue_player in teamblue:
                            playerlist_sorted.remove(blue_player)
                            logging.info(f"Popping blues {blue_player}")
                        while median_number > 0:
                            median_pop = playerlist_sorted.pop()
                            median_number -= 1
                            logging.info(f"Pop median: {median_pop}")
                        to_switch = playerlist_sorted.pop()
                        logging.info(f"to_switch: {to_switch}")
                        sw_command = f"SwitchTeam {to_switch} 0"
                        logging.info(
                            f"Player {to_switch} moved from red to blue on {server} at player count"
                            f" {blue_count + red_count} ratio {blue_count}/{red_count} "
                            f"Median number was {median_number}"
                        )
                if poll_config.get("autobalance_testing"):
                    logging.info(f"Just testing {sw_command}")
                    return ctx
                else:
                    logging.info(f"Executed {sw_command}")
                    _, ctx = await exec_server_command(ctx, server, sw_command)
                    embed = discord.Embed(
                        title=f"`Autobalance of {server} at player count {blue_count + red_count} ratio {blue_count}/{red_count}. Median player moved `"
                    )
                    p_role = "<@&" + str(poll_config.get("polling_role")) + ">"
                    await channel.send(p_role, embed=embed)
                    return ctx
            except Exception as ex:
                logging.info(f"Exception occurred, exiting autobalance. ex: {ex}")
                return ctx


async def setup(bot):
    await bot.add_cog(Polling(bot))


def _succeeded(data) -> bool:
    """RCON replies to rotation commands with {"Successful": true/false}. Anything
    else is treated as a failure, so an unexpected reply never leads to removals."""
    return isinstance(data, dict) and bool(data.get("Successful"))


def _add_list_field(embed: discord.Embed, name: str, lines: list):
    if not lines:
        if name != "Warnings":
            embed.add_field(name=name, value="None", inline=False)
        return
    value = "\n".join(lines)
    if len(value) > EMBED_FIELD_LIMIT:
        value = value[: EMBED_FIELD_LIMIT - 20].rsplit("\n", 1)[0] + "\n… (more)"
    embed.add_field(name=name, value=value, inline=False)
