import { useEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { AlertTriangle, SendHorizontal } from "lucide-react"
import { api, websocketUrl } from "@/lib/api-client"
import { CitedMarkdown } from "@/features/docs/cited-markdown"
import { cn } from "@/lib/utils"

const CONFIDENCE_META = {
  grounded: { label: "Grounded", tone: "text-emerald-700", dot: "bg-emerald-500" },
  partial: { label: "Partial", tone: "text-amber-700", dot: "bg-amber-500" },
  ungrounded: { label: "Not found in this repository", tone: "text-slate-500", dot: "bg-slate-400" },
} as const

type Confidence = keyof typeof CONFIDENCE_META

interface Citation {
  path: string
  start_line: number
  end_line: number
}

interface Turn {
  role: "user" | "assistant"
  content: string
  citations?: Citation[]
  confidence?: Confidence | null
}

function AssistantTurn({ turn, streaming }: { turn: Turn; streaming?: boolean }) {
  const confidence =
    !streaming && turn.confidence ? CONFIDENCE_META[turn.confidence] ?? null : null

  return (
    <div className="max-w-[85ch]">
      <p className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-600" />
        CodeAtlas
        {!streaming && confidence && (
          <span className={cn("ml-auto inline-flex items-center gap-1.5 font-normal", confidence.tone)}>
            <span className={cn("h-1 w-1 rounded-full", confidence.dot)} />
            {confidence.label}
          </span>
        )}
      </p>

      <div className="mt-2">
        <CitedMarkdown content={turn.content} />
        {streaming && turn.content && (
          <span className="ml-0.5 inline-block h-4 w-[2px] animate-pulse bg-emerald-600 align-middle" />
        )}
      </div>

      {!streaming && turn.citations && turn.citations.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1.5">
          {turn.citations.map((c, i) => (
            <span key={i} className="font-mono text-[11px] text-emerald-800/80">
              [{i + 1}] {c.path}:{c.start_line}–{c.end_line}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export function ChatTab({ repoId }: { repoId: string }) {
  const [session, setSession] = useState<{ id: string } | null>(null)
  const [draft, setDraft] = useState("")
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [transientError, setTransientError] = useState<string | null>(null)

  const messages = useQuery({
    queryKey: ["chat-history", session?.id],
    queryFn: () => api.chat.messages(session!.id),
    enabled: !!session,
    staleTime: Infinity,
    gcTime: Infinity,
  })

  const scrollRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = scrollRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages.data?.length, turns])

  function ensureSession(): Promise<string> {
    if (session) return Promise.resolve(session.id)
    return api.chat.createSession(repoId).then((s) => {
      setSession(s)
      return s.id
    })
  }

  async function send(question: string) {
    if (busy) return
    setBusy(true)
    setStage("Searching the repository")
    setTransientError(null)
    setTurns((prev) => [...prev, { role: "user", content: question }])

    try {
      const sessionId = await ensureSession()
      await new Promise<void>((resolve) => {
        let assistantText = ""
        let assistantCitations: Citation[] = []
        let doneConfidence: Confidence | null = null
        let finished = false

        const socket = new WebSocket(websocketUrl(sessionId))
        const finish = () => {
          if (!finished) {
            finished = true
            resolve()
          }
        }
        socket.onopen = () => {
          socket.send(JSON.stringify({ type: "message", content: question }))
        }
        socket.onmessage = (event) => {
          const frame = JSON.parse(event.data as string)
          switch (frame.type) {
            case "status":
              setStage(frame.stage === "retrieving" ? "Searching the repository" : "Writing the answer")
              break
            case "token":
              setStage(null)
              assistantText += frame.text
              setTurns((prev) => upsertAssistant(prev, assistantText))
              break
            case "citation":
              assistantCitations.push({ path: frame.path, start_line: frame.start, end_line: frame.end })
              break
            case "done":
              doneConfidence = frame.confidence
              finish()
              break
            case "error":
              setTransientError(frame.message)
              setTurns((prev) => prev.filter((t) => !(t.role === "assistant" && t.content === assistantText)))
              finish()
              break
          }
        }
        socket.onerror = finish
        socket.onclose = () => {
          setTurns((prev) => finalizeAssistant(prev, assistantCitations, doneConfidence))
          finish()
        }
      })
    } catch (err) {
      setTransientError(err instanceof Error ? err.message : "Chat failed")
    } finally {
      setBusy(false)
      setStage(null)
    }
  }

  function handleSubmit(event: React.FormEvent) {
    event.preventDefault()
    const question = draft.trim()
    if (question) void send(question)
    setDraft("")
  }

  const historyTurns: Turn[] = (messages.data ?? []).map((m) => ({
    role: m.role,
    content: m.content,
    confidence: (m.confidence as Confidence) ?? undefined,
  }))
  const merged: Turn[] = [...historyTurns, ...turns]

  return (
    <div className="flex h-[calc(100dvh_-_16rem)] min-h-[28rem] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <div ref={scrollRef} className="flex-1 space-y-7 overflow-y-auto px-6 py-6 sm:px-8">
        {merged.length === 0 && !busy && (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
            <SendHorizontal className="h-6 w-6 text-slate-300" />
            <p className="text-sm text-slate-400">
              Ask anything about this repository.
              <br />
              Every answer cites the exact lines it was built from.
            </p>
          </div>
        )}

        {merged.map((turn, i) =>
          turn.role === "user" ? (
            <div key={`u-${i}`} className="flex justify-end">
              <p className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-slate-900 px-4 py-2.5 text-[14px] text-white">
                {turn.content}
              </p>
            </div>
          ) : (
            <AssistantTurn key={`a-${i}`} turn={turn} streaming={busy && i === merged.length - 1} />
          ),
        )}

        {busy && stage && (
          <p className="flex items-center gap-2 text-sm text-slate-400">
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-70" />
              <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-emerald-500" />
            </span>
            {stage}…
          </p>
        )}

        {transientError && (
          <p className="flex items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
            <AlertTriangle className="h-4 w-4 shrink-0" /> {transientError}
          </p>
        )}
      </div>

      <form onSubmit={handleSubmit} className="border-t border-slate-100 p-3.5">
        <div className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-3 py-2 transition-colors focus-within:border-emerald-500 focus-within:ring-4 focus-within:ring-emerald-500/10">
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask about this repository…"
            disabled={busy}
            className="min-w-0 flex-1 bg-transparent text-[15px] text-slate-900 outline-none placeholder:text-slate-400 disabled:text-slate-400"
          />
          <button
            type="submit"
            disabled={busy || !draft.trim()}
            className="rounded-lg bg-emerald-600 p-2 text-white transition-colors hover:bg-emerald-700 disabled:bg-slate-200 disabled:text-slate-400"
            aria-label="Send message"
          >
            <SendHorizontal className="h-4 w-4" />
          </button>
        </div>
      </form>
    </div>
  )
}

function upsertAssistant(turns: Turn[], content: string): Turn[] {
  const last = turns[turns.length - 1]
  if (last?.role === "assistant") {
    return [...turns.slice(0, -1), { ...last, content }]
  }
  return [...turns, { role: "assistant" as const, content }]
}

function finalizeAssistant(
  turns: Turn[],
  citations: Citation[],
  confidence: Confidence | null,
): Turn[] {
  const last = turns[turns.length - 1]
  if (last?.role === "assistant") {
    return [...turns.slice(0, -1), { ...last, citations, confidence }]
  }
  return turns
}

