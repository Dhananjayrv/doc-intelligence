"""Permission catalogue and predefined roles.

Permissions are *capabilities* ("may upload documents"). Which concrete
knowledge bases, documents and connections a capability applies to is decided
by resource grants (see :mod:`app.rbac.authorizer`).
"""

from __future__ import annotations

from dataclasses import dataclass

RESOURCE_TYPES: frozenset[str] = frozenset({
    "organization", "workspace", "knowledge_base", "document", "conversation",
    "user", "team", "api_key", "ai_provider", "role", "invitation",
})

SUBJECT_TYPES: frozenset[str] = frozenset({
    "user", "team", "service_account", "api_key",
})

PERMISSIONS: dict[str, tuple[str, str]] = {
    # key: (category, description)
    "org.view": ("Organization", "View organization"),
    "org.edit": ("Organization", "Edit organization profile"),
    "org.settings": ("Organization", "Manage organization settings"),
    "org.billing": ("Organization", "Manage billing and subscription"),
    "org.users": ("Organization", "Manage members and invitations"),
    "org.security": ("Organization", "Manage security policies and sessions"),
    "workspace.view": ("Workspace", "View workspaces"),
    "workspace.create": ("Workspace", "Create workspaces"),
    "workspace.edit": ("Workspace", "Edit workspaces"),
    "workspace.delete": ("Workspace", "Delete workspaces"),
    "workspace.members": ("Workspace", "Manage workspace members"),
    "kb.view": ("Knowledge base", "View knowledge bases"),
    "kb.create": ("Knowledge base", "Create knowledge bases"),
    "kb.edit": ("Knowledge base", "Edit knowledge bases"),
    "kb.delete": ("Knowledge base", "Delete knowledge bases"),
    "kb.upload": ("Knowledge base", "Upload documents"),
    "kb.delete_documents": ("Knowledge base", "Delete documents"),
    "kb.reprocess": ("Knowledge base", "Reprocess documents"),
    "kb.configure_ingestion": ("Knowledge base", "Configure ingestion and chunking"),
    "kb.configure_retrieval": ("Knowledge base", "Configure retrieval"),
    "kb.chat": ("Knowledge base", "Chat with knowledge bases"),
    "kb.export": ("Knowledge base", "Export knowledge base content"),
    "kb.permissions": ("Knowledge base", "Manage knowledge base permissions"),
    "kb.access_all": ("Knowledge base", "Access every knowledge base (unless explicitly denied)"),
    "conv.create": ("Conversations", "Create conversations"),
    "conv.view_own": ("Conversations", "View own conversations"),
    "conv.view_team": ("Conversations", "View team conversations"),
    "conv.view_authorized": ("Conversations", "View all authorized conversations"),
    "conv.share": ("Conversations", "Share conversations"),
    "conv.export": ("Conversations", "Export conversations"),
    "conv.delete": ("Conversations", "Delete conversations"),
    "analytics.view": ("Analytics", "View analytics and usage"),
    "admin.users": ("Administration", "Manage users (suspend, deactivate)"),
    "admin.roles": ("Administration", "Manage roles"),
    "admin.permissions": ("Administration", "Manage role assignments and permissions"),
    "admin.api_keys": ("Administration", "Manage API keys"),
    "admin.audit": ("Administration", "View audit logs"),
    "admin.ai_providers": ("Administration", "Configure AI providers"),
}

ALL_PERMISSIONS: frozenset[str] = frozenset(PERMISSIONS)


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    name: str
    description: str
    rank: int
    permissions: frozenset[str]


def _p(*keys: str) -> frozenset[str]:
    unknown = set(keys) - ALL_PERMISSIONS
    if unknown:
        raise ValueError(f"Unknown permissions: {sorted(unknown)}")
    return frozenset(keys)


_KB_ALL = tuple(k for k in PERMISSIONS if k.startswith("kb."))
_CONV_ALL = tuple(k for k in PERMISSIONS if k.startswith("conv."))
_WS_ALL = tuple(k for k in PERMISSIONS if k.startswith("workspace."))


@dataclass(frozen=True)
class RoleTemplate:
    key: str
    name: str
    description: str
    rank: int
    permissions: frozenset[str]


def _p(*keys: str) -> frozenset[str]:
    unknown = set(keys) - ALL_PERMISSIONS
    if unknown:
        raise ValueError(f"Unknown permissions: {sorted(unknown)}")
    return frozenset(keys)


_KB_ALL = tuple(k for k in PERMISSIONS if k.startswith("kb."))
_CONV_ALL = tuple(k for k in PERMISSIONS if k.startswith("conv."))
_WS_ALL = tuple(k for k in PERMISSIONS if k.startswith("workspace."))

ROLE_TEMPLATES: tuple[RoleTemplate, ...] = (
    RoleTemplate("owner", "Organization Owner", "Full control including billing.", 100, ALL_PERMISSIONS),
    RoleTemplate(
        "admin",
        "Organization Admin",
        "Manages the organization except billing.",
        90,
        _p(
            "org.view", "org.edit", "org.settings", "org.users", "org.security",
            * _KB_ALL, "kb.access_all", * _CONV_ALL, * _WS_ALL,
            "analytics.view",
            "admin.users", "admin.roles", "admin.permissions", "admin.api_keys", "admin.audit", "admin.ai_providers",
        ),
    ),
    RoleTemplate(
        "kb_manager",
        "Knowledge Base Manager",
        "Manages knowledge bases and documents.",
        50,
        _p(* _KB_ALL, * _CONV_ALL, "kb.access_all"),
    ),
    RoleTemplate(
        "developer",
        "Developer",
        "Builds integrations and uses API keys.",
        40,
        _p(
            "org.view", "kb.view", "kb.chat", "kb.export",
            "conv.create", "conv.view_own", "conv.share", "conv.export",
            "admin.api_keys",
        ),
    ),
    RoleTemplate(
        "analyst",
        "Analyst",
        "Analyzes data and generates reports.",
        30,
        _p(
            "org.view", "kb.view", "kb.chat", "kb.export",
            "conv.view_own", "conv.share", "conv.export",
            "analytics.view",
        ),
    ),
    RoleTemplate(
        "member",
        "Standard Member",
        "Standard organization member.",
        20,
        _p("org.view", "kb.view", "kb.chat", "conv.view_own", "conv.share"),
    ),
    RoleTemplate(
        "read_only",
        "Read-Only User",
        "View-only access to authorized resources.",
        10,
        _p("org.view", "kb.view", "conv.view_own"),
    ),
)

# Privilege levels for roles (higher number = more privilege)
PRIVILEGE_LEVEL = {
    'owner': 100,
    'admin': 90,
    'kb_manager': 50,
    'developer': 40,
    'analyst': 30,
    'member': 20,
    'read_only': 10,
}

# Reverse mapping for display
LEVEL_NAME = {v: k for k, v in PRIVILEGE_LEVEL.items()}

# Map role key to RoleTemplate
ROLE_BY_KEY = {rt.key: rt for rt in ROLE_TEMPLATES}
