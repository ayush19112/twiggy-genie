import type { TurnEvent } from "./types";

/** The server answered, but with an error. The message can be shown to the user. */
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Call the backend and read its JSON. The browser sends the login cookie by itself. */
export async function api<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await request(method, path, body);
  return response.status === 204 ? (undefined as T) : response.json();
}

/** Send a chat message and give each server-sent event as it arrives.
 *  EventSource cannot send a POST, so this reads the body of fetch. */
export async function* stream(path: string, body: unknown): AsyncGenerator<TurnEvent> {
  const response = await request("POST", path, body);
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    // A blank line ends an event. The last part may be incomplete, so it waits for more.
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop()!;
    for (const block of blocks) yield parseEvent(block);
  }
}

function parseEvent(block: string): TurnEvent {
  const [event, data] = block.split("\n");
  return {
    type: event.replace("event: ", ""),
    data: JSON.parse(data.replace("data: ", "")),
  } as TurnEvent;
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Could not reach the server. Check your connection and try again.");
  }
  if (response.ok) return response;
  if (response.status === 401 && path !== "/api/auth/login") window.location.assign("/login");
  throw new ApiError(response.status, await errorText(response));
}

/** FastAPI sends {detail: "text"}, or for bad input {detail: [{loc, msg}]}. */
async function errorText(response: Response): Promise<string> {
  const detail = (await response.json().catch(() => null))?.detail;
  if (typeof detail === "string") return detail[0].toUpperCase() + detail.slice(1) + ".";
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". ");
  return `The server had a problem (${response.status}). Try again.`;
}
