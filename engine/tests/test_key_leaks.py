"""A pasted key goes to its own service and the Keychain, and nowhere else (security review,
30 Dec 2026). Each test pastes a fake key, then looks for it in everything the engine writes:
the log (at its most talkative), the database, the raw files, the exports, temporary files and
every message to the window."""

from __future__ import annotations

import base64
import gzip
import io
import logging
import zipfile
from pathlib import Path

import httpx
import keyring
import keyring.errors
import pytest
import respx

from tearsheet import config
from tearsheet.http import KEY_HOSTS, HttpClient, HTTPFailure, without_key
from tests.conftest import MemoryKeyring
from tests.test_protocol import run
from tests.test_setup_checks import bars, key_harness

# Made up. Odd enough never to turn up by chance.
FAKE = "FAKEkey7Qz9Xw3Lm5Rt8Vb2Nc6Hd4Jf1"
OLD = "OLDfake2Bn7Yt4Gk9Ws6Pq3Zx8Cv5Mj1"
FRED_OK = {"observations": [{"date": "2026-11-04", "value": "4.9"}]}

# What the service answers. The refusals repeat the key back, as a careless service might.
REPLIES = {
    "accepted": lambda service: {
        "return_value": httpx.Response(200, json=FRED_OK if service == "fred" else bars())
    },
    "refused": lambda service: {
        "return_value": httpx.Response(
            400 if service == "fred" else 401, json={"error_message": f"api_key {FAKE} is invalid"}
        )
    },
    "refused with 200": lambda service: {
        "return_value": httpx.Response(
            200, json={"status": "ERROR", "Note": FAKE, "error": f"Unknown API Key {FAKE}"}
        )
    },
    "offline": lambda service: {"side_effect": httpx.ConnectError(f"no route for {FAKE}")},
    "sent elsewhere": lambda service: {
        "return_value": httpx.Response(302, headers={"location": f"https://evil.test/?k={FAKE}"})
    },
}


class LockedKeyring(MemoryKeyring):
    """A locked Keychain: nothing is read, saved or removed."""

    def get_password(self, service, username):
        raise keyring.errors.KeyringLocked("(-25308, 'Unknown Error')")

    def set_password(self, service, username, password):
        raise keyring.errors.KeyringLocked("(-128, 'Keychain Access Denied')")


class HalfKeyring(MemoryKeyring):
    """The Keychain library's own way to fail: the old key is gone before the new one is refused."""

    def __init__(self, refusals: int = 1):
        super().__init__()
        self.refusals = refusals

    def set_password(self, service, username, password):
        self.store.pop((service, username), None)
        if self.refusals:
            self.refusals -= 1
            raise keyring.errors.PasswordSetError("(-25299, 'Unknown Error')")
        super().set_password(service, username, password)


def _bytes_of(name: str, data: bytes):
    """A file's bytes, and what is packed inside it."""
    yield name, data
    if data[:2] == b"\x1f\x8b":
        yield f"{name} (unpacked)", gzip.decompress(data)
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as box:
            for inner in box.namelist():
                yield f"{name}!{inner}", box.read(inner)


def places_holding(key: str, folder: Path, messages: list, *extra: tuple[str, bytes]) -> list[str]:
    found = []
    files = [(str(p.relative_to(folder)), p.read_bytes()) for p in folder.rglob("*") if p.is_file()]
    for name, data in [*files, *extra, ("messages", repr(messages).encode())]:
        found += [where for where, inside in _bytes_of(name, data) if key.encode() in inside]
    return found


@pytest.fixture
def engine_log(tmp_path):
    """The engine's standard error as the app keeps it: every logger, down to debug, with
    tracebacks, in logs/engine.log."""
    path = tmp_path / "data" / "logs" / "engine.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root, level = logging.getLogger(), logging.getLogger().level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield path
    root.removeHandler(handler)
    root.setLevel(level)
    handler.close()


