"""Explicit local/demo storage. Each operation owns its SQLite transaction."""

from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError

from twoworlds.domain.persistence import (
    AccountRecord,
    CommandReceipt,
    Digest,
    NarrativeBudgetRecord,
    PairRecord,
    RateLimitRecord,
    SaveRecord,
    UTCDateTime,
    VerificationCodeRecord,
)
from twoworlds.ports.repository import (
    CorruptRecord,
    DuplicateRecord,
    InvalidRepositoryTransition,
    MissingRecord,
    ReceiptLimitReached,
    RepositoryError,
)

from .serialization import SerializationError, dumps, loads

_TIME = TypeAdapter(UTCDateTime)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    account_id TEXT PRIMARY KEY NOT NULL,
    email TEXT UNIQUE NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 0),
    document TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS account_sessions (
    token_digest TEXT PRIMARY KEY NOT NULL,
    account_id TEXT NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS sessions_account ON account_sessions(account_id);
CREATE TABLE IF NOT EXISTS verification_codes (
    code_id TEXT PRIMARY KEY NOT NULL,
    email TEXT NOT NULL,
    purpose TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 0),
    expires_at REAL NOT NULL,
    document TEXT NOT NULL,
    UNIQUE(email, purpose)
);
CREATE TABLE IF NOT EXISTS rate_limits (
    rate_id TEXT PRIMARY KEY NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 0),
    expires_at REAL NOT NULL,
    document TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS narrative_budgets (
    day_id TEXT PRIMARY KEY NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 0),
    document TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pairs (
    pair_id TEXT PRIMARY KEY NOT NULL,
    invite_digest TEXT UNIQUE NOT NULL,
    member_a TEXT NOT NULL REFERENCES accounts(account_id),
    member_b TEXT REFERENCES accounts(account_id),
    version INTEGER NOT NULL CHECK(version >= 0),
    document TEXT NOT NULL,
    CHECK(member_b IS NULL OR member_b <> member_a)
);
CREATE INDEX IF NOT EXISTS pairs_a ON pairs(member_a);
CREATE INDEX IF NOT EXISTS pairs_b ON pairs(member_b);
CREATE TABLE IF NOT EXISTS saves (
    save_id TEXT PRIMARY KEY NOT NULL,
    pair_id TEXT NOT NULL REFERENCES pairs(pair_id),
    script_id TEXT NOT NULL,
    script_version TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version BETWEEN 0 AND 512),
    document TEXT NOT NULL,
    UNIQUE(pair_id, script_id)
);
CREATE TABLE IF NOT EXISTS replays (
    save_id TEXT PRIMARY KEY NOT NULL,
    pair_id TEXT NOT NULL REFERENCES pairs(pair_id),
    script_id TEXT NOT NULL,
    script_version TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version BETWEEN 0 AND 512),
    document TEXT NOT NULL,
    replay_of TEXT NOT NULL,
    UNIQUE(replay_of, script_version)
);
CREATE INDEX IF NOT EXISTS replays_pair ON replays(pair_id);
"""
_INDEX_FIELDS = {
    NarrativeBudgetRecord: {"day_id": "id", "version": "version"},
    AccountRecord: {
        "account_id": "id",
        "email": "email",
        "version": "version",
    },
    VerificationCodeRecord: {
        "code_id": "id",
        "email": "email",
        "purpose": "purpose",
        "version": "version",
    },
    RateLimitRecord: {
        "rate_id": "id",
        "version": "version",
    },
    PairRecord: {
        "pair_id": "id",
        "invite_digest": "invite_digest",
        "member_a": "member_a",
        "member_b": "member_b",
        "version": "version",
    },
    SaveRecord: {
        "save_id": "id",
        "pair_id": "pair_id",
        "script_id": "script_id",
        "script_version": "script_version",
        "version": "version",
    },
}


def _candidate(value, model):
    if not isinstance(value, model):
        raise InvalidRepositoryTransition("Invalid candidate record")
    try:
        return loads(dumps(value), model)
    except (SerializationError, ValidationError, TypeError):
        raise InvalidRepositoryTransition("Invalid candidate record") from None


def _decode(row, model):
    if row is None:
        return None
    try:
        record = loads(row["document"], model)
    except SerializationError:
        raise CorruptRecord("Stored record failed validation") from None
    if any(
        row[column] != getattr(record, field)
        for column, field in _INDEX_FIELDS[model].items()
    ):
        raise CorruptRecord("Stored columns differ from the record")
    if (
        model is SaveRecord
        and "replay_of" in row.keys()
        and row["replay_of"] != record.replay_of
    ):
        raise CorruptRecord("Stored replay origin differs from the record")
    return record


def _save_table(save_id):
    return "replays" if save_id.startswith("replay_") else "saves"


def _load_save(connection, save_id):
    return _decode(
        connection.execute(
            f"SELECT * FROM {_save_table(save_id)} WHERE save_id=?", (save_id,)
        ).fetchone(),
        SaveRecord,
    )


def _expected(value: int):
    if type(value) is not int or value < 0:
        raise InvalidRepositoryTransition(
            "Expected version must be a nonnegative integer"
        )


def _now(value: datetime) -> datetime:
    try:
        return _TIME.validate_python(value)
    except (ValueError, TypeError):
        raise InvalidRepositoryTransition("Invalid timestamp") from None


def _transition(current, candidate, immutable_fields):
    if candidate.version != current.version + 1:
        raise InvalidRepositoryTransition("Candidate must advance exactly one version")
    if any(
        getattr(current, field) != getattr(candidate, field)
        for field in immutable_fields
    ):
        raise InvalidRepositoryTransition("Record identity cannot change")
    if candidate.updated_at < current.updated_at:
        raise InvalidRepositoryTransition("Record time cannot move backwards")


class SQLiteRepository:
    """File-backed repository; fresh connections allow independent callers and threads."""

    def __init__(self, path: str | Path):
        self._closed = False
        self._keeper = None
        self._uri = str(path) == ":memory:"
        self._path = (
            f"file:twoworlds_{uuid4().hex}?mode=memory&cache=shared"
            if self._uri
            else str(Path(path).absolute())
        )
        try:
            if self._uri:
                self._keeper = self._connect(keeper=True)
            with self._transaction(write=True) as connection:
                for statement in _SCHEMA.split(";"):
                    if statement.strip():
                        connection.execute(statement)
        except BaseException:
            self.close()
            raise

    def _connect(self, *, keeper=False):
        connection = sqlite3.connect(
            self._path,
            uri=self._uri,
            isolation_level=None,
            timeout=5,
            # The shared-cache keeper may be closed from another thread (ASGI lifespan).
            check_same_thread=not keeper,
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA busy_timeout=5000")
            return connection
        except BaseException:
            connection.close()
            raise

    @contextmanager
    def _transaction(self, *, write=False):
        if self._closed:
            raise RepositoryError("Repository is closed")
        connection = None
        try:
            connection = self._connect()
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except sqlite3.IntegrityError as error:
            if connection is not None:
                connection.rollback()
            if error.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY:
                raise MissingRecord("Referenced parent is missing") from None
            if error.sqlite_errorcode in {
                sqlite3.SQLITE_CONSTRAINT_UNIQUE,
                sqlite3.SQLITE_CONSTRAINT_PRIMARYKEY,
            }:
                raise DuplicateRecord("A unique record already exists") from None
            raise RepositoryError("Database rejected the transaction") from None
        except sqlite3.Error:
            if connection is not None:
                connection.rollback()
            raise RepositoryError("Database operation failed") from None
        except BaseException:
            if connection is not None:
                connection.rollback()
            raise
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _account(connection, row):
        account = _decode(row, AccountRecord)
        if account is not None:
            indexed = {
                item[0]
                for item in connection.execute(
                    "SELECT token_digest FROM account_sessions WHERE account_id=?",
                    (account.id,),
                )
            }
            if indexed != {session.token_digest for session in account.sessions}:
                raise CorruptRecord("Session index differs from the account")
        return account

    @staticmethod
    def _sessions(connection, account):
        connection.execute(
            "DELETE FROM account_sessions WHERE account_id=?", (account.id,)
        )
        connection.executemany(
            "INSERT INTO account_sessions(token_digest,account_id) VALUES (?,?)",
            [(session.token_digest, account.id) for session in account.sessions],
        )

    def create_account(self, account: AccountRecord) -> AccountRecord:
        account = _candidate(account, AccountRecord)
        with self._transaction(write=True) as connection:
            connection.execute(
                "INSERT INTO accounts(account_id,email,version,document) VALUES (?,?,?,?)",
                (account.id, account.email, account.version, dumps(account)),
            )
            self._sessions(connection, account)
        return account

    def get_account(self, account_id: str) -> AccountRecord | None:
        with self._transaction() as connection:
            return self._account(
                connection,
                connection.execute(
                    "SELECT * FROM accounts WHERE account_id=?", (account_id,)
                ).fetchone(),
            )

    def get_account_by_email(self, email: str) -> AccountRecord | None:
        with self._transaction() as connection:
            return self._account(
                connection,
                connection.execute(
                    "SELECT * FROM accounts WHERE email=?", (email,)
                ).fetchone(),
            )

    def get_account_by_session_digest(
        self, digest: Digest, now: datetime
    ) -> AccountRecord | None:
        now = _now(now)
        with self._transaction() as connection:
            account = self._account(
                connection,
                connection.execute(
                    "SELECT a.* FROM accounts a JOIN account_sessions s ON s.account_id=a.account_id WHERE s.token_digest=?",
                    (digest,),
                ).fetchone(),
            )
            if account and any(
                session.token_digest == digest
                and session.created_at <= now < session.expires_at
                for session in account.sessions
            ):
                return account
            return None

    def compare_and_swap_account(
        self, account_id: str, expected_version: int, candidate: AccountRecord
    ) -> bool:
        _expected(expected_version)
        with self._transaction(write=True) as connection:
            current = self._account(
                connection,
                connection.execute(
                    "SELECT * FROM accounts WHERE account_id=?", (account_id,)
                ).fetchone(),
            )
            if current is None or current.version != expected_version:
                return False
            candidate = _candidate(candidate, AccountRecord)
            _transition(current, candidate, ("id", "email", "created_at"))
            changed = connection.execute(
                "UPDATE accounts SET version=?,document=? WHERE account_id=? AND version=?",
                (candidate.version, dumps(candidate), account_id, expected_version),
            ).rowcount
            if not changed:
                return False
            self._sessions(connection, candidate)
            return True

    def get_narrative_budget(self, day_id: str) -> NarrativeBudgetRecord | None:
        with self._transaction() as connection:
            return _decode(
                connection.execute(
                    "SELECT * FROM narrative_budgets WHERE day_id=?", (day_id,)
                ).fetchone(),
                NarrativeBudgetRecord,
            )

    def compare_and_swap_narrative_budget(
        self, candidate: NarrativeBudgetRecord, expected: int | None
    ) -> bool:
        candidate = _candidate(candidate, NarrativeBudgetRecord)
        if expected is not None:
            _expected(expected)
        if candidate.version != (0 if expected is None else expected + 1):
            raise InvalidRepositoryTransition("Invalid narrative budget version")
        with self._transaction(write=True) as connection:
            if expected is None:
                return (
                    connection.execute(
                        "INSERT INTO narrative_budgets(day_id,version,document) VALUES (?,?,?) ON CONFLICT(day_id) DO NOTHING",
                        (candidate.id, candidate.version, dumps(candidate)),
                    ).rowcount
                    == 1
                )
            return (
                connection.execute(
                    "UPDATE narrative_budgets SET version=?,document=? WHERE day_id=? AND version=?",
                    (candidate.version, dumps(candidate), candidate.id, expected),
                ).rowcount
                == 1
            )

    def create_verification_code(
        self, record: VerificationCodeRecord
    ) -> VerificationCodeRecord:
        record = _candidate(record, VerificationCodeRecord)
        with self._transaction(write=True) as connection:
            connection.execute(
                "INSERT INTO verification_codes(code_id,email,purpose,version,expires_at,document) VALUES (?,?,?,?,?,?)",
                (
                    record.id,
                    record.email,
                    record.purpose,
                    record.version,
                    record.expires_at.timestamp(),
                    dumps(record),
                ),
            )
        return record

    def get_verification_code(self, code_id: str) -> VerificationCodeRecord | None:
        with self._transaction() as connection:
            return _decode(
                connection.execute(
                    "SELECT * FROM verification_codes WHERE code_id=?", (code_id,)
                ).fetchone(),
                VerificationCodeRecord,
            )

    def compare_and_swap_verification_code(
        self, code_id: str, expected_version: int, candidate: VerificationCodeRecord
    ) -> bool:
        _expected(expected_version)
        with self._transaction(write=True) as connection:
            current = _decode(
                connection.execute(
                    "SELECT * FROM verification_codes WHERE code_id=?", (code_id,)
                ).fetchone(),
                VerificationCodeRecord,
            )
            if current is None or current.version != expected_version:
                return False
            candidate = _candidate(candidate, VerificationCodeRecord)
            _transition(current, candidate, ("id", "email", "purpose"))
            return bool(
                connection.execute(
                    "UPDATE verification_codes SET version=?,expires_at=?,document=? WHERE code_id=? AND version=?",
                    (
                        candidate.version,
                        candidate.expires_at.timestamp(),
                        dumps(candidate),
                        code_id,
                        expected_version,
                    ),
                ).rowcount
            )

    def delete_expired_verification_codes(self, now: datetime) -> int:
        now = _now(now)
        with self._transaction(write=True) as connection:
            return connection.execute(
                "DELETE FROM verification_codes WHERE expires_at<=?",
                (now.timestamp(),),
            ).rowcount

    def create_rate_limit(self, record: RateLimitRecord) -> RateLimitRecord:
        record = _candidate(record, RateLimitRecord)
        with self._transaction(write=True) as connection:
            connection.execute(
                "INSERT INTO rate_limits(rate_id,version,expires_at,document) VALUES (?,?,?,?)",
                (
                    record.id,
                    record.version,
                    record.expires_at.timestamp(),
                    dumps(record),
                ),
            )
        return record

    def get_rate_limit(self, rate_id: str) -> RateLimitRecord | None:
        with self._transaction() as connection:
            return _decode(
                connection.execute(
                    "SELECT * FROM rate_limits WHERE rate_id=?", (rate_id,)
                ).fetchone(),
                RateLimitRecord,
            )

    def compare_and_swap_rate_limit(
        self, rate_id: str, expected_version: int, candidate: RateLimitRecord
    ) -> bool:
        _expected(expected_version)
        with self._transaction(write=True) as connection:
            current = _decode(
                connection.execute(
                    "SELECT * FROM rate_limits WHERE rate_id=?", (rate_id,)
                ).fetchone(),
                RateLimitRecord,
            )
            if current is None or current.version != expected_version:
                return False
            candidate = _candidate(candidate, RateLimitRecord)
            _transition(current, candidate, ("id",))
            return bool(
                connection.execute(
                    "UPDATE rate_limits SET version=?,expires_at=?,document=? WHERE rate_id=? AND version=?",
                    (
                        candidate.version,
                        candidate.expires_at.timestamp(),
                        dumps(candidate),
                        rate_id,
                        expected_version,
                    ),
                ).rowcount
            )

    def delete_expired_rate_limits(self, now: datetime) -> int:
        now = _now(now)
        with self._transaction(write=True) as connection:
            return connection.execute(
                "DELETE FROM rate_limits WHERE expires_at<=?", (now.timestamp(),)
            ).rowcount

    def count_rate_limits(self) -> int:
        with self._transaction() as connection:
            return connection.execute("SELECT COUNT(*) FROM rate_limits").fetchone()[0]

    def create_pair(self, pair: PairRecord) -> PairRecord:
        pair = _candidate(pair, PairRecord)
        if pair.member_b is not None:
            raise InvalidRepositoryTransition("A new pair must have an empty B slot")
        with self._transaction(write=True) as connection:
            connection.execute(
                "INSERT INTO pairs(pair_id,invite_digest,member_a,member_b,version,document) VALUES (?,?,?,?,?,?)",
                (
                    pair.id,
                    pair.invite_digest,
                    pair.member_a,
                    pair.member_b,
                    pair.version,
                    dumps(pair),
                ),
            )
        return pair

    def get_pair(self, pair_id: str) -> PairRecord | None:
        with self._transaction() as connection:
            return _decode(
                connection.execute(
                    "SELECT * FROM pairs WHERE pair_id=?", (pair_id,)
                ).fetchone(),
                PairRecord,
            )

    def list_pairs_for_member(self, member_id: str) -> tuple[PairRecord, ...]:
        with self._transaction() as connection:
            return tuple(
                _decode(row, PairRecord)
                for row in connection.execute(
                    "SELECT * FROM pairs WHERE member_a=? OR member_b=? ORDER BY pair_id",
                    (member_id, member_id),
                )
            )

    def get_pair_by_invite_digest(self, digest: Digest) -> PairRecord | None:
        with self._transaction() as connection:
            return _decode(
                connection.execute(
                    "SELECT * FROM pairs WHERE invite_digest=?", (digest,)
                ).fetchone(),
                PairRecord,
            )

    def join_pair(
        self, pair_id: str, member_id: str, invite_digest: Digest, now: datetime
    ) -> PairRecord | None:
        now = _now(now)
        with self._transaction(write=True) as connection:
            current = _decode(
                connection.execute(
                    "SELECT * FROM pairs WHERE pair_id=?", (pair_id,)
                ).fetchone(),
                PairRecord,
            )
            if (
                current is None
                or current.invite_digest != invite_digest
                or current.member_a == member_id
            ):
                return None
            if current.member_b == member_id:
                return current
            if current.member_b is not None or now >= current.invite_expires_at:
                return None
            if now < current.updated_at:
                raise InvalidRepositoryTransition("Join time precedes pair update")
            candidate = _candidate(
                current.model_copy(
                    update={
                        "member_b": member_id,
                        "version": current.version + 1,
                        "updated_at": now,
                    }
                ),
                PairRecord,
            )
            changed = connection.execute(
                "UPDATE pairs SET member_b=?,version=?,document=? WHERE pair_id=? AND version=? AND member_b IS NULL",
                (
                    member_id,
                    candidate.version,
                    dumps(candidate),
                    pair_id,
                    current.version,
                ),
            ).rowcount
            return candidate if changed else None

    def compare_and_swap_pair(
        self, pair_id: str, expected_version: int, candidate: PairRecord
    ) -> bool:
        _expected(expected_version)
        with self._transaction(write=True) as connection:
            current = _decode(
                connection.execute(
                    "SELECT * FROM pairs WHERE pair_id=?", (pair_id,)
                ).fetchone(),
                PairRecord,
            )
            if current is None or current.version != expected_version:
                return False
            candidate = _candidate(candidate, PairRecord)
            # Only join_pair may claim B after validating an invitation.
            _transition(
                current, candidate, ("id", "member_a", "member_b", "created_at")
            )
            if current.member_b is not None and (
                candidate.invite_digest != current.invite_digest
                or candidate.invite_expires_at != current.invite_expires_at
            ):
                raise InvalidRepositoryTransition(
                    "A filled pair cannot change membership or invite"
                )
            return bool(
                connection.execute(
                    "UPDATE pairs SET invite_digest=?,version=?,document=? WHERE pair_id=? AND version=?",
                    (
                        candidate.invite_digest,
                        candidate.version,
                        dumps(candidate),
                        pair_id,
                        expected_version,
                    ),
                ).rowcount
            )

    def create_save(self, save: SaveRecord) -> SaveRecord:
        save = _candidate(save, SaveRecord)
        with self._transaction(write=True) as connection:
            if (
                connection.execute(
                    "SELECT 1 FROM pairs WHERE pair_id=?", (save.pair_id,)
                ).fetchone()
                is None
            ):
                raise MissingRecord("Parent pair is missing")
            if save.replay_of is not None:
                parent = _load_save(connection, save.replay_of)
                if (
                    not parent
                    or not parent.state.completed
                    or (parent.pair_id, parent.script_id)
                    != (save.pair_id, save.script_id)
                ):
                    raise InvalidRepositoryTransition(
                        "Replay needs a completed save of the same pair and story"
                    )
                table, where, selection = (
                    "replays",
                    "replay_of=? AND script_version=?",
                    (save.replay_of, save.script_version),
                )
            else:
                table, where, selection = (
                    "saves",
                    "pair_id=? AND script_id=?",
                    (save.pair_id, save.script_id),
                )
            current = _decode(
                connection.execute(
                    f"SELECT * FROM {table} WHERE {where}", selection
                ).fetchone(),
                SaveRecord,
            )
            if current is not None:
                return current
            columns = "save_id,pair_id,script_id,script_version,version,document"
            values = (
                save.id,
                save.pair_id,
                save.script_id,
                save.script_version,
                save.version,
                dumps(save),
            )
            if save.replay_of is not None:
                columns += ",replay_of"
                values += (save.replay_of,)
            placeholders = ",".join("?" for _ in values)
            connection.execute(
                f"INSERT INTO {table}({columns}) VALUES ({placeholders})", values
            )
        return save

    def get_save(self, save_id: str) -> SaveRecord | None:
        with self._transaction() as connection:
            return _load_save(connection, save_id)

    def list_saves_for_pair(self, pair_id: str) -> tuple[SaveRecord, ...]:
        with self._transaction() as connection:
            records = (
                _decode(row, SaveRecord)
                for table in ("saves", "replays")
                for row in connection.execute(
                    f"SELECT * FROM {table} WHERE pair_id=?", (pair_id,)
                )
            )
            return tuple(sorted(records, key=lambda record: record.id))

    def get_save_for_pair_script(
        self, pair_id: str, script_id: str
    ) -> SaveRecord | None:
        with self._transaction() as connection:
            return _decode(
                connection.execute(
                    "SELECT * FROM saves WHERE pair_id=? AND script_id=?",
                    (pair_id, script_id),
                ).fetchone(),
                SaveRecord,
            )

    def get_receipt(
        self, save_id: str, actor_id: str, request_id: UUID
    ) -> CommandReceipt | None:
        save = self.get_save(save_id)
        if save is None:
            return None
        return next(
            (
                item
                for item in save.receipts
                if item.actor_id == actor_id and item.request_id == request_id
            ),
            None,
        )

    def compare_and_swap_save(
        self, save_id: str, expected_version: int, candidate: SaveRecord
    ) -> bool:
        _expected(expected_version)
        with self._transaction(write=True) as connection:
            current = _load_save(connection, save_id)
            if current is None or current.version != expected_version:
                return False
            if current.version == 512:
                raise ReceiptLimitReached("Save command capacity reached")
            candidate = _candidate(candidate, SaveRecord)
            _transition(
                current,
                candidate,
                (
                    "id",
                    "pair_id",
                    "script_id",
                    "script_version",
                    "created_at",
                    "replay_of",
                ),
            )
            if (
                len(candidate.receipts) != len(current.receipts) + 1
                or candidate.receipts[:-1] != current.receipts
                or candidate.receipts[-1].accepted_version != candidate.version
            ):
                raise InvalidRepositoryTransition(
                    "Candidate must preserve receipts and append exactly one"
                )
            return bool(
                connection.execute(
                    f"UPDATE {_save_table(save_id)} SET version=?,document=? WHERE save_id=? AND version=?",
                    (candidate.version, dumps(candidate), save_id, expected_version),
                ).rowcount
            )

    def check_health(self) -> None:
        if self._closed:
            raise RepositoryError("Repository is closed")
        # Reopen file databases read-only so an unavailable file stays missing.
        uri = self._path if self._uri else Path(self._path).as_uri() + "?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=1)) as connection:
                connection.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
        except sqlite3.Error:
            raise RepositoryError("Database operation failed") from None

    def close(self) -> None:
        self._closed = True
        if self._keeper is not None:
            self._keeper.close()
            self._keeper = None
