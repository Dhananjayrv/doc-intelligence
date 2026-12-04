"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.chat import Citation, Conversation, ConversationShare, Message, MessageFeedback
from app.models.knowledge import (
    Chunk,
    ChunkEmbedding,
    Document,
    DocumentVersion,
    KnowledgeBase,
)
from app.models.platform import (
    ActivityEvent,
    AIProviderConfig,
    ApiKey,
    AuditEvent,
    Credential,
    Job,
    UsageRecord,
)
from app.models.rbac import ResourceGrant, Role, RoleAssignment, RolePermission
from app.models.tenancy import (
    Department,
    EmailToken,
    Invitation,
    Membership,
    Organization,
    Team,
    TeamMember,
    User,
    UserSession,
    Workspace,
    WorkspaceMember,
)

__all__ = [
    "ActivityEvent", "AIProviderConfig", "ApiKey", "AuditEvent", "Chunk", "ChunkEmbedding", "Citation", "Conversation",
    "ConversationShare", "Credential", "Department", "Document", "DocumentVersion", "EmailToken",
    "Invitation", "Job", "KnowledgeBase", "Membership", "Message", "MessageFeedback",
    "Organization", "ResourceGrant", "Role", "RoleAssignment", "RolePermission",
    "Team", "TeamMember", "UsageRecord", "User", "UserSession", "Workspace",
    "WorkspaceMember",
]