"""Foundation's answer to core/interfaces/user_directory (PROJECT-NOTIFY-001): the organization's active users, who
holds a permission (through a role, as the root, or by a delegation in force), a role's members, and names."""
from sqlalchemy import select, func
from app.core.request_language import current_lang
from app.foundation.application.user_names import display_name

from app.foundation.application.delegation_service import today, usable
from app.foundation.domain.enums import UserStatus
from app.foundation.infrastructure.delegation_models import ApprovalDelegation
from app.foundation.infrastructure.models import Permission, Role, RolePermission, User, UserRole


class FoundationUserDirectory:
    def contacts(self, db, organization_id, user_ids):
        from app.foundation.infrastructure.models import Organization
        default = db.scalar(select(Organization.default_locale).where(Organization.id == organization_id)) or 'ar'
        rows = db.scalars(select(User).where(User.organization_id == organization_id, User.id.in_(set(user_ids)),
                                            User.status == UserStatus.ACTIVE, User.archived_at.is_(None)))
        default = default if default in ('ar', 'en') else 'ar'
        return {u.id: (display_name(u, u.preferred_locale if u.preferred_locale in ('ar', 'en') else default), u.email,
                       u.preferred_locale if u.preferred_locale in ('ar', 'en') else default) for u in rows}

    def active_users(self, db, organization_id):
        return set(db.scalars(select(User.id).where(User.organization_id == organization_id, User.status == UserStatus.ACTIVE, User.archived_at.is_(None))))

    def holders(self, db, organization_id, permission):
        active = User.organization_id == organization_id, User.status == UserStatus.ACTIVE, User.archived_at.is_(None)
        by_role = db.scalars(select(User.id).join(UserRole, UserRole.user_id == User.id)
                             .join(RolePermission, RolePermission.role_id == UserRole.role_id)
                             .join(Permission, Permission.id == RolePermission.permission_id)
                             .where(*active, Permission.code == permission, Permission.organization_id == organization_id))
        roots = db.scalars(select(User.id).where(*active, User.is_organization_root.is_(True)))
        found = set(by_role) | set(roots)
        delegations = db.scalars(select(ApprovalDelegation).where(ApprovalDelegation.organization_id == organization_id,
                                                                  ApprovalDelegation.permission_code == permission,
                                                                  ApprovalDelegation.revoked_at.is_(None))).all()
        if delegations:
            on = today(db, organization_id)
            found |= {d.delegate_user_id for d in delegations if usable(db, d, on)}
        return found

    def role_members(self, db, organization_id, role_id):
        return set(db.scalars(select(User.id).join(UserRole, UserRole.user_id == User.id)
                              .where(User.organization_id == organization_id, User.status == UserStatus.ACTIVE, User.archived_at.is_(None), UserRole.role_id == role_id)))

    def roles(self, db, organization_id):
        rows = db.execute(select(Role.id, Role.code, Role.name).where(Role.organization_id == organization_id).order_by(Role.name)).all()
        return [dict(id=r.id, code=r.code, name=r.name) for r in rows]

    def names(self, db, organization_id, user_ids, lang=None):
        ids = {i for i in user_ids if i}
        if not ids:
            return {}
        return {u.id: display_name(u, lang) for u in db.scalars(select(User).where(User.organization_id == organization_id, User.id.in_(ids)))}

    def search_users(self, db, organization_id, search='', lang=None, active_only=True, limit=50):
        name = func.coalesce(func.nullif(User.full_name_en, ''), User.full_name) if (lang or current_lang()) == 'en' else User.full_name
        query = select(User).where(User.organization_id == organization_id)
        if active_only:
            query = query.where(User.status == UserStatus.ACTIVE, User.archived_at.is_(None))
        if search:
            query = query.where(User.full_name.icontains(search, autoescape=True) | User.full_name_en.icontains(search, autoescape=True))
        return [dict(id=u.id, full_name=display_name(u, lang), name=display_name(u, lang),
                     email=u.email, is_organization_root=u.is_organization_root) for u in db.scalars(query.order_by(name, User.id).limit(min(max(limit, 1), 1000) if limit is not None else None))]
