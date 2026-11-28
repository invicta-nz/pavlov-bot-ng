# pavlov-bot
Discord bot to inferface with Pavlov VR RCON


# Setup
*This setup guide assumes a Linux server, ideally the same one running pavlovserver following the setup guide found [here](http://wiki.pavlov-vr.com/index.php?title=Dedicated_server). Ubuntu 24.04 or later already ships the required Python 3.12; on older releases uv (below) installs it for you.*

## Prerequisites
- Python 3.12
- pipenv

## Installing Python 3.12 and pipenv
Log in as the user that will run the bot (the steam user if following the pavlovserver guide). [uv](https://docs.astral.sh/uv/) installs both into that user's home directory, without root and without touching the system Python:
```
su - steam
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.12
uv tool install pipenv
```
Log out and back in (or run `source ~/.profile`) so `~/.local/bin` is on your PATH, then check with `pipenv --version`.

## Getting pavlov-bot code from github and creating config files
*As the steam user (or whatever user will run the bot):*

```
cd ~ && git clone https://github.com/invicta-nz/pavlov-bot-ng pavlov-bot
```
Copy config.json.default from the Examples directory to `/home/steam/pavlov-bot/config.json`:
```json
{"prefix": ";", "token": "replacemewithdiscordtoken", "default_server": "default", "apiPATH": "https://api.mod.io/v1", "apiKEY": "replacemewithmodioapikey", "pav_push_URL": ""}
```
* `apiPATH` / `apiKEY`: map names and images are looked up on mod.io. Get an API key from your mod.io account's API access page.
* `pav_push_URL`: URL of a master server list in JSON, only needed for `;pushservers`. Leave it empty if you don't use that command.

**Keeping secrets out of config.json (recommended):** the bot reads the Discord token from the `DISCORD_TOKEN` environment variable and the mod.io key from `MODIO_API_KEY`, and these take priority over `token` and `apiKEY` in config.json. The simplest way is a `.env` file in the bot directory, which `pipenv run` loads automatically and git ignores:
```
cd ~/pavlov-bot
printf 'DISCORD_TOKEN=your-bot-token\nMODIO_API_KEY=your-modio-key\n' > .env
chmod 600 .env
```
You can then leave the placeholders in config.json.

Copy servers.json.default file from Examples directory to `/home/steam/pavlov-bot/servers.json` and edit as required for your servers. Admins in servers.json are discordIDs of the admin users ([how to find user-ids](https://support.discord.com/hc/en-us/articles/206346498-Where-can-I-find-my-User-Server-Message-ID-)) and IP, port are as required to get to the rcon severs and password is the unhashed password setup in RconSettings.txt.

Note that server names are processed case insensitive, so server named "Rush" can be called by `;serverinfo rush` or `;serverinfo RUSH` 

If you only have one server, if you name it `default` in servers.json and you can skip defining a server in all commands that require one as `default` will be used automatically. This default name can be changed in `config.json` 

*Optional but highly recommended*: Copy aliases.json.default file from Examples directory to `/home/steam/pavlov-bot/aliases.json` and edit as required for your servers. Maps and players can be called using either UGC### for maps or SteamID/EOSID or aliases defined in this file using these ID formats. Teams are setup as arrays of SteamIDs/EOSIDs for use with the `;matchsetup` command. Empty team aliases are required to use ``;teamsetup`` command.    

*Optional advanced feature*: Copy commands.json.default file from Examples directory to `/home/steam/pavlov-bot/commands.json` and edit as required. By default, all commands require Admin permission unless the "permission" field contains "All", "Captain" or "Mod" which grants execution rights to that level and higher.  Note that all commands will be run as the steam user. If you want to allow commands to call scripts requiring root permission, you will need to configure sudo to allow this. 

*Optional advanced feature*: Copy polling.json.default file from Examples directory to `/home/steam/pavlov-bot/polling.json` and edit as required. This feature allows for continuous monitoring of servers for player count and sending messages to discord at customizable low, medium and high player counts. Autobalance feature kicks/bans team killers and keeps teams numerically balanced (intended for PUSH servers). A daily map shuffle job can replace server map rotations with random maps from your aliases (see Polling features below)

## Setup your bot with discord
Follow instructions [here](https://discordpy.readthedocs.io/en/latest/discord.html#).    
Obtain the bot token and put it in `.env` as `DISCORD_TOKEN` (see above), or in config.json.

**NOTE**: Go to the configuration of the bot at https://discord.com/developers/applications/ and under "Bot" settings enable **Message Content Intent**. Without it the bot can't read commands.

## Setup of pipenv for pavlov-bot
As the steam user:    
`cd ~/pavlov-bot && pipenv --python 3.12 sync`

## Test startup of bot
As the steam user run the following command (always from the bot directory)    
`cd ~/pavlov-bot && pipenv run python run.py`

Go to your discord channel that the bot has been invited to and allowed to read and write to and try a few commands to test. Suggest ``;help`` and ``;info`` as good starters, then ``;servers`` to see if your server.json was read correctly. 

## Make bot run as a systemd service
As root create `/etc/systemd/system/pavlov-bot.service` file with following config:

```ini
[Unit]
Description=Pavlov-bot

[Service]
Type=simple
WorkingDirectory=/home/steam/pavlov-bot
ExecStart=/home/steam/.local/bin/pipenv run python run.py
RestartSec=1
Restart=always
User=steam
Group=steam

[Install]
WantedBy = multi-user.target
```

As root run following commands:
```
systemctl daemon-reload
systemctl enable pavlov-bot
systemctl start pavlov-bot
```

Test bot... if all is good, then bot will start with server boot and restart if crashes occur. 

Follow the logs with:    
`journalctl -n 20 -f -u pavlov-bot`

## Updating codebase
pavlov-bot is in active developement and new features will need to be checked out of the 'master' branch which we will try and keep stable. 

**Installed from the original `makupi/pavlov-bot` repository?** Development has moved to `invicta-nz/pavlov-bot-ng`, so `git pull` there won't get any updates. Point your copy at the new repository once (your config files are untouched):
```
cd /home/steam/pavlov-bot
git remote set-url origin https://github.com/invicta-nz/pavlov-bot-ng
git fetch origin
git checkout master
git reset --hard origin/master
```
This discards local changes to tracked files; config.json, servers.json and the other config files are not tracked, so they are kept. Then follow the upgrade steps below if you're coming from 0.8.x or earlier.

To update from master as steam user:

``cd /home/steam/pavlov-bot`` (or wherever you have installed)

``git pull``

``pipenv sync``

Then restart your bot to run version with recent changes. If following this guide:

``systemctl restart pavlov-bot``

### Upgrading from 0.8.x or earlier to 0.9.0
0.9.0 moves to Python 3.12 and discord.py 2.x, so the bot's environment has to be rebuilt once:
1. Install Python 3.12 and pipenv as described in [Installing Python 3.12 and pipenv](#installing-python-312-and-pipenv).
2. Rebuild the environment:
   ```
   cd /home/steam/pavlov-bot
   git pull
   pipenv --rm
   pipenv --python 3.12 sync
   ```
3. Make sure **Message Content Intent** is enabled for your bot in the developer portal (see above).
4. If you use `;maps` / `;anyoneplaying` map names, add `apiPATH` and `apiKEY` to config.json (or `MODIO_API_KEY` to `.env`).
5. Update `ExecStart` in your systemd service to `/home/steam/.local/bin/pipenv run python run.py` (replace `python3.8`), then `systemctl daemon-reload` and `systemctl restart pavlov-bot`.

To roll back: `git checkout v0.8.0`, then `pipenv --rm && pipenv --python 3.9 sync`.


# Roles and permissions
The bot has 4 permission levels:
* Everyone (can run ;servers, ;serverinfo, ;players, ;playersinfo ;batch)
* Captain (can run Everyone commands plus ;switchmap, ;resetsnd, ;switchteam, ;rotatemap)
* Mod (can run Captain commands plus ;ban, ;unban, ;kick)
* Admin (can do everything)

## Administration of permissions
* Admins are defined in servers.json all other groups are configured using discord roles. 
* Roles need to be setup in discord using the following format {role name}-{server} where Role names are (Mod,Captain,Banned) and server is as returned by ;server command. Eg: Mod-testserver or Captain-rush
* There is a set of "super" roles defined that allow Captain or Mod permissions for all servers controlled by the bot. These are granted by membership to the discord roles of "Captain-bot" and "Mod-bot"


## Advanced bot functions
In addition to the implemented RCON commands, the bot has a few advanced functions:
* Aliases as defined in aliases.json file allow UGC###/SteamID for maps and players to be called with easy to remember aliases. ``;aliases`` will list player and map aliases defined. ``;teams`` will list teams defined with ``;teams <teamname>`` providing list of players
* Team managment commands (``;ringer add, ;ringer delete, ;ringer reset``) allow dynamic addition of temporary players to teams defined in aliases.json. ``;teamsetup`` allows for quick creation of ad-hoc teams using an empty team name defined in aliases.json
* ``;teamsetup player1,player2,player3,player4,player5 <team alias>`` will allow for quick ad-hoc team creation. Make a pair of blank teams in aliases.json to fill with players. 
* ``;matchsetup <CT Team> <T Team> <server>`` using the teams setup in aliases.json and with team management commands will push players to the correct teams in game, pause 10 seconds then issue ResetSND
* ``;anyoneplaying`` will give a summary report of all servers controlled by the bot
* ``;custom "<command string>" <server>`` will pass the command string along to RCON and presents back whatever data is returned (if any). This is useful for maps with rcon interfaces
* If you have a server called "default", you can omit the server name from commands. To set a different default server name, set `server_name` key in config.json
* ``;flush <server>`` will randomly pick a player who isn't in aliases.json and kick them from the server to make room for a registered player. 
* ``;command <command_name>`` will allow you to execute pre-defined commandline commands in commands.json on the local server running the bot. Useful for automation of things like starting and stopping pavlovserver instances or clearing disk space on server full of maps. 
* ``;repeat <full pavlov-bot command> <number>`` will issue the requested pavlov-bot command requested number of times up to 100. Useful for making a pile of nades or something. 
* Command shortcuts: `;switchmap` can be shortened to `;map` and `;rotatemap` can be shortened to `;next`
* `;switchmap` command can accept either map aliases, UGC### or full URLs from workshop like "https://steamcommunity.com/sharedfiles/filedetails/?id=1664873782"
* A set of commands which can apply to an individual player, a team or all players: ``;giveitem``, ``;slap``, ``;kill``, ``;switchplayerskins`` and ``;givecash``. These can take either an alias/steamID/q-questname, the keyword "all" or the keywords "teamblue/teamred/team0/team1" to apply command to an individual player, all players, or players on a team. 
##Polling features 
Pavlov-bot now has the ability to constantly poll servers looking for players or conditions and either take actions or make discord posts. This is configured using polling.json (see example file)
* Player polling: Monitors servers looking for players. Posts to Discord channels when player count hits low, med and high numbers and can ping roles.
* Autobalance: Designed primarly for PUSH servers, this feature monitors the scoreboard for team killers and kicks or bans at your tolerance limit. Watches player count for the two teams and when enough players are present and the teams are unbalanced, forces players from high count team to low to keep games numerically balanced.   
* Daily map shuffle (`"type": "mapshuffle"`): once a day at `shuffle_time` (**UTC**, HH:MM) it replaces each server's map rotation with maps picked at random from the map aliases in aliases.json, then posts the new rotation to `polling_channel`.
  * Only aliases that point at workshop maps (`UGC…`) are picked; list any to skip in `exclude_aliases`.
  * Every map currently in the rotation is removed, including stock maps. New maps are added first and old ones removed afterwards, so the rotation is never empty; if the server rejects an add, nothing is removed.
  * `map_count` (default 6), `game_mode` (default `PUSH`), `avoid_repeats` (default true: don't pick today's maps again when there are enough others), `dry_run` (default false: post what would change without changing it).
  * If the bot is offline at `shuffle_time`, that day is skipped.
  * `;shufflemaps <job> [server] [dry]` runs a job immediately (moderator or above). `<job>` is the job's name in polling.json, e.g. `dailymaps`. Without a server it uses `default_server` from config.json; use `all` for every server in the job. Add `dry` to preview the picks first, e.g. `;shufflemaps dailymaps dry`.

## Quest IDs and maps 

Since quest IDs and maps are handled as strings we cannot easily distinguish them from aliases.    
Therefore, if you want to do a player action (ban, kick, giveitem, etc) for players *who aren't in aliases.json* then Quest IDs have to be entered with a `q-` prefix.
For example, you want to ban player "annoying" who isn't in your aliases file ``;ban q-annoying <server>`` but if you want to give cash to player "dude" who is in your aliases.json file ``;givecash 1000 dude <server>`` 

**IMPORTANT**: Do not use the `q-` in the aliases file!  QuestIDs in aliases file need to be quoted (e.g. ``"nickalready": "nickalready",``)

Quest maps need to be entered into the aliases.json file for them to work at all. Can either be a 1 to 1 (eg ``"mapname": "mapname",``) or might as well make a short alias (``"shortname": "mapname",``). 

# Known issues with Rcon that bot can't fix
* After a ResetSND command is issued to pavlovserver the very first round can release the players before the countdown is complete. Also on occasion there have been noted CT/T side switches prior to round 9.
  
* Issuing a ``ResetSND`` command to RCON very quickly after a ``SwitchTeam`` command can result in oddities like extra death count in scoreboard or weapons or SND bomb not getting removed from player. 
