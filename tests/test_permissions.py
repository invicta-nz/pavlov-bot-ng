"""Permission checks and ;ban/;unban all, with fake Discord users and servers."""
import asyncio
from types import SimpleNamespace

import pytest

import bot.cogs.pavlov_mod as pavlov_mod
import bot.utils.pavlov as pavlov

SERVERS = {"push1": {"admins": [1]}, "push2": {"admins": []}, "snd": {"admins": []}}


class FakeServers:
    def get(self, name):
        return SERVERS[name]

    def get_names(self, group=None):
        return list(SERVERS)

    def get_servers(self, group=None):
        return SERVERS


class Ctx:
    def __init__(self, user_id, roles=None, dm=False):
        self.author = SimpleNamespace(id=user_id, name="tester", discriminator="0")
        if not dm:
            self.author.roles = [SimpleNamespace(name=r) for r in (roles or [])]
        self.batch_exec = False
        self.sent = []

    async def send(self, **kw):
        self.sent.append(kw["embed"])


@pytest.fixture(autouse=True)
def fake_servers(monkeypatch):
    monkeypatch.setattr(pavlov, "servers", FakeServers())
    monkeypatch.setattr(pavlov_mod, "servers", FakeServers())


def run(coro):
    return asyncio.run(coro)


# --- DMs (no roles) ----------------------------------------------------------


def test_dm_non_admin_is_refused_instead_of_crashing():
    ctx = Ctx(user_id=99, dm=True)
    assert run(pavlov.check_perm_captain(ctx, "push2")) is False
    assert run(pavlov.check_perm_moderator(ctx, "push2")) is False
    assert "only for" in ctx.sent[-1].description


def test_dm_admin_still_allowed():
    ctx = Ctx(user_id=1, dm=True)  # admin of push1 in servers.json
    assert run(pavlov.check_perm_moderator(ctx, "push1")) is True


def test_roles_still_work_in_a_server():
    assert run(pavlov.check_perm_moderator(Ctx(99, roles=["Mod-push2"]), "push2")) is True
    assert run(pavlov.check_perm_moderator(Ctx(99, roles=["Mod-push2"]), "snd", sub_check=True)) is False
    assert run(pavlov.check_perm_captain(Ctx(99, roles=["Captain-bot"]), "snd")) is True


# --- ;ban all / ;unban all -------------------------------------------------------


@pytest.fixture
def rcon(monkeypatch):
    calls = []

    async def fake_exec(ctx, server, command):
        calls.append((server, command))
        return {"UniqueID": command.split()[1], "Successful": True}, None

    monkeypatch.setattr(pavlov_mod, "exec_server_command", fake_exec)
    return calls


@pytest.mark.parametrize("command", ["ban", "unban"])
def test_all_with_no_moderator_rights_gives_one_message_and_no_crash(rcon, command):
    cog = pavlov_mod.PavlovMod(bot=None)
    ctx = Ctx(user_id=99, roles=[])
    run(getattr(cog, command).callback(cog, ctx, "76561198000000000", "all"))
    assert rcon == []
    assert len(ctx.sent) == 1 and "only for Moderators" in ctx.sent[0].description


@pytest.mark.parametrize("command,verb", [("ban", "Ban"), ("unban", "Unban")])
def test_all_acts_only_on_moderated_servers_without_extra_messages(rcon, command, verb):
    cog = pavlov_mod.PavlovMod(bot=None)
    ctx = Ctx(user_id=99, roles=["Mod-snd"])
    run(getattr(cog, command).callback(cog, ctx, "76561198000000000", "all"))
    assert rcon == [("snd", f"{verb} 76561198000000000")]
    assert len(ctx.sent) == 1 and "snd" in ctx.sent[0].title


def test_ban_all_as_super_moderator_hits_every_server(rcon):
    cog = pavlov_mod.PavlovMod(bot=None)
    ctx = Ctx(user_id=99, roles=["Mod-bot"])
    run(cog.ban.callback(cog, ctx, "76561198000000000", "all"))
    assert [s for s, _ in rcon] == ["push1", "push2", "snd"]
