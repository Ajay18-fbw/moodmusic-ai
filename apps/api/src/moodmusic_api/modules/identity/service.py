"""Use cases: sign up, sign in, renew a session, sign out, close an account."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.access_tokens import AccessTokens, Principal
from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import (
    AccountPendingDeletionError,
    EmailUnavailableError,
    InvalidCredentialsError,
    InvalidInputError,
    UnauthenticatedError,
)
from moodmusic_api.core.ids import uuid7
from moodmusic_api.core.ratelimit import FailureBackoff, Limit, RateLimiter
from moodmusic_api.modules.identity import repository
from moodmusic_api.modules.identity.passwords import Passwords, password_problem
from moodmusic_api.modules.identity.repository import AccountDetails, SignInRecord, User
from moodmusic_api.modules.privacy.audit import AuditAction, AuditLog

REFRESH_LIFETIME = timedelta(days=30)
SESSION_MAX_LIFETIME = timedelta(days=90)  # however often it is renewed
DELETION_GRACE_PERIOD = timedelta(days=7)

_REGISTER_PER_IP = Limit("register-ip", 5, 3600)
_LOGIN_PER_IP_AND_EMAIL = Limit("login-ip-email", 5, 60)
_LOGIN_PER_IP = Limit("login-ip", 30, 3600)
_REFRESH_PER_SESSION = Limit("refresh-session", 30, 60)
_CONFIRM_PER_USER = Limit("confirm-password-user", 5, 60)

_WRONG_CREDENTIALS = "The email or the password is wrong."
_NO_ACCOUNT = "This account no longer exists."


@dataclass(frozen=True, slots=True)
class Client:
    """What the request tells about the caller's device."""

    ip: str
    user_agent_summary: str | None


@dataclass(frozen=True, slots=True)
class SignedIn:
    user: User
    access_token: str
    refresh_token: str
    refresh_expires_at: datetime


