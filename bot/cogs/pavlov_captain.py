import asyncio
import logging
import random
from datetime import datetime

import discord
from discord.ext import commands

from bot.utils import SteamPlayer, aliases, config
from bot.utils.pavlov import check_perm_captain, exec_server_command
from bot.utils.players import (
    parse_player_command_results,
)

MATCH_DELAY_RESETSND = 10
RCON_COMMAND_PAUSE = 100 / 1000  # milliseconds


class PavlovCaptain(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_ready(self):
        logging.info(f"{type(self).__name__} Cog ready.")

    @commands.command(aliases=["map"])
    async def switchmap(
        self,
        ctx,
        map_name: str,
        game_mode: str,
        server_name: str = config.default_server,
    ):
        """`{prefix}switchmap <map_name> <game_mode> <server_name>` - *Switches map
        **Description**: Switches to requested map and mode. Will download map if required.
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}switchmap 89374583439127 servername`
        **Alias**: switchmap can be shortened to just map `{prefix}map 89374583439127 servername`
        """
        if not await check_perm_captain(ctx, server_name):
            return
        map_label = aliases.get_map(map_name)
        data, _ = await exec_server_command(
            ctx, server_name, f"SwitchMap {map_label} {game_mode.upper()}"
        )
        switch_map = data.get("SwitchMap")
        if not switch_map:
            if ctx.batch_exec:
                return switch_map
            embed = discord.Embed(
                title=f"**Failed** to switch map to {map_name} with game mode {game_mode.upper()} on {server_name}."
            )
            await ctx.send(embed=embed)
        else:
            embed = discord.Embed(
                title=f"Switched map to {map_name} with game mode {game_mode.upper()} on {server_name}."
            )
            if ctx.batch_exec:
                return switch_map
            await ctx.send(embed=embed)

    @commands.command()
    async def resetsnd(self, ctx, server_name: str = config.default_server):
        """`{prefix}resetsnd <server_name>` - *Issues ResetSND command*
        **Description**: Issues ResetSND command that restarts game with same teams
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}resetsnd servername`
        """
        if not await check_perm_captain(ctx, server_name):
            return
        data, _ = await exec_server_command(ctx, server_name, "ResetSND")
        reset_snd = data.get("ResetSND")
        if not reset_snd:
            embed = discord.Embed(title=f"**Failed** to reset SND on {server_name}.")
        else:
            embed = discord.Embed(title=f"SND has been successfully reset on {server_name}.")
        if ctx.batch_exec:
            return reset_snd
        await ctx.send(embed=embed)

    @commands.command()
    async def switchteam(
        self,
        ctx,
        player_arg: str,
        team_id: str,
        server_name: str = config.default_server,
    ):
        """`{prefix}switchteam <player_id> <team_id> <server_name>` - *Moves player to team*
        **Description**: Moves player to requested team
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}resetsnd 89374583439127 0 servername`
        """
        if not await check_perm_captain(ctx, server_name):
            return
        player = SteamPlayer.convert(player_arg)
        data, _ = await exec_server_command(
            ctx, server_name, f"SwitchTeam {player.unique_id} {team_id}"
        )
        embed = discord.Embed(title=f"**SwitchTeam {player_arg} {team_id}** \n")
        embed = await parse_player_command_results(ctx, data, embed, server_name)
        await ctx.send(embed=embed)

    @commands.command(aliases=["next"])
    async def rotatemap(self, ctx, server_name: str = config.default_server):
        """`{prefix}rotatemap <server_name>` - *Changes map to next in rotation*
        **Description**: Changes map to next in Game.ini
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}rotatemap servername`
        **Aliases**: rotatemap can also be called as next `{prefix}next servername`
        """
        if not await check_perm_captain(ctx, server_name):
            return
        data, _ = await exec_server_command(ctx, server_name, f"RotateMap")
        rotate_map = data.get("RotateMap")
        if ctx.batch_exec:
            return rotate_map
        if not rotate_map:
            embed = discord.Embed(title=f"**Failed** to rotate map on {server_name}.")
        else:
            embed = discord.Embed(title=f"Rotated map successfully on {server_name}.")
        await ctx.send(embed=embed)

    @commands.command()
    async def matchsetup(
        self,
        ctx,
        team_a_name: str,
        team_b_name: str,
        server_name: str = config.default_server,
    ):
        """`{prefix}matchsetup <CT team name> <T team name> <server name>` - *Sets up SND match with teams*
        **Description**: Sets up an SND match with teams
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}matchsetup ct_team t_team servername`
        """
        print(team_a_name, team_b_name, server_name)
        if not await check_perm_captain(ctx, server_name):
            return
        before = datetime.now()
        teams = [aliases.get_team(team_a_name), aliases.get_team(team_b_name)]
        embed = discord.Embed()
        for team in teams:
            embed.add_field(name=f"{team.name} members", value=team.member_repr(), inline=False)
        await ctx.send(embed=embed)

        for index, team in enumerate(teams):
            for member in team.members:
                await exec_server_command(
                    ctx, server_name, f"SwitchTeam {member.unique_id} {index}"
                )
                await asyncio.sleep(RCON_COMMAND_PAUSE)
        embed = discord.Embed(
            title=f"Teams set up. Resetting SND in {MATCH_DELAY_RESETSND} seconds on {server_name}."
        )
        await ctx.send(embed=embed)
        await asyncio.sleep(MATCH_DELAY_RESETSND)
        await exec_server_command(ctx, server_name, "ResetSND")
        embed = discord.Embed(title=f"SND has been reset on {server_name}. Good luck!")
        embed.set_footer(text=f"Execution time: {datetime.now() - before}")
        await ctx.send(embed=embed)

    @commands.command()
    async def flush(
        self,
        ctx: commands.Context,
        server_name: str = config.default_server,
    ):
        """`{prefix}flush <servername>` - *Randomly kicks a player not in aliases*
        **Description**: Randomly picks player not in aliases and kicks them. Useful for joining full server
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}flush snd1`
        """
        if not await check_perm_captain(ctx, server_name):
            return
        data, _ = await exec_server_command(ctx, server_name, "RefreshList")
        player_list = data.get("PlayerList")
        non_alias_player_ids = list()
        for player in player_list:
            check = aliases.find_player_alias(player.get("UniqueId"))
            if check is None:
                non_alias_player_ids.append(player.get("UniqueId"))
        if len(non_alias_player_ids) == 0:
            embed = discord.Embed(title=f"No players to flush on `{server_name}`")
            await ctx.send(embed=embed)
            return
        to_kick_id = random.choice(non_alias_player_ids)
        data, _ = await exec_server_command(ctx, server_name, f"Kick {to_kick_id}")
        kick = data.get("Kick")
        if not kick:
            embed = discord.Embed(title=f"Encountered error while flushing on `{server_name}`")
            await ctx.send(embed=embed)
        else:
            embed = discord.Embed(title=f"Successfully flushed `{server_name}`")
            await ctx.send(embed=embed)

    @commands.command()
    async def setpin(self, ctx, pin: str, server_name: str = config.default_server):
        """`{prefix}setpin <pin> <server_name>` - *Changes server pin*
        **Description**: Sets a password for your server. Must be 4-digits or Use keyword "remove" to unset
        **Requires**: Captain permissions or higher for the server
        **Example**: `{prefix}setpin 0000 servername`
        """
        if not await check_perm_captain(ctx, server_name):
            return
        if len(pin) == 4 and pin.isdigit():
            data, _ = await exec_server_command(ctx, server_name, f"SetPin {pin}")
        elif pin.lower() == "remove":
            data, _ = await exec_server_command(ctx, server_name, f"SetPin")
        else:
            embed = discord.Embed(title=f"Pin must be either a 4-digit number or remove")
            await ctx.send(embed=embed)
            return
        spin = data.get("Successful")
        if ctx.batch_exec:
            return spin
        if not spin:
            embed = discord.Embed(title=f"**Failed** to set pin {pin}")
        else:
            if pin.lower() == "remove":
                embed = discord.Embed(title=f"Pin removed")
            else:
                embed = discord.Embed(title=f"Pin {pin} successfully set")
        await ctx.send(embed=embed)

async def setup(bot):
    await bot.add_cog(PavlovCaptain(bot))
