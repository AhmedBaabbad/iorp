import logging

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.email.service import EmailService
from app.core.email.templates import build_tenant_reset_email
from app.core.password_policy import PasswordPolicyError, validate_password
from app.core.security import has_usable_password, hash_password, normalize_email, revoke_account_sessions
from app.core.token_utils import generate_reset_token, get_reset_expiry_time, hash_token, is_token_expired, link_lifetime_minutes
from app.core.utils import utc_now
from app.foundation.application.security_log import log_tenant_security
from app.foundation.domain.enums import OrganizationStatus, UserStatus
from app.foundation.infrastructure.models import Organization, TenantPasswordResetToken, User
from app.foundation.infrastructure.branding_models import OrganizationBranding

logger = logging.getLogger(__name__)
TENANT_PASSWORD_RESET_VIA_EMAIL = "tenant.password_reset_via_email"


class InvalidResetTokenError(ValueError): pass
class ResetTokenExpiredError(ValueError): pass
PasswordTooWeakError = PasswordPolicyError


class TenantPasswordResetService:
    def __init__(self, email_service: EmailService | None = None) -> None:
        self.email_service = email_service or EmailService()

    def request_reset(self, db: Session, email: str, locale: str | None = None) -> bool:
        """E-mails a reset link; True when it went out (the public form never tells; SEC-002 tells the administrator)."""
        user = db.scalar(select(User).where(User.email == normalize_email(email), User.status != UserStatus.INACTIVE).with_for_update())
        if user is None:
            logger.info("Tenant password reset requested for an unknown email")
            return False
        organization = db.scalar(select(Organization).where(Organization.id == user.organization_id, Organization.status == OrganizationStatus.ACTIVE))
        if organization is None:
            return False
        now = utc_now()
        db.execute(update(TenantPasswordResetToken).where(TenantPasswordResetToken.user_id == user.id, TenantPasswordResetToken.used_at.is_(None)).values(used_at=now))
        invitation = not has_usable_password(user.password_hash)  # SEC-003: a new account is activated the same way
        lifetime = link_lifetime_minutes(invitation)
        raw, token_hash = generate_reset_token()
        db.add(TenantPasswordResetToken(user_id=user.id, organization_id=user.organization_id, token_hash=token_hash, expires_at=get_reset_expiry_time(lifetime)))
        db.flush()
        settings = get_settings()
        reset_url = f"{settings.frontend_url.rstrip('/')}/reset-password?token={raw}" + ("&invite=1" if invitation else "")
        message_locale = user.preferred_locale or locale or organization.default_locale or "ar"
        message_locale = message_locale if message_locale in ('ar', 'en') else 'ar'
        branding = db.get(OrganizationBranding, organization.id)
        suffix = 'ar' if message_locale == 'ar' else 'en'
        localized_name = next((value.strip() for value in (
            getattr(branding, f'legal_name_{suffix}', None),
            getattr(branding, f'trade_name_{suffix}', None),
        ) if value and value.strip()), organization.name)
        from app.foundation.application.user_names import display_name
        subject, html, text = build_tenant_reset_email(message_locale, reset_url, display_name(user, message_locale), localized_name, lifetime, invitation)
        db.commit()
        if not self.email_service.send_email(user.email, subject, html, text):
            db.execute(update(TenantPasswordResetToken).where(TenantPasswordResetToken.token_hash == token_hash).values(used_at=utc_now()))
            db.commit()
            return False
        return True

    def execute_reset(self, db: Session, raw_token: str, new_password: str, confirmation: str | None = None) -> None:
        record = db.scalar(select(TenantPasswordResetToken).where(TenantPasswordResetToken.token_hash == hash_token(raw_token), TenantPasswordResetToken.used_at.is_(None)))
        if record is None:
            raise InvalidResetTokenError
        # Serialize on the account before locking tokens: every reset path uses
        # this order, including invalidation of all outstanding tokens.
        user = db.scalar(select(User).where(User.id == record.user_id, User.organization_id == record.organization_id, User.status != UserStatus.INACTIVE)
                         .with_for_update().execution_options(populate_existing=True))
        if user is None:
            raise InvalidResetTokenError
        if not db.scalar(select(Organization.id).where(Organization.id == user.organization_id, Organization.status == OrganizationStatus.ACTIVE)):
            raise InvalidResetTokenError
        record = db.scalar(select(TenantPasswordResetToken).where(TenantPasswordResetToken.id == record.id,
            TenantPasswordResetToken.used_at.is_(None)).with_for_update().execution_options(populate_existing=True))
        if record is None:
            raise InvalidResetTokenError
        if is_token_expired(record.expires_at):
            record.used_at = utc_now(); db.commit()
            raise ResetTokenExpiredError
        validate_password(new_password, confirmation if confirmation is not None else new_password, user.email)
        now = utc_now()
        user.password_hash = hash_password(new_password); user.token_version += 1
        user.failed_login_attempts = 0; user.auto_locked_until = None; user.last_failed_login_at = None
        db.execute(update(TenantPasswordResetToken).where(TenantPasswordResetToken.user_id == user.id, TenantPasswordResetToken.used_at.is_(None)).values(used_at=now))
        revoke_account_sessions(db, "tenant", user.id, reason="password_reset_via_email")
        log_tenant_security(db, user.organization_id, TENANT_PASSWORD_RESET_VIA_EMAIL, user.id, user.email, details={"sessions_invalidated": True})
        db.commit()
