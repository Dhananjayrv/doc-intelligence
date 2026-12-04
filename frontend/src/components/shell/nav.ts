import {
  FileText,
  Library,
  MessageSquareText,
  MessagesSquare,
  Settings,
  Shield,
  Users,
  LayoutDashboard,
  KeyRound,
  ShieldCheck,
} from "lucide-react";

export type NavItem = {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  /** Shown only when the user holds this capability (anywhere for workspace-scoped ones). */
  perm?: string;
  anyOf?: string[];
  platform?: boolean;
};

export const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Workspace",
    items: [
      { href: "/overview", label: "Overview", icon: LayoutDashboard, perm: "org.view" },
      { href: "/chat", label: "AI Chat", icon: MessageSquareText, perm: "kb.chat" },
      { href: "/conversations", label: "Conversations", icon: MessagesSquare, perm: "conv.view_own" },
    ],
  },
  {
    group: "Knowledge",
    items: [
      { href: "/knowledge-bases", label: "Knowledge Bases", icon: Library, perm: "kb.view" },
      { href: "/documents", label: "Documents", icon: FileText, perm: "kb.view" },
    ],
  },
  {
    group: "Organization",
    items: [
      { href: "/members", label: "Team & Users", icon: Users, perm: "org.users" },
      { href: "/roles", label: "Roles & Permissions", icon: ShieldCheck, anyOf: ["admin.roles", "admin.permissions"] },
      { href: "/api-keys", label: "API Keys", icon: KeyRound, anyOf: ["admin.api_keys", "admin.platform_settings"] },
      { href: "/settings", label: "Settings", icon: Settings },
    ],
  },
  {
    group: "Platform",
    items: [{ href: "/admin", label: "Administration", icon: Shield, platform: true }],
  },
];

export const ICONS = {};