// The service's API (service.py). Same origin: the page is served by the service itself.

export interface Translation {
  source: string;
  target: string | null;
}

export interface ToolCall {
  name: string;
  args: Record<string, unknown>;
  error: string | null;
}

export interface WordsResponse {
  answer: string;
  words: string[];
  translations: Translation[];
  missing: string[];
  tool_calls: ToolCall[];
  steps: number;
  seconds: number;
  model: string;
}

export interface Health {
  status: string;
  model: string;
  languages: string[];
}

export class ApiError extends Error {}

async function explain(response: Response): Promise<ApiError> {
  if (response.status === 401 || response.status === 403) {
    return new ApiError(
      "Not allowed (HTTP " + response.status + "). The service is private: open this page through " +
        "`gcloud run services proxy lingograph-agent --region asia-northeast1 --port 8080`.",
    );
  }
  let detail: unknown = response.statusText;
  try {
    detail = (await response.json()).detail ?? detail;
  } catch {
    // not JSON: keep the status text
  }
  if (Array.isArray(detail)) {
    // FastAPI's validation errors: [{msg: ...}, ...]
    detail = detail.map((d: { msg?: string }) => d.msg ?? JSON.stringify(d)).join("; ");
  }
  return new ApiError(`HTTP ${response.status}: ${String(detail)}`);
}

export async function getHealth(): Promise<Health> {
  const response = await fetch("/health");
  if (!response.ok) throw await explain(response);
  return response.json();
}

export async function postWords(request: string, signal?: AbortSignal): Promise<WordsResponse> {
  const response = await fetch("/words", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request }),
    signal,
  });
  if (!response.ok) throw await explain(response);
  return response.json();
}
