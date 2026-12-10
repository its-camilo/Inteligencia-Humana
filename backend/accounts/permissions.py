from rest_framework import permissions


def is_effective_admin(account) -> bool:
    """Administración real: solo el administrador local. `is_admin` sin `is_local_admin` (dato viejo) no cuenta."""
    return bool(account and account.is_admin and account.is_local_admin)


class IsPlatformAdmin(permissions.BasePermission):
    """Exige `is_admin` E `is_local_admin`. Sin sesión, DRF responde 401; con sesión sin permiso, 403."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and is_effective_admin(request.user))
