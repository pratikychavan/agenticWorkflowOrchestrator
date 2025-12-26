"""
API Permissions and Access Control

This module defines permission classes for API endpoints.

SECURITY MODEL:
1. Organization isolation - users can only access their org's resources
2. Project isolation - agents/tools scoped to projects
3. Read vs write permissions
4. Active vs inactive agent constraints

TODO: Implement full authentication system
- Add user model with org/project memberships
- Add JWT or session-based auth
- Add role-based permissions (admin, developer, viewer)
- Add API key authentication for agent runners
"""

from rest_framework import permissions


class IsAuthenticatedOrReadOnly(permissions.BasePermission):
    """
    Allow read-only access to unauthenticated users.
    Require authentication for write operations.
    
    TODO: In production, remove read-only anonymous access.
    """
    
    def has_permission(self, request, view):
        # Read permissions allowed for any request
        if request.method in permissions.SAFE_METHODS:
            return True
        
        # Write permissions require authentication
        # TODO: Enable this when authentication is implemented
        # return request.user and request.user.is_authenticated
        return True  # Temporary: allow all writes for development


class OrganizationIsolation(permissions.BasePermission):
    """
    Enforce organization-level isolation.
    
    Users should only access resources belonging to their organization.
    
    TODO: Implement once user-org mapping is added.
    """
    
    def has_object_permission(self, request, view, obj):
        """
        Check if user has access to this object's organization.
        
        For now, allow all access (development mode).
        """
        # TODO: Get user's organization
        # user_org = request.user.organization
        
        # TODO: Get object's organization
        # obj_org = self._get_organization(obj)
        
        # TODO: Compare
        # return user_org == obj_org
        
        return True  # Temporary: allow all access
    
    def _get_organization(self, obj):
        """
        Extract organization from various object types.
        """
        if hasattr(obj, 'organization'):
            return obj.organization
        elif hasattr(obj, 'project'):
            return obj.project.organization
        elif hasattr(obj, 'agent'):
            return obj.agent.project.organization
        return None


class ProjectIsolation(permissions.BasePermission):
    """
    Enforce project-level isolation.
    
    Users should only access resources within their allowed projects.
    
    TODO: Implement once user-project mapping is added.
    """
    
    def has_object_permission(self, request, view, obj):
        """
        Check if user has access to this project.
        """
        # TODO: Implement project-level access control
        return True  # Temporary: allow all access


class CanModifyInactiveAgentOnly(permissions.BasePermission):
    """
    Ensure agents can only be modified when inactive.
    
    Active agents have immutable materialized specs.
    This ensures execution determinism.
    """
    
    def has_object_permission(self, request, view, obj):
        from agents.models import Agent
        
        # Only apply to Agent objects
        if not isinstance(obj, Agent):
            return True
        
        # Read operations always allowed
        if request.method in permissions.SAFE_METHODS:
            return True
        
        # Write operations only allowed on inactive agents
        # (except for activation/deactivation actions)
        if view.action in ['activate', 'deactivate', 'validate']:
            return True
        
        return not obj.is_active


# Default permission classes for API views
DEFAULT_PERMISSION_CLASSES = [
    IsAuthenticatedOrReadOnly,
    OrganizationIsolation,
]
