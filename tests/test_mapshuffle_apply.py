"""The map shuffle's RCON side, run against a fake Pavlov server."""
import asyncio
from types import SimpleNamespace

import pytest

import bot.cogs.polling as polling_cog
from bot.utils.mapshuffle import mapshuffle_settings

POOL = {f"map{i}": f"UGC{1000 + i}" for i in range(10)}
JOB = {"type": "mapshuffle", "servers": ["push1", "push2"], "shuffle_time": "05:00", "polling_channel": 123}


class FakeServer:
    """Minimal Pavlov map rotation over RCON; records every command it receives."""

    def __init__(self, rotation, reject=(), reply_ok=None):
        self.rotation = list(rotation)  # [(map_id, mode)]
        self.log = []
        self.reject = set(reject)  # map_ids whose add/remove the server refuses
        self.reply_ok = reply_ok or (lambda ok: {"Successful": ok})
        self.closed = 0

    async def exec(self, ctx, server, command):
        self.log.append(command)
        name, *args = command.split()
        if name == "MapList":
            data = {"MapList": [{"MapId": m, "GameMode": gm} for m, gm in self.rotation]}
        elif name == "AddMapRotation":
            ok = args[0] not in self.reject
            if ok:
                self.rotation.append((args[0], args[1]))
            data = self.reply_ok(ok)
        elif name == "RemoveMapRotation":
            ok = args[0] not in self.reject and (args[0], args[1]) in self.rotation
            if ok:
                self.rotation.remove((args[0], args[1]))
            data = self.reply_ok(ok)
        else:
            raise AssertionError(command)
        return data, self

    async def close(self):
        self.closed += 1


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(polling_cog.aliases, "get_maps", lambda: POOL)
    monkeypatch.setattr(polling_cog, "RCON_COMMAND_PAUSE", 0)
    sent = []

    class Channel:
        async def send(self, **kw):
            sent.append(kw["embed"])

    fake_bot = SimpleNamespace(get_channel=lambda cid: Channel())
    return SimpleNamespace(cog=polling_cog.Polling(fake_bot), sent=sent, monkeypatch=monkeypatch)


def use(env, server):
    env.monkeypatch.setattr(polling_cog, "exec_server_command", server.exec)
    return server


def run(coro):
    return asyncio.run(coro)


SETTINGS = mapshuffle_settings(JOB)


def test_adds_all_new_maps_before_removing_any(env):
    srv = use(env, FakeServer([("datacenter", "SND"), ("UGC1000", "PUSH"), ("UGC1001", "PUSH")]))
    embed = run(env.cog.run_map_shuffle("push1", SETTINGS))
    cmds = [c.split()[0] for c in srv.log]
    last_add = max(i for i, c in enumerate(cmds) if c == "AddMapRotation")
    first_remove = min(i for i, c in enumerate(cmds) if c == "RemoveMapRotation")
    assert last_add < first_remove
    assert cmds[-1] == "MapList"  # result is checked
    assert len(srv.rotation) == 6 and all(mode == "PUSH" for _, mode in srv.rotation)
    assert ("datacenter", "SND") not in srv.rotation  # stock maps removed too
    assert srv.closed == 1
    assert "Warnings" not in [f.name for f in embed.fields]


def test_failed_add_removes_nothing(env):
    srv = use(env, FakeServer([("UGC1000", "PUSH")], reject={f"UGC{1000 + i}" for i in range(1, 10)}))
    embed = run(env.cog.run_map_shuffle("push1", SETTINGS))
    assert not any(c.startswith("RemoveMapRotation") for c in srv.log)
    assert ("UGC1000", "PUSH") in srv.rotation
    assert "stopped" in embed.title
    assert srv.closed == 1


def test_unexpected_reply_is_treated_as_failure(env):
    srv = use(env, FakeServer([("UGC1000", "PUSH")], reply_ok=lambda ok: "OK"))
    run(env.cog.run_map_shuffle("push1", SETTINGS))
    assert not any(c.startswith("RemoveMapRotation") for c in srv.log)


def test_dry_run_changes_nothing(env):
    srv = use(env, FakeServer([("UGC1000", "PUSH")]))
    embed = run(env.cog.run_map_shuffle("push1", SETTINGS, dry_run=True))
    assert srv.log == ["MapList"]
    assert "dry run" in embed.title
    assert srv.closed == 1


def test_mismatched_result_is_reported(env):
    class Sticky(FakeServer):  # claims success but keeps the old map
        async def exec(self, ctx, server, command):
            if command.startswith("RemoveMapRotation"):
                self.log.append(command)
                return {"Successful": True}, self
            return await super().exec(ctx, server, command)

    use(env, Sticky([("UGC1000", "PUSH")]))
    embed = run(env.cog.run_map_shuffle("push1", SETTINGS))
    warnings = [f.value for f in embed.fields if f.name == "Warnings"]
    assert warnings and "doesn't match" in warnings[0]


