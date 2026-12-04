# Enterprise Document Intelligence — Frontend

Next.js 15 (App Router) frontend for the **Enterprise Document Intelligence / Advanced RAG Assistant**.

## Tech Stack

- **Framework**: Next.js 15 (App Router, React 19)
- **Styling**: Tailwind CSS + CSS Variables (light/dark themes)
- **UI Components**: Radix UI primitives + custom components
- **State**: TanStack Query (server state) + React Context (auth)
- **API**: Custom typed client with automatic token refresh
- **E2E Tests**: Playwright

## Quick Start

```bash
cd frontend
npm install
npm run dev                    # UI at http://localhost:3000
npm run build                  # Production build
npm run typecheck              # TypeScript check
npm run test:e2e               # Playwright E2E tests
```

## Project Structure

```
frontend/
├── src/
│   ├── app/                    # Next.js App Router pages
│   │   ├── (auth)/             # Login, register, password reset
│   │   ├── (app)/              # Main app layout (requires auth)
│   │   │   ├── chat/           # RAG chat interface with citations
│   │   │   ├── documents/      # Document upload, list, management
│   │   │   ├── admin/          # Admin dashboard (users, roles, KBs)
│   │   │   └── settings/       # Org settings, AI providers, API keys
│   │   ├── layout.tsx          # Root layout with providers
│   │   └── globals.css         # Tailwind + CSS variables
│   ├── components/
│   │   ├── chat/               # ChatMessage, SourcesPanel, CitationLink
│   │   ├── documents/          # UploadZone, DocumentTable, DocumentCard
│   │   ├── admin/              # UserTable, RoleEditor, KBManager
│   │   ├── ui/                 # Button, Input, Card, Badge, etc. (Radix-based)
│   │   └── layout/             # Sidebar, Header, MobileNav
│   ├── lib/
│   │   ├── api.ts              # Typed API client with auth interceptors
│   │   ├── auth.ts             # Token storage, refresh logic
│   │   ├── queryClient.ts      # TanStack Query configuration
│   │   └── utils.ts            # Formatters, validators
│   └── hooks/
│       ├── useAuth.ts
│       ├── useDocuments.ts
│       ├── useChat.ts
│       └── useOrganizations.ts
├── public/                     # Static assets (favicon, logos)
├── e2e/                        # Playwright tests
├── package.json
├── tailwind.config.ts
├── tsconfig.json
├── next.config.mjs
├── Dockerfile
└── README.md
```

## Key Features

| Feature | Implementation |
|---------|----------------|
| **Chat with Citations** | Streaming tokens, expandable Sources panel, clickable page/section locators |
| **Document Upload** | Drag-drop zone, progress, format validation, async ingestion status |
| **Admin Dashboard** | User management, role grants, KB settings, API key management |
| **Auth** | Access token (memory) + Refresh token (httpOnly cookie), auto-refresh |
| **Theming** | CSS variables, light/dark mode, persisted preference |

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `NEXT_PUBLIC_API_URL` | Backend API base URL | `http://localhost:8000` |
| `NEXT_PUBLIC_WS_URL` | WebSocket URL for streaming | `ws://localhost:8000` |

## Docker

```bash
docker build -t doc-intelligence/frontend .
docker run -p 3000:3000 doc-intelligence/frontend
```

## E2E Testing

```bash
npm run test:e2e              # Headless
npm run test:e2e:ui           # Playwright UI
```

Tests cover: auth flows, chat with citations, document upload, admin actions.