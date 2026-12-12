import { FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, ChatMessage } from "../data/dryadApi";

const STORAGE_KEY = "dryad_copilot_session";
const SUGGESTIONS = ["What is Dryad AI?", "What is NDVI?", "How is ignition risk calculated?", "How does risk-aware routing work?"];

function ForestMark() {
  return <svg viewBox="0 0 32 32" fill="none" aria-hidden="true">
    <path d="M16 9 9 17h4l-4 5h6v5h3v-5h6l-4-5h4L16 9Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" />
    <path d="m25 3 .9 2.3L28 6l-2.1.8L25 9l-.9-2.2L22 6l2.1-.7L25 3Z" fill="currentColor" />
  </svg>;
}

function readSession(): ChatMessage[] {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "[]");
    if (Array.isArray(value)) return value.filter((item): item is ChatMessage =>
      !!item && (item.role === "user" || item.role === "assistant") && typeof item.content === "string");
  } catch { /* start a fresh session when stored data is malformed */ }
  return [];
}

export default function ChatbotWidget() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>(readSession);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => { sessionStorage.setItem(STORAGE_KEY, JSON.stringify(messages)); }, [messages]);
  useEffect(() => { if (open) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [messages, busy, open]);

  async function send(question: string, retry = false) {
    const value = question.trim();
    if (!value || busy) return;
    const prior = retry && messages[messages.length - 1]?.role === "user" ? messages.slice(0, -1) : messages;
    const userMessage: ChatMessage = { role: "user", content: value };
    if (!retry) setMessages([...prior, userMessage]);
    setInput("");
    setError(null);
    setBusy(true);
    try {
      const result = await api.chatbot(value, prior.slice(-8));
      setMessages((current) => [...current, { role: "assistant", content: result.answer }]);
      // Sources belong to the response. Keep them alongside it without changing the API payload.
      if (result.sources.length) setSources((current) => ({ ...current, [prior.length + 1]: result.sources }));
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.detail : "Something went wrong. Please try again.");
    } finally { setBusy(false); }
  }

  const [sources, setSources] = useState<Record<number, string[]>>({});

  return <>
    {!open && <button className="copilot-launch" onClick={() => setOpen(true)} aria-label="Ask Dryad AI">
      <span className="copilot-launch-mark"><ForestMark /></span><span>Ask Dryad</span>
    </button>}
    {open && <section className="copilot-panel glass" aria-label="Dryad Copilot" aria-live="polite">
      <header className="copilot-head">
        <span className="copilot-avatar"><ForestMark /></span><div className="copilot-title"><strong>Dryad Copilot</strong><small>Forest intelligence assistant</small></div>
        <button className="copilot-icon" onClick={() => setOpen(false)} aria-label="Minimize chat" title="Minimize">−</button>
        <button className="copilot-icon" onClick={() => setOpen(false)} aria-label="Close chat" title="Close">×</button>
      </header>
      <div className="copilot-messages" role="log" aria-label="Conversation">
        {!messages.length && <div className="copilot-welcome"><span className="copilot-welcome-mark"><ForestMark /></span><h3>Ask the forest.</h3><p>Explore Dryad AI data, models, and methods.</p>
          <div className="copilot-suggestions">{SUGGESTIONS.map((suggestion) => <button key={suggestion} onClick={() => void send(suggestion)} disabled={busy}>{suggestion}<span>↗</span></button>)}</div>
        </div>}
        {messages.map((message, index) => {
          if (!message.content) return null;
          const refs = message.role === "assistant" ? sources[index] : undefined;
          return <article className={`copilot-message ${message.role}`} key={`${index}-${message.role}`}>
            <div className="copilot-bubble">{message.content}</div>
            {!!refs?.length && <details className="copilot-sources"><summary>View sources <span>{refs.length}</span></summary><ul>{refs.map((source) => <li key={source}>{source}</li>)}</ul></details>}
          </article>;
        })}
        {busy && <div className="copilot-message assistant"><div className="copilot-bubble copilot-typing" aria-label="Dryad Copilot is typing"><i/><i/><i/></div></div>}
        {error && <div className="copilot-error" role="alert"><strong>Couldn’t get a response</strong><span>{error}</span><button onClick={() => { const last = messages[messages.length - 1]; if (last?.role === "user") void send(last.content, true); }}>Retry</button></div>}
        <div ref={endRef}/>
      </div>
      <form className="copilot-compose" onSubmit={(event: FormEvent) => { event.preventDefault(); void send(input); }}>
        <textarea value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(input); } }} placeholder="Ask about the forest…" rows={1} maxLength={2000} aria-label="Your question" />
        <button type="submit" disabled={busy || !input.trim()} aria-label="Send message">↑</button>
        <small>Grounded in Dryad project data</small>
      </form>
    </section>}
  </>;
}