def _paste(tmp_path, service: str, reply: dict) -> tuple[dict, list, bytes, list]:
    """Paste FAKE for `service` as the window does, with the service answering `reply`, then
    export everything. Returns the answer, all messages, the export's bytes and the requests."""
    h = key_harness(tmp_path)

    async def go():
        with respx.mock(assert_all_called=False) as net:
            net.route().mock(**reply)
            # Alpha Vantage's key is saved without a call; the other two are checked first.
            method = "set_key" if service == "alphavantage" else "check_key"
            answer = await h.call(method, {"service": service, "key": f"  {FAKE}\n"})
            await h.call("get_settings", {}, id_=2)
            exported = await h.call("export_all", {}, id_=3)
            return answer, exported, [c.request for c in net.calls]

    answer, exported, requests = run(go())
    data = base64.b64decode(exported["result"]["data_base64"])
    h.server.close()
    return answer, h.messages, data, requests


@pytest.mark.parametrize("reply", REPLIES)
@pytest.mark.parametrize("service", config.KEY_SERVICES)
def test_a_pasted_key_is_found_nowhere_whatever_the_service_answers(
    tmp_path, engine_log, service, reply
):
    config.set_key(service, OLD)

    answer, messages, export, requests = _paste(tmp_path, service, REPLIES[reply](service))

    for key in (FAKE, OLD):
        assert places_holding(key, tmp_path, messages, ("export.xlsx", export)) == []
    hosts = {r.url.host for r in requests}
    if service == "alphavantage":
        assert hosts == set()  # saved as it is: no reply can matter
    else:
        assert hosts == {{"massive": "api.massive.com", "fred": "api.stlouisfed.org"}[service]}
    works = reply == "accepted" or service == "alphavantage"
    assert ("result" in answer) == works
    # A key that didn't work never takes the old one's place.
    assert config.get_key(service) == (FAKE if works else OLD)
    if not works:
        assert answer["error"]["data"]["code"] in ("KEY_REJECTED", "SERVICE_UNREACHABLE")
        assert answer["error"]["message"]


@pytest.mark.parametrize("service", config.KEY_SERVICES)
def test_a_locked_keychain_leaks_nothing_and_keeps_the_old_key(tmp_path, engine_log, service):
    backend = LockedKeyring()
    backend.store[("Tearsheet", service)] = OLD
    keyring.set_keyring(backend)

    answer, messages, export, _ = _paste(tmp_path, service, REPLIES["accepted"](service))

    # The old key works still, but it couldn't be read, so the message only says it may be gone.
    assert answer["error"]["data"]["code"] == "KEY_LOST"
    assert "Unlock your Mac's Keychain" in answer["error"]["message"]
    assert backend.store == {("Tearsheet", service): OLD}
    for key in (FAKE, OLD):
        assert places_holding(key, tmp_path, messages, ("export.xlsx", export)) == []


@pytest.mark.parametrize("service", config.KEY_SERVICES)
def test_a_save_that_fails_halfway_puts_the_old_key_back(tmp_path, engine_log, service):
    backend = HalfKeyring(refusals=1)
    backend.store[("Tearsheet", service)] = OLD
    keyring.set_keyring(backend)

    answer, messages, export, _ = _paste(tmp_path, service, REPLIES["accepted"](service))

    assert answer["error"]["data"]["code"] == "KEY_NOT_SAVED"
    assert "Your old key is still there." in answer["error"]["message"]
    assert config.get_key(service) == OLD
    assert places_holding(FAKE, tmp_path, messages, ("export.xlsx", export)) == []


def test_when_the_old_key_cant_be_put_back_either_the_message_says_so(tmp_path):
    backend = HalfKeyring(refusals=2)
    backend.store[("Tearsheet", "fred")] = OLD
    keyring.set_keyring(backend)
    answer, *_ = _paste(tmp_path, "fred", REPLIES["accepted"]("fred"))
    assert answer["error"]["data"]["code"] == "KEY_LOST"
    assert "may need to be pasted again too" in answer["error"]["message"]


