import json
from datetime import datetime

import pytest

from mcyt.auth.store import Account, add_account, resolve, validate_alias
from mcyt.config import Limits, parse_toolsets
from mcyt.errors import AccountError, QuotaError, from_http_error
from mcyt.safety import quota
from mcyt.tools._util import iso_seconds, uploads_playlist


def test_quota_charges_and_refuses_over_limit():
    lim = Limits(units=120)
    assert quota.charge("p", "videos.update", lim) == 50
    assert quota.charge("p", "videos.update", lim) == 50
    with pytest.raises(QuotaError, match="resets at"):
        quota.charge("p", "videos.update", lim)
    assert quota.used("p") == 100


def test_upload_and_search_have_own_buckets():
    lim = Limits(units=10, uploads=1)
    quota.charge("p", "videos.insert", lim)
    assert quota.used("p", "uploads") == 1 and quota.used("p", "units") == 0
    with pytest.raises(QuotaError):
        quota.charge("p", "videos.insert", lim)
    quota.charge("p", "search.list", lim)
    assert quota.used("p", "searches") == 1


def test_projects_are_separate():
    lim = Limits(units=50)
    quota.charge("a", "videos.update", lim)
    quota.charge("b", "videos.update", lim)


def test_reset_is_pacific_midnight():
    r = quota.next_reset(datetime(2026, 12, 11, 23, 30, tzinfo=quota.PT))
    assert (r.year, r.month, r.day, r.hour) == (2026, 12, 12, 0)


def test_unknown_method_has_no_cost():
    with pytest.raises(KeyError):
        quota.cost("videos.fly")


def test_iso_durations():
    assert iso_seconds("PT1M5S") == 65
    assert iso_seconds("PT1H") == 3600
    assert iso_seconds("P1DT1S") == 86401
    assert iso_seconds("P0D") == 0
    assert iso_seconds("") == 0


def test_uploads_playlist():
    assert uploads_playlist("UCabc") == "UUabc"


def test_aliases():
    assert validate_alias(" Main ") == "main"
    for bad in ("", "a b", "-x", "x" * 33, "ünï"):
        with pytest.raises(AccountError):
            validate_alias(bad)


def test_resolve_by_alias_or_id_never_guesses():
    with pytest.raises(AccountError, match="No channels"):
        resolve("main")
    add_account(Account("main", "UC1"), "{}")
    add_account(Account("second", "UC2"), "{}")
    assert resolve("MAIN").channel_id == "UC1"
    assert resolve("UC2").alias == "second"
    with pytest.raises(AccountError, match="Known aliases: main, second"):
        resolve("third")
    with pytest.raises(AccountError, match="already added"):
        add_account(Account("dup", "UC1"), "{}")


def test_toolsets():
    assert parse_toolsets("") == ("core",)
    assert "live" in parse_toolsets("all")
    with pytest.raises(ValueError):
        parse_toolsets("core,nope")


class _Resp(dict):
    status = 403


class _HttpErr(Exception):
    def __init__(self, reason):
        self.resp = _Resp()
        self.content = json.dumps({"error": {"message": "nope", "errors": [{"reason": reason}]}}).encode()


def test_error_hints():
    e = from_http_error(_HttpErr("quotaExceeded"), "main")
    assert isinstance(e, QuotaError) and "midnight Pacific" in str(e)
    assert "mcyt auth add main" in str(from_http_error(_HttpErr("insufficientPermissions"), "main"))
    assert "In production" in str(from_http_error(Exception("invalid_grant: Token has been expired"), "main"))


def test_export_import_moves_logins(tmp_path, monkeypatch, channel):
    from mcyt.auth.store import export_bundle, import_bundle, load_accounts, load_token

    (tmp_path / "cfg" / "client_secret.json").write_text('{"installed": {"client_id": "x"}}')
    line = export_bundle()
    monkeypatch.setenv("MCYT_CONFIG_DIR", str(tmp_path / "server"))
    assert load_accounts() == {}
    assert import_bundle(line) == ["main"]
    assert load_token("main") == '{"token": "x"}' and load_accounts()["main"].channel_id.startswith("UC")
    assert (tmp_path / "server" / "client_secret.json").stat().st_mode & 0o777 == 0o600


def test_auth_remove_keeps_the_google_login_unless_asked(monkeypatch):
    """The server imports the laptop's login; revoking by default would sign it out too."""
    import json

    from mcyt.auth import store
    from mcyt.safety.state import db

    revoked = []
    monkeypatch.setattr(store, "revoke_token", revoked.append)
    for alias in ("a", "b"):
        store.add_account(store.Account(alias=alias, channel_id="UC" + alias, title=alias), json.dumps({"token": "t"}))
    db().execute("INSERT INTO websub_seen (video_id, channel) VALUES ('v1', 'a')")
    assert store.remove_account("a") and revoked == []
    assert db().execute("SELECT COUNT(*) FROM websub_seen WHERE channel='a'").fetchone()[0] == 0
    assert store.remove_account("b", revoke=True) and len(revoked) == 1
