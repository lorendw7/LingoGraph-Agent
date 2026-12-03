import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { getHealth, postWords } from "./api";
import type { Health, WordsResponse } from "./api";

const EXAMPLES = [
  "Get 5 easy Spanish words and translate them to English.",
  "Give me 6 intermediate English words with their Chinese translations.",
  "Get 8 advanced Spanish words.",
];
const MAX_LENGTH = 500; // the same limit as the service

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [request, setRequest] = useState(EXAMPLES[0]);
  const [result, setResult] = useState<WordsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => {
    getHealth().then(setHealth, (e: Error) => setError(e.message));
  }, []);

  // A request takes 10-30 seconds: show that something is happening.
  useEffect(() => {
    if (!loading) return;
    const start = Date.now();
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 500);
    return () => clearInterval(timer);
  }, [loading]);

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    const text = request.trim();
    if (!text || loading) return;
    controller.current = new AbortController();
    setLoading(true);
    setElapsed(0);
    setError(null);
    try {
      setResult(await postWords(text, controller.current.signal));
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main>
      <header>
        <h1>LingoGraph</h1>
        <p className="muted">
          {health
            ? `${health.model} · word lists: ${health.languages.join(", ")}`
            : "Ask for words to learn, with or without translations."}
        </p>
      </header>

      <form onSubmit={submit}>
        <label htmlFor="request">Request</label>
        <textarea
          id="request"
          value={request}
          maxLength={MAX_LENGTH}
          rows={3}
          onChange={(e) => setRequest(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) submit();
          }}
        />
        <div className="examples">
          {EXAMPLES.map((example) => (
            <button type="button" key={example} className="chip" onClick={() => setRequest(example)}>
              {example}
            </button>
          ))}
        </div>
        <div className="actions">
          <button type="submit" disabled={loading || !request.trim()}>
            {loading ? `Working… ${elapsed}s` : "Get words"}
          </button>
          {loading && (
            <button type="button" className="secondary" onClick={() => controller.current?.abort()}>
              Cancel
            </button>
          )}
          <span className="muted">
            {request.length}/{MAX_LENGTH} · Ctrl+Enter
          </span>
        </div>
      </form>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {result && <Result result={result} />}
    </main>
  );
}

/** The little Markdown the models use in answers: **bold** and "-"/"*" bullets. Built as React
 * elements, never as HTML, so the model's text cannot inject markup. */
function Markdown({ text }: { text: string }) {
  return (
    <>
      {text.split("\n").map((line, i) => {
        const bullet = /^\s*[-*]\s+/.exec(line);
        const body = bullet ? line.slice(bullet[0].length) : line;
        const parts = body.split(/\*\*(.+?)\*\*/g).map((part, j) => (j % 2 ? <strong key={j}>{part}</strong> : part));
        return (
          <span key={i}>
            {i > 0 && "\n"}
            {bullet ? "• " : ""}
            {parts}
          </span>
        );
      })}
    </>
  );
}

function Result({ result }: { result: WordsResponse }) {
  const translated = result.translations.length > 0;
  return (
    <section>
      <h2>Answer</h2>
      <p className="answer">{result.answer ? <Markdown text={result.answer} /> : <span className="muted">(no answer text)</span>}</p>

      {translated ? (
        <table>
          <thead>
            <tr>
              <th>Word</th>
              <th>Translation</th>
            </tr>
          </thead>
          <tbody>
            {result.translations.map((t) => (
              <tr key={t.source}>
                <td>{t.source}</td>
                <td>{t.target ?? <span className="badge">not translated</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        result.words.length > 0 && (
          <ul className="words">
            {result.words.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        )
      )}

      <details>
        <summary>
          {result.steps} steps · {result.seconds.toFixed(1)} s · {result.model}
        </summary>
        <ol className="calls">
          {result.tool_calls.map((call, i) => (
            <li key={i} className={call.error ? "failed" : undefined}>
              <code>{call.name}</code> <code className="muted">{JSON.stringify(call.args)}</code>
              {call.error && <div className="error">{call.error}</div>}
            </li>
          ))}
          {result.tool_calls.length === 0 && <li className="muted">No tools were called.</li>}
        </ol>
      </details>
    </section>
  );
}