@pytest.mark.parametrize("refusal", ["KeyringLocked", "PasswordSetError"])
def test_an_old_key_that_couldnt_be_read_is_never_promised(refusal):
    """macOS can refuse the read, let the old key be removed, then refuse the new one."""

    class Refuses(MemoryKeyring):
        def get_password(self, service, username):
            raise keyring.errors.KeyringLocked("(-128, 'Keychain Access Denied')")

        def set_password(self, service, username, password):
            self.store.pop((service, username), None)
            raise getattr(keyring.errors, refusal)("(-128, 'Keychain Access Denied')")

    backend = Refuses()
    backend.store[("Tearsheet", "massive")] = OLD
    keyring.set_keyring(backend)
    with pytest.raises(config.KeyNotSaved) as refused:
        config.set_key("massive", FAKE)
    assert backend.store == {}
    assert refused.value.old_lost
    assert "still there" not in str(refused.value)
    assert FAKE not in str(refused.value)


def test_a_slow_check_never_replaces_a_key_pasted_after_it(tmp_path):
    import asyncio

    h = key_harness(tmp_path)
    first_waits = asyncio.Event()

    async def answer(request):
        if OLD in request.headers["authorization"]:
            await first_waits.wait()
        return httpx.Response(200, json=bars())

    async def go():
        with respx.mock:
            respx.route().mock(side_effect=answer)
            slow = asyncio.create_task(h.call("check_key", {"service": "massive", "key": OLD}))
            await asyncio.sleep(0.05)
            newer = await h.call("check_key", {"service": "massive", "key": FAKE}, id_=2)
            first_waits.set()
            return await slow, newer

    slow, newer = run(go())
    assert "result" in newer
    assert slow["error"]["data"]["code"] == "KEY_CANCELLED"
    assert config.get_key("massive") == FAKE
    h.server.close()


@pytest.mark.parametrize(
    ("then", "params", "kept"),
    [
        ("cancel_key_check", {}, OLD),  # Cancel: the old key stays
        ("check_key", {"key": "not a key"}, FAKE),  # nothing usable: the first check goes on
    ],
)
@pytest.mark.parametrize("pause", [0, 0.05])
def test_what_happens_to_a_key_still_being_checked(tmp_path, then, params, kept, pause):
    """With no pause, the second message is read before the check has made its call."""
    import asyncio

    h = key_harness(tmp_path)
    config.set_key("massive", OLD)
    waits = asyncio.Event()

    async def answer(request):
        await waits.wait()
        return httpx.Response(200, json=bars())

    async def go():
        with respx.mock:
            respx.route().mock(side_effect=answer)
            checking = asyncio.create_task(h.call("check_key", {"service": "massive", "key": FAKE}))
            await asyncio.sleep(pause)
            await h.call(then, {"service": "massive", **params}, id_=2)
            waits.set()
            return await checking

    reply = run(go())
    assert config.get_key("massive") == kept
    assert ("result" in reply) == (kept == FAKE)
    h.server.close()


@pytest.mark.parametrize("service", config.KEY_SERVICES)
@pytest.mark.parametrize("url", ["https://evil.test/x", "http://{host}/x", "https://{host}:444/x"])
def test_a_key_is_sent_only_to_its_own_service_over_https(rawstore, settings, service, url):
    async def go():
        with respx.mock(assert_all_called=False) as net:
            net.route().mock(return_value=httpx.Response(200, json={}))
            async with HttpClient(rawstore, "r", settings=settings) as http:
                with pytest.raises(HTTPFailure, match="the key wasn't sent"):
                    await http.fetch(
                        service, url.format(host=KEY_HOSTS[service]), kind="t", params={"k": "v"}
                    )
            return net.calls.call_count

    assert run(go()) == 0


@pytest.mark.parametrize(
    "written",
    [
        "ab/cd+ef=12345678",
        r"ab\/cd+ef=12345678",
        "ab%2Fcd%2Bef%3D12345678",
        "ab%2fcd%2bef%3d12345678",
    ],
)
def test_a_repeated_key_is_taken_out_however_it_is_written(written):
    body = f'{{"error": "bad key {written}"}}'.encode()
    assert without_key(body, "ab/cd+ef=12345678") == b'{"error": "bad key [key]"}'


