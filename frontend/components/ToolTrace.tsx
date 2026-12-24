import type { ToolResult, TurnEvent } from "@/lib/types";

type Step = { id: string; name: string; args?: Record<string, unknown>; result?: ToolResult };

/** Every tool call of one turn, one line each. Open a line for the full result. */
export function ToolTrace({ events, running }: { events: TurnEvent[]; running: boolean }) {
  const steps = toSteps(events);
  if (!steps.length) return null;
  return (
    <ol className="trace" aria-label="Tool calls">
      {steps.map((step) => (
        <li key={step.id}>
          <details>
            <summary>
              <code>{step.name}</code> <span>{describeArgs(step.args)}</span>
              <span className={isProblem(step) ? "outcome problem" : "outcome"}>
                {step.result ? describeResult(step.result) : running ? "Working" : "No answer"}
              </span>
            </summary>
            <pre tabIndex={0}>
              {JSON.stringify({ arguments: step.args, result: step.result?.result }, null, 2)}
            </pre>
          </details>
        </li>
      ))}
    </ol>
  );
}

/** Join each call with its result. A call that Genie refused itself has only a result. */
function toSteps(events: TurnEvent[]): Step[] {
  const steps = new Map<string, Step>();
  for (const event of events) {
    if (event.type === "tool_call") {
      const { id, name, arguments: args } = event.data;
      steps.set(id, { id, name, args });
    } else if (event.type === "tool_result") {
      const { id, name } = event.data;
      steps.set(id, { ...(steps.get(id) ?? { id, name }), result: event.data });
    }
  }
  return [...steps.values()];
}

function isProblem(step: Step): boolean {
  return step.result !== undefined && step.result.status !== "ok";
}

function describeArgs(args: Record<string, unknown> = {}): string {
  return Object.entries(args)
    .map(([name, value]) => `${name}: ${Array.isArray(value) ? value.join(", ") : value}`)
    .join("; ");
}

/** The result in a few words. Its fields come from shrink() in backend/app/genie/tools.py. */
function describeResult({ status, result }: ToolResult): string {
  if (status !== "ok") return String(result.message ?? status);
  if (Array.isArray(result.restaurants)) {
    return result.restaurants.length ? `${result.restaurants.length} restaurants` : "Nothing found";
  }
  if (Array.isArray(result.dishes)) return `${result.dishes.length} dishes you can have`;
  return String(result.cart ?? result.order ?? "Done");
}
