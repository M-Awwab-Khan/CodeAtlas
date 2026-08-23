export type SyncState = "idle" | "queued" | "syncing" | "failed" | "paused";

export interface UserRead {
  id: string;
  email: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface CurrentSyncProgress {
  stage: string;
  chunks_embedded: number;
  chunks_reused: number;
}

export interface RepositoryStatus {
  id: string;
  full_name: string | null;
  provider: string;
  default_branch: string;
  sync_state: SyncState;
  sync_error: string | null;
  indexed_commit_sha: string | null;
  head_commit_sha: string | null;
  current_sync: CurrentSyncProgress | null;
  last_sync_at: string | null;
  tier: string;
  pause_reason: string | null;
}

export interface SnapshotRead {
  id: string;
  commit_sha: string;
  status: string;
  trigger: string;
  files_added: number;
  files_modified: number;
  files_deleted: number;
  chunks_embedded: number;
  chunks_reused: number;
  sections_regenerated: number;
  started_at: string;
  completed_at: string | null;
}

export interface SearchHit {
  chunk_key: string;
  file_path: string;
  symbol_path: string | null;
  start_line: number;
  end_line: number;
  content: string;
  score: number;
  retrieval_source: string;
}

export interface SearchResponse {
  query: string;
  hits: SearchHit[];
}

export interface FileContent {
  path: string;
  content: string;
  line_count: number;
}

export interface SectionSummary {
  slug: string;
  title: string;
  state: string;
  low_confidence: boolean;
  ordering: number;
}

export interface ChapterRead {
  id: string;
  slug: string;
  title: string;
  kind: string;
  ordering: number;
  sections: SectionSummary[];
}

export interface CitationOut {
  file_path: string;
  start_line: number;
  end_line: string | number;
  commit_sha: string;
}

export interface SectionContent {
  slug: string;
  chapter_slug: string;
  chapter_title: string;
  title: string;
  content_md: string;
  state: string;
  low_confidence: boolean;
  generated_at_commit: string;
  generator: string;
  citations: CitationOut[];
}

export interface ChatSessionRead {
  id: string;
  repo_id: string;
  title: string | null;
  created_at: string;
}

export interface ChatMessageRead {
  id: string;
  role: "user" | "assistant";
  content: string;
  answered_at_commit: string | null;
  confidence: "grounded" | "partial" | "ungrounded" | null;
  created_at: string;
}

export type ChatFrame =
  | { type: "status"; stage: "retrieving" | "generating" }
  | { type: "token"; text: string }
  | { type: "citation"; path: string; start: number; end: number }
  | { type: "sections"; items: Array<{ slug: string; title: string }> }
  | {
      type: "done";
      confidence: "grounded" | "partial" | "ungrounded";
      message_id: string;
      commit: string | null;
    }
  | { type: "error"; code: string; message: string };