def test_scheduled_loop_posts_to_channel(env):
    use(env, FakeServer([("UGC1000", "PUSH")]))
    calls = []

    def fake_delay(shuffle_time, now=None):
        calls.append(shuffle_time)
        if len(calls) > 1:
            raise asyncio.CancelledError  # stop after one run
        return 0

    env.monkeypatch.setattr(polling_cog, "next_run_delay", fake_delay)
    with pytest.raises(asyncio.CancelledError):
        run(env.cog.mapshuffle_loop(JOB, "push1", "dailymaps"))
    assert len(env.sent) == 1 and "push1" in env.sent[0].title


def test_scheduled_loop_reports_unreachable_server(env):
    async def refuse(ctx, server, command):
        raise ConnectionRefusedError

    env.monkeypatch.setattr(polling_cog, "exec_server_command", refuse)
    calls = []

    def fake_delay(shuffle_time, now=None):
        calls.append(1)
        if len(calls) > 1:
            raise asyncio.CancelledError
        return 0

    env.monkeypatch.setattr(polling_cog, "next_run_delay", fake_delay)
    with pytest.raises(asyncio.CancelledError):
        run(env.cog.mapshuffle_loop(JOB, "push1", "dailymaps"))
    assert "failed" in env.sent[0].title


# --- ;shufflemaps ----------------------------------------------------------


class Ctx:
    def __init__(self):
        self.batch_exec = False
        self.sent = []

    async def send(self, **kw):
        self.sent.append(kw["embed"])


DEFAULT = polling_cog.config.default_server  # what config.json's default_server was at import


def cmd_env(env, allowed=("push1", "push2", DEFAULT)):
    jobs = {
        "dailymaps": JOB,
        "withdefault": dict(JOB, servers=[DEFAULT, "push2"]),
        "playerpoll": {"type": "player"},
    }

    class Polls:
        PollingSettingsNotFoundError = KeyError

        def get(self, name):
            return jobs[name]

    async def perm(ctx, server):
        return server in allowed

    env.monkeypatch.setattr(polling_cog, "polling", Polls())
    env.monkeypatch.setattr(polling_cog, "check_perm_moderator", perm)
    return env.cog.shufflemaps.callback


def test_command_unknown_or_wrong_type_job(env):
    cmd = cmd_env(env)
    for job in ("nope", "playerpoll"):
        ctx = Ctx()
        run(cmd(env.cog, ctx, job))
        assert "No `mapshuffle` job" in ctx.sent[0].description


def test_command_server_must_belong_to_job(env):
    cmd = cmd_env(env)
    ctx = Ctx()
    run(cmd(env.cog, ctx, "dailymaps", "otherserver"))
    assert "isn't one of" in ctx.sent[0].description


def test_command_without_server_uses_default_server(env):
    use(env, FakeServer([("UGC1000", "PUSH")]))
    cmd = cmd_env(env)
    ctx = Ctx()
    run(cmd(env.cog, ctx, "withdefault"))  # server_name left at its default
    assert [e.title for e in ctx.sent] == [f"Map shuffle on `{DEFAULT}`"]


def test_command_dry_without_server_previews_default_server(env):
    srv = use(env, FakeServer([("UGC1000", "PUSH")]))
    cmd = cmd_env(env)
    ctx = Ctx()
    run(cmd(env.cog, ctx, "withdefault", "dry"))
    assert [e.title for e in ctx.sent] == [f"Map shuffle on `{DEFAULT}` (dry run, nothing changed)"]
    assert srv.log == ["MapList"]


def test_command_default_server_not_in_job(env):
    cmd = cmd_env(env)
    ctx = Ctx()
    run(cmd(env.cog, ctx, "dailymaps"))  # job has push1/push2, not the default server
    assert "isn't one of" in ctx.sent[0].description


def test_command_all_dry_runs_every_job_server(env):
    srv = use(env, FakeServer([("UGC1000", "PUSH")]))
    cmd = cmd_env(env)
    ctx = Ctx()
    run(cmd(env.cog, ctx, "dailymaps", "all", "dry"))
    assert len(ctx.sent) == 2 and all("dry run" in e.title for e in ctx.sent)
    assert set(srv.log) == {"MapList"}


def test_command_all_skips_servers_without_permission(env):
    use(env, FakeServer([("UGC1000", "PUSH")]))
    cmd = cmd_env(env, allowed=("push2",))
    ctx = Ctx()
    run(cmd(env.cog, ctx, "dailymaps", "ALL"))
    assert [e.title for e in ctx.sent] == ["Map shuffle on `push2`"]