def test_the_connection_librarys_debug_lines_are_never_written(engine_log):
    """They hold whole headers, and come from loggers below "httpcore"."""
    import httpcore  # noqa: F401

    for name in ("httpcore.connection", "httpcore.http11", "httpcore.http2"):
        logging.getLogger(name).debug("send_request_headers %s", FAKE)
    assert FAKE not in engine_log.read_text()


@pytest.mark.parametrize("reply", REPLIES)
def test_alpha_vantages_key_in_an_address_never_reaches_the_log_or_the_store(
    tmp_path, engine_log, rawstore, settings, reply
):
    """Its key can only go in the address, so the address is what must be cleaned."""

    async def go():
        with respx.mock:
            respx.route().mock(**REPLIES[reply]("alphavantage"))
            async with HttpClient(
                rawstore, "r", settings=settings, sleep=lambda s: _nothing()
            ) as http:
                try:
                    await http.fetch(
                        "alphavantage",
                        "https://www.alphavantage.co/query",
                        kind="t",
                        params={"function": "X", "apikey": FAKE},
                    )
                except HTTPFailure as exc:
                    return str(exc)
        return ""

    message = run(go())
    assert FAKE not in message
    assert places_holding(FAKE, tmp_path, []) == []


async def _nothing() -> None:
    return None


@pytest.mark.parametrize(
    "bad", ["two words", "tab\tinside", "line\nbreak", "smart’quote", "x" * 600]
)
def test_something_that_cant_be_a_key_is_refused_without_repeating_it(tmp_path, engine_log, bad):
    h = key_harness(tmp_path)
    config.set_key("massive", OLD)
    with respx.mock(assert_all_called=False) as net:
        checked = run(h.call("check_key", {"service": "massive", "key": bad}))
        saved = run(h.call("set_key", {"service": "massive", "key": bad}))
        assert net.calls.call_count == 0
    for answer in (checked, saved):
        assert answer["error"]["data"]["code"] == "KEY_MALFORMED"
        assert "doesn't look like a key" in answer["error"]["message"]
        assert bad not in str(answer)
    assert config.get_key("massive") == OLD
    h.server.close()


def test_the_search_finds_a_key_that_is_there(tmp_path):
    """The check on the check: each hiding place is really looked in."""
    (tmp_path / "engine.log").write_text(f"GET ?apikey={FAKE}")
    (tmp_path / "raw.gz").write_bytes(gzip.compress(FAKE.encode()))
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("sheet.xml", f"<t>{FAKE}</t>")
    found = places_holding(FAKE, tmp_path, [{"m": FAKE}], ("export.xlsx", box.getvalue()))
    assert sorted(found) == ["engine.log", "export.xlsx!sheet.xml", "messages", "raw.gz (unpacked)"]


@pytest.mark.parametrize(
    ("asked_for", "used"),
    [
        (None, "keyring.backends.macOS"),
        ("keyrings.alt.file.PlaintextKeyring", "keyring.backends.macOS"),
        ("keyring.backends.fail.Keyring", "keyring.backends.macOS"),
        # Keeps nothing: how a hidden test build stays off the real Keychain.
        ("keyring.backends.null.Keyring", "keyring.backends.null"),
    ],
)
def test_keys_never_go_to_another_keyring_the_user_has_set(monkeypatch, asked_for, used):
    """PYTHON_KEYRING_BACKEND or keyringrc.cfg can name a plain text file."""
    if asked_for:
        monkeypatch.setenv("PYTHON_KEYRING_BACKEND", asked_for)
    else:
        monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)
    monkeypatch.setattr(keyring.core, "_keyring_backend", None)
    monkeypatch.setattr(config.sys, "platform", "darwin")
    config._use_the_keychain()  # chooses; reads and writes nothing
    assert type(keyring.core._keyring_backend).__module__ == used