class IdentityService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        passwords: Passwords,
        access_tokens: AccessTokens,
        audit: AuditLog,
        limiter: RateLimiter,
        backoff: FailureBackoff,
    ) -> None:
        self._engine = engine
        self._passwords = passwords
        self._access_tokens = access_tokens
        self._audit = audit
        self._limiter = limiter
        self._backoff = backoff

    async def register(
        self,
        *,
        email: str,
        password: str,
        display_name: str | None,
        timezone: str,
        client: Client,
    ) -> SignedIn:
        """The caller has confirmed being 18 or older (checked by the request schema)."""
        problem = password_problem(password, email)
        if problem:
            code, message = problem
            raise InvalidInputError(
                "The request did not pass validation.",
                errors=[{"loc": ["body", "password"], "msg": message, "code": code}],
            )
        self._limiter.check(_REGISTER_PER_IP, client.ip)
        password_hash = await self._passwords.hash(password)
        async with transaction(self._engine) as conn:
            user = await repository.add_user(
                conn,
                {
                    "id": uuid7(),
                    "email": email,
                    "password_hash": password_hash,
                    "display_name": display_name,
                    "timezone": timezone,
                    "age_confirmed_at": datetime.now(UTC),
                },
            )
            if user is None:
                raise EmailUnavailableError("An account with this email already exists.")
            return await self._start_session(conn, user, client)

    async def login(self, *, email: str, password: str, client: Client) -> SignedIn:
        user_id = await self.authenticate(email=email, password=password, client=client)
        async with transaction(self._engine) as conn:
            return await self.open_session(conn, user_id, client)

    async def authenticate(self, *, email: str, password: str, client: Client) -> UUID:
        """Check an email and password. The account may still be waiting for its deletion."""
        account = _account_key(email)
        self._backoff.check(account)
        self._limiter.check(_LOGIN_PER_IP_AND_EMAIL, f"{client.ip} {account}")
        self._limiter.check(_LOGIN_PER_IP, client.ip)

        async with transaction(self._engine) as conn:
            found = await repository.find_credentials(conn, email)
        # No connection is held during the slow password check.
        user, password_hash = found or (None, None)
        matches = await self._passwords.verify(password_hash, password)
        if user is None or password_hash is None or not matches or user.status == "disabled":
            self._backoff.failed(account)
            async with transaction(self._engine) as conn:
                await self._audit.record(conn, AuditAction.LOGIN_FAILED, user.id if user else None)
            raise InvalidCredentialsError(_WRONG_CREDENTIALS)
        self._backoff.succeeded(account)

        if self._passwords.needs_rehash(password_hash):
            new_hash = await self._passwords.hash(password)
            async with transaction(self._engine) as conn:
                await repository.set_password_hash(conn, user.id, new_hash)
        return user.id

    async def open_session(self, conn: AsyncConnection, user_id: UUID, client: Client) -> SignedIn:
        """Sign in a user whose password was just checked."""
        user = await repository.get_user(conn, user_id, lock=True)
        if user is None or user.status == "disabled":
            raise InvalidCredentialsError(_WRONG_CREDENTIALS)
        if user.deletion_requested_at is not None:
            raise AccountPendingDeletionError(
                "This account is being deleted.",
                cancel_url="/api/v1/auth/deletion/cancel",
                grace_period_ends=_grace_period_ends(user.deletion_requested_at).isoformat(),
            )
        await repository.delete_old_sessions(conn, user.id)
        await self._audit.record(conn, AuditAction.LOGIN_SUCCESS, user.id)
        return await self._start_session(conn, user, client)

    async def refresh(self, refresh_token: str | None, client: Client) -> SignedIn:
        """Exchange a refresh token for a new pair. A token that was used before ends the session."""
        renewed: SignedIn | None = None
        async with transaction(self._engine) as conn:
            token_hash = _hash_token(refresh_token or "")
            session = await repository.find_session(conn, token_hash)
            if session is not None:
                self._limiter.check(_REFRESH_PER_SESSION, str(session.family_id))
                # One change to a user's sessions at a time: otherwise a renewal running next to
                # a revocation could leave a live token behind. So read again under the lock.
                user = await repository.get_user(conn, session.user_id, lock=True)
                session = await repository.find_session(conn, token_hash)
                if user is not None and session is not None and session.revoked_at is None:
                    if session.rotated_at is not None:
                        await repository.revoke_family(conn, session.family_id, "reuse_detected")
                        await self._audit.record(conn, AuditAction.REFRESH_REUSE_DETECTED, user.id)
                    elif session.expires_at > datetime.now(UTC) and user.status == "active":
                        await repository.mark_rotated(conn, session.id)
                        renewed = await self._start_session(
                            conn,
                            user,
                            client,
                            family_id=session.family_id,
                            family_started_at=session.family_started_at,
                        )
        # Raised after the transaction, so that a revocation is kept.
        if renewed is None:
            raise UnauthenticatedError("There is no active session. Sign in again.")
        return renewed

    async def logout(self, refresh_token: str | None) -> None:
        if not refresh_token:
            return
        async with transaction(self._engine) as conn:
            session = await repository.find_session(conn, _hash_token(refresh_token))
            if session is None or session.revoked_at is not None:
                return
            await repository.get_user(conn, session.user_id, lock=True)
            await repository.revoke_family(conn, session.family_id, "logout")
            await self._audit.record(conn, AuditAction.LOGOUT, session.user_id)

    async def profile(self, user_id: UUID) -> User:
        async with transaction(self._engine) as conn:
            user = await repository.get_user(conn, user_id)
        if user is None or user.status != "active":
            raise UnauthenticatedError(_NO_ACCOUNT)
        return user

    async def confirm_password(self, user_id: UUID, password: str) -> None:
        """Ask a signed-in user for the password again, before a step that matters."""
        user = await self.profile(user_id)
        account = _account_key(user.email)
        self._backoff.check(account)
        self._limiter.check(_CONFIRM_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            found = await repository.find_credentials(conn, user.email)
        if not await self._passwords.verify(found[1] if found else None, password):
            self._backoff.failed(account)
            # Not a 401: that would tell the web app that the session has ended.
            raise InvalidInputError(
                "The request did not pass validation.",
                errors=[
                    {
                        "loc": ["body", "password"],
                        "msg": "This is not your password.",
                        "code": "wrong_password",
                    }
                ],
            )
        self._backoff.succeeded(account)

    async def deactivate(self, conn: AsyncConnection, user_id: UUID) -> datetime:
        """End every session and refuse new ones. Returns when the grace period ends."""
        user = await repository.get_user(conn, user_id, lock=True)
        if user is None or user.status != "active":
            raise UnauthenticatedError(_NO_ACCOUNT)
        now = datetime.now(UTC)
        await repository.set_pending_deletion(conn, user_id, now)
        await repository.revoke_all(conn, user_id, "account_deletion")
        return _grace_period_ends(now)

    async def reactivate(self, conn: AsyncConnection, user_id: UUID) -> bool:
        """False if the account was not waiting for its deletion."""
        user = await repository.get_user(conn, user_id, lock=True)
        if user is None or user.status != "pending_deletion":
            return False
        await repository.set_active(conn, user_id)
        return True

    async def lock_deactivated(self, conn: AsyncConnection, user_id: UUID) -> bool:
        """False if the user came back. If True, they cannot until the transaction ends."""
        user = await repository.get_user(conn, user_id, lock=True)
        return user is not None and user.status == "pending_deletion"

    async def delete(self, conn: AsyncConnection, user_id: UUID) -> None:
        """Delete the user and everything they own, for good."""
        await repository.delete_user(conn, user_id)

    async def details(self, user_id: UUID) -> tuple[AccountDetails, list[SignInRecord]]:
        async with transaction(self._engine) as conn:
            account = await repository.get_details(conn, user_id)
            if account is None:
                raise UnauthenticatedError(_NO_ACCOUNT)
            return account, await repository.list_sign_ins(conn, user_id)

    async def _start_session(
        self,
        conn: AsyncConnection,
        user: User,
        client: Client,
        *,
        family_id: UUID | None = None,
        family_started_at: datetime | None = None,
    ) -> SignedIn:
        now = datetime.now(UTC)
        started_at = family_started_at or now
        expires_at = min(now + REFRESH_LIFETIME, started_at + SESSION_MAX_LIFETIME)
        refresh_token = secrets.token_urlsafe(32)
        session_id = uuid7()
        family = family_id or uuid7()
        await repository.add_session(
            conn,
            {
                "id": session_id,
                "user_id": user.id,
                "family_id": family,
                "family_started_at": started_at,
                "refresh_token_hash": _hash_token(refresh_token),
                "user_agent_summary": client.user_agent_summary,
                "expires_at": expires_at,
            },
        )
        return SignedIn(
            user=user,
            access_token=self._access_tokens.issue(Principal(user.id, session_id, user.role)),
            refresh_token=refresh_token,
            refresh_expires_at=expires_at,
        )


def _hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _account_key(email: str) -> str:
    """Counts failures per account without keeping the email in memory."""
    return hashlib.sha256(email.lower().encode()).hexdigest()


def _grace_period_ends(requested_at: datetime) -> datetime:
    return requested_at + DELETION_GRACE_PERIOD
