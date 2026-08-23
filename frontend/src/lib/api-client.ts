import { clearToken, getToken } from "@/lib/auth"

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = "ApiError"
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getToken()
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  })

  if (response.status === 401) {
    clearToken()
    window.location.assign("/login")
    throw new ApiError(401, "Session expired")
  }
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = await response.json()
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* keep statusText */
    }
    throw new ApiError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

function jsonBody(data: unknown): RequestInit {
  return { method: "POST", body: JSON.stringify(data) }
}

export const api = {
  auth: {
    async login(email: string, password: string) {
      const form = new URLSearchParams({ username: email, password })
      const token = await fetch(`${API_BASE_URL}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: form.toString(),
      })
      if (!token.ok) throw new ApiError(token.status, "Incorrect email or password")
      return (await token.json()) as { access_token: string; token_type: string }
    },
    register(email: string, password: string) {
      return request<void>("/auth/register", jsonBody({ email, password }))
    },
    me() {
      return request<{ id: string; email: string }>("/auth/me")
    },
  },

  repositories: {
    list() {
      return request<
        Array<{
          id: string
          full_name: string | null
          default_branch: string
          sync_state: string
          sync_error: string | null
          indexed_commit_sha: string | null
          current_sync: { stage: string; chunks_embedded: number; chunks_reused: number } | null
        }>
      >("/repositories")
    },
    connect(full_name: string, default_branch = "main") {
      return request<{ id: string }>("/repositories", {
        ...jsonBody({ full_name, default_branch }),
        headers: { Prefer: "return=representation" },
      })
    },
    get(repoId: string) {
      return request<{
        id: string
        full_name: string | null
        sync_state: string
        sync_error: string | null
        indexed_commit_sha: string | null
        current_sync: { stage: string; chunks_embedded: number; chunks_reused: number } | null
        tier: string
        pause_reason: string | null
      }>(`/repositories/${repoId}`)
    },
    remove(repoId: string) {
      return request<void>(`/repositories/${repoId}`, { method: "DELETE" })
    },
    sync(repoId: string) {
      return request<{ state: string }>(`/repositories/${repoId}/sync`, { method: "POST" })
    },
    snapshots(repoId: string) {
      return request<
        Array<{
          id: string
          commit_sha: string
          status: string
          trigger: string
          files_added: number
          chunks_embedded: number
          chunks_reused: number
          started_at: string
        }>
      >(`/repositories/${repoId}/snapshots`)
    },
  },

  search(repoId: string, query: string, limit = 10) {
    return request<{ query: string; hits: Array<{
      chunk_key: string
      file_path: string
      symbol_path: string | null
      start_line: number
      end_line: number
      content: string
      score: number
      retrieval_source: string
    }> }>(
      `/repositories/${repoId}/search?q=${encodeURIComponent(query)}&limit=${limit}`,
    )
  },

  fileContent(repoId: string, path: string) {
    return request<{ path: string; content: string; line_count: number }>(
      `/repositories/${repoId}/files/${path}`,
    )
  },

  docs: {
    chapters(repoId: string) {
      return request<
        Array<{
          id: string
          slug: string
          title: string
          kind: string
          sections: Array<{
            slug: string
            title: string
            state: string
            low_confidence: boolean
          }>
        }>
      >(`/repositories/${repoId}/chapters`)
    },
    section(repoId: string, slug: string) {
      return request<{
        slug: string
        chapter_slug: string
        chapter_title: string
        title: string
        content_md: string
        state: string
        low_confidence: boolean
        generated_at_commit: string
        citations: Array<{ file_path: string; start_line: number; end_line: number }>
      }>(`/repositories/${repoId}/sections/${slug}`)
    },
  },

  chat: {
    createSession(repoId: string) {
      return request<{ id: string }>(`/repositories/${repoId}/sessions`, jsonBody({}))
    },
    messages(sessionId: string) {
      return request<
        Array<{
          id: string
          role: "user" | "assistant"
          content: string
          answered_at_commit: string | null
          confidence: "grounded" | "partial" | "ungrounded" | null
          created_at: string
        }>
      >(`/sessions/${sessionId}/messages`)
    },
  },
}

export function websocketUrl(sessionId: string): string {
  const base = API_BASE_URL.replace(/^http/, "ws")
  const token = getToken() ?? ""
  return `${base}/sessions/${sessionId}/stream?token=${encodeURIComponent(token)}`
}
