import "./widget.css";

type Reply = {
  answer: string;
  sources: { title: string; href: string }[];
};

function isReply(value: unknown): value is Reply {
  if (!value || typeof value !== "object") return false;
  const { answer, sources } = value as Partial<Reply>;
  return typeof answer === "string" && Array.isArray(sources) && sources.every(source =>
    source && typeof source.title === "string" && typeof source.href === "string",
  );
}

export function mountChatbot(host: HTMLElement, endpoint: string): () => void {
  const widget = document.createElement("div");
  widget.className = "signova-chat";
  widget.innerHTML = `
    <button type="button" class="signova-chat-launch" aria-haspopup="dialog">Ask Signova</button>
    <dialog class="signova-chat-panel" aria-labelledby="signova-chat-title">
      <header class="signova-chat-header">
        <div>
          <h2 id="signova-chat-title">Ask Signova</h2>
          <p>Help with recognition, the library, and your transcript.</p>
        </div>
        <button type="button" class="signova-chat-close" aria-label="Close chat">×</button>
      </header>
      <div class="signova-chat-log" role="log" aria-label="Conversation"></div>
      <div class="signova-chat-prompts" aria-label="Suggested questions">
        <button type="button">How many words can I sign?</button>
        <button type="button">Why is word recognition slower?</button>
        <button type="button">Can I download my transcript?</button>
      </div>
      <p class="signova-chat-status" role="status"></p>
      <form class="signova-chat-form">
        <input type="text" aria-label="Your question" placeholder="Ask about Signova…" dir="auto" maxlength="500" required>
        <button type="submit">Send</button>
      </form>
    </dialog>`;
  host.append(widget);

  const panel = widget.querySelector("dialog")!;
  const launch = widget.querySelector<HTMLButtonElement>(".signova-chat-launch")!;
  const close = widget.querySelector<HTMLButtonElement>(".signova-chat-close")!;
  const log = widget.querySelector<HTMLDivElement>(".signova-chat-log")!;
  const prompts = widget.querySelector<HTMLDivElement>(".signova-chat-prompts")!;
  const status = widget.querySelector<HTMLParagraphElement>(".signova-chat-status")!;
  const form = widget.querySelector("form")!;
  const input = form.querySelector("input")!;
  const send = form.querySelector("button")!;
  const history: string[] = [];
  let request: AbortController | null = null;
  let disposed = false;

  launch.addEventListener("click", () => {
    panel.showModal();
    input.focus();
  });
  close.addEventListener("click", () => panel.close());
  panel.addEventListener("close", () => launch.focus());
  panel.addEventListener("click", event => {
    if (event.target === panel) panel.close();
  });

  function message(text: string, kind: "question" | "answer") {
    const row = document.createElement("div");
    row.className = `signova-chat-${kind}`;
    const copy = document.createElement("p");
    copy.dir = "auto";
    copy.textContent = text;
    row.append(copy);
    log.append(row);
    log.scrollTop = log.scrollHeight;
    return row;
  }

  async function ask(question: string) {
    if (!question || request) return;
    const controller = new AbortController();
    request = controller;
    const timeout = window.setTimeout(() => controller.abort(), 12000);
    const row = message(question, "question");
    input.value = "";
    send.disabled = true;
    prompts.hidden = true;
    status.textContent = "Looking up Signova help…";

    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, history }),
        signal: controller.signal,
      });
      if (!response.ok) throw new Error(String(response.status));
      const reply: unknown = await response.json();
      if (!isReply(reply)) throw new Error("Invalid help response");
      if (disposed) return;
      const answer = message(reply.answer, "answer");
      const links = document.createElement("div");
      links.className = "signova-chat-sources";
      for (const source of reply.sources) {
        if (!source.href.startsWith("/")) continue;
        const link = document.createElement("a");
        link.href = source.href;
        if (link.origin !== window.location.origin) continue;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = source.title;
        links.append(link);
      }
      if (links.childElementCount) answer.append(links);
      history.push(question);
      if (history.length > 3) history.shift();
      status.textContent = "";
      log.scrollTop = log.scrollHeight;
    } catch (error) {
      if (disposed) return;
      row.remove();
      input.value ||= question;
      prompts.hidden = history.length > 0;
      status.textContent = error instanceof Error && error.message === "429"
        ? "Too many questions. Try again in a moment."
        : "Couldn’t get an answer. Try again.";
    } finally {
      window.clearTimeout(timeout);
      request = null;
      if (!disposed) send.disabled = false;
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    void ask(input.value.trim());
  });
  prompts.querySelectorAll("button").forEach(button => {
    button.addEventListener("click", () => {
      input.focus();
      void ask(button.textContent?.trim() ?? "");
    });
  });

  return () => {
    disposed = true;
    request?.abort();
    widget.remove();
  };
}
