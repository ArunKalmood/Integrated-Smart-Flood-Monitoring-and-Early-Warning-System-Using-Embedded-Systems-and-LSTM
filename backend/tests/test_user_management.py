"""
User Management — backend tests.

Covers:
  1.  GET  /api/users/admin/all-users  — view_all permission (super_admin + district_admin)
  2.  DELETE /api/users/admin/{id}     — delete permission (super_admin only)
  3.  Unauthorized roles each receive 403
  4.  Unauthenticated callers receive 401
  5.  Admin accounts are protected from deletion via this endpoint
  6.  Deleting a non-existent user returns 404
  7.  Audit log is written on successful deletion
"""
import pytest

from models.admin import Admin, AdminRole
from models.audit_log import AuditLog
from models.user import User, UserRole


# ── helpers ─────────────────────────────────────────────────────────────────

def _make_regular_user(db, email="target@example.com", role=UserRole.PUBLIC):
    u = User(full_name="Target User", email=email, phone="9000000002",
             password_hash="x", role=role)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


# ── list all users ───────────────────────────────────────────────────────────

class TestListAllUsers:
    def test_super_admin_can_list(self, client, make_account):
        _, hdrs = make_account("super_admin")
        res = client.get("/api/users/admin/all-users", headers=hdrs)
        assert res.status_code == 200
        body = res.json()
        assert "users" in body
        assert "total" in body

    def test_district_admin_can_list(self, client, make_account):
        _, hdrs = make_account("district_admin")
        res = client.get("/api/users/admin/all-users", headers=hdrs)
        assert res.status_code == 200

    @pytest.mark.parametrize("role", ["operations", "analyst", "public_user", "volunteer"])
    def test_other_roles_forbidden(self, client, make_account, role):
        _, hdrs = make_account(role)
        res = client.get("/api/users/admin/all-users", headers=hdrs)
        assert res.status_code == 403

    def test_unauthenticated_returns_401(self, client):
        res = client.get("/api/users/admin/all-users")
        assert res.status_code == 401


# ── delete user ──────────────────────────────────────────────────────────────

class TestDeleteUser:
    def test_super_admin_can_delete(self, client, db, make_account):
        _, hdrs = make_account("super_admin")
        target = _make_regular_user(db)
        res = client.delete(f"/api/users/admin/{target.id}", headers=hdrs)
        assert res.status_code == 200
        assert res.json()["user_id"] == target.id
        # Confirm gone from DB
        assert db.query(User).filter(User.id == target.id).first() is None

    @pytest.mark.parametrize("role", ["district_admin", "operations", "analyst",
                                       "public_user", "volunteer"])
    def test_non_super_admin_forbidden(self, client, db, make_account, role):
        _, hdrs = make_account(role)
        target = _make_regular_user(db, email=f"target_{role}@example.com")
        res = client.delete(f"/api/users/admin/{target.id}", headers=hdrs)
        assert res.status_code == 403
        # Target must still exist
        assert db.query(User).filter(User.id == target.id).first() is not None

    def test_unauthenticated_returns_401(self, client, db):
        target = _make_regular_user(db)
        res = client.delete(f"/api/users/admin/{target.id}")
        assert res.status_code == 401

    def test_nonexistent_user_returns_404(self, client, make_account):
        _, hdrs = make_account("super_admin")
        res = client.delete("/api/users/admin/999999", headers=hdrs)
        assert res.status_code == 404

    def test_cannot_delete_admin_account(self, client, db, make_account):
        """
        The DELETE endpoint only reaches the `users` table (User model).
        An Admin lives in a different table; querying User by an admin's id
        returns None → 404, never touches the admins table.
        """
        admin_acct, hdrs = make_account("super_admin")
        # Admin account id is in the admins table; User table won't have it
        res = client.delete(f"/api/users/admin/{admin_acct.id}", headers=hdrs)
        # 404 because no User row with that id (admins live in a separate table)
        assert res.status_code == 404

    def test_audit_log_written_on_delete(self, client, db, make_account):
        _, hdrs = make_account("super_admin")
        target = _make_regular_user(db, email="audit_target@example.com")
        client.delete(f"/api/users/admin/{target.id}", headers=hdrs)
        entry = db.query(AuditLog).filter(
            AuditLog.action == "USER_DELETE",
            AuditLog.resource_id == target.id,
        ).first()
        assert entry is not None
        assert entry.before["email"] == "audit_target@example.com"
        assert entry.after is None

    def test_delete_response_contains_user_id(self, client, db, make_account):
        _, hdrs = make_account("super_admin")
        target = _make_regular_user(db, email="resp_check@example.com")
        res = client.delete(f"/api/users/admin/{target.id}", headers=hdrs)
        assert res.status_code == 200
        body = res.json()
        assert body["detail"] == "User deleted"
        assert body["user_id"] == target.id


# ── permission matrix integrity ──────────────────────────────────────────────

class TestPermissionMatrix:
    def test_users_delete_is_super_admin_only(self):
        from auth.permissions import PERMISSIONS, SUPER_ADMIN, ADMIN_ROLES
        allowed = PERMISSIONS["users.delete"]
        assert SUPER_ADMIN in allowed
        # No other admin role should have this permission
        for role in ADMIN_ROLES - {SUPER_ADMIN}:
            assert role not in allowed, f"{role} should NOT have users.delete"

    def test_users_view_all_includes_district_admin(self):
        from auth.permissions import PERMISSIONS, SUPER_ADMIN, DISTRICT_ADMIN
        allowed = PERMISSIONS["users.view_all"]
        assert SUPER_ADMIN in allowed
        assert DISTRICT_ADMIN in allowed

    def test_users_delete_not_granted_to_regular_users(self):
        from auth.permissions import PERMISSIONS, PUBLIC_USER, VOLUNTEER, GOVERNMENT
        allowed = PERMISSIONS["users.delete"]
        for role in (PUBLIC_USER, VOLUNTEER, GOVERNMENT):
            assert role not in allowed, f"{role} should NOT have users.delete"
