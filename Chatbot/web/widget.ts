import "./widget.css";

type Reply = {
  answer: string;
  sources: { title: string; href: string }[];
};

/**
 * Validate the help API response fields needed by the widget.
 *
 * @param value - Untrusted decoded JSON response.
 * @returns True if it contains answer text and structurally valid sources.
 */
function isReply(value: unknown): value is Reply {
  if (!value || typeof value !== "object") return false;
  const { answer, sources } = value as Partial<Reply>;
  /**
   * Validate one source record before displaying any links.
   *
   * @param source - Source candidate from the response.
   * @returns True when the record has a text title and href.
   */
  return typeof answer === "string" && Array.isArray(sources) && sources.every(source =>
    source && typeof source.title === "string" && typeof source.href === "string",
  );
}

/**
 * Mount the Ask Signova dialog with bounded local history and request cleanup.
 *
 * @param host - DOM node that receives the widget.
 * @param endpoint - URL to which help questions are posted.
 * @returns Cleanup callback that removes the widget and aborts a pending request.
 */
/** Release the widget and its current request when its owner unmounts. */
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

  /** Open the help dialog from its launcher and focus the question field. */
  launch.addEventListener("click", () => {
    panel.showModal();
    input.focus();
  });
  /** Close the help dialog when its close button is clicked. */
  close.addEventListener("click", () => panel.close());
  /** Restore keyboard focus to the chat launcher when the dialog closes. */
  panel.addEventListener("close", () => launch.focus());
  /**
   * Dismiss the help dialog when the backdrop receives a click.
   *
   * @param event - Dialog mouse event used to check the target.
   */
  panel.addEventListener("click", event => {
    if (event.target === panel) panel.close();
  });

  /**
   * Append a direction-aware question or answer and scroll it into view.
   *
   * @param text - Message text to insert as plain text.
   * @param kind - Role controlling the row's visual style.
   * @returns DOM row where the caller can attach source links.
   */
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

  /**
   * Submit one help question, render the validated answer and source links, and keep the three
   * most recent successful questions.
   *
   * @param question - Trimmed question to send with the locally held history.
   * @returns Promise that settles after rendering the answer or updating the retry message.
   */
  async function ask(question: string) {
    if (!question || request) return;
    const controller = new AbortController();
    request = controller;
    /** Abort the active help request if it takes more than twelve seconds. */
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

  /**
   * Intercept form submission and send the trimmed question through the help API.
   *
   * @param event - Browser submit event whose default navigation is suppressed.
   */
  form.addEventListener("submit", event => {
    event.preventDefault();
    void ask(input.value.trim());
  });
  /**
   * Bind each suggested prompt to the same question flow as the input.
   *
   * @param button - Suggested question button to wire up.
   */
  prompts.querySelectorAll("button").forEach(button => {
    /** Focus the input and submit the clicked suggestion's text. */
    button.addEventListener("click", () => {
      input.focus();
      void ask(button.textContent?.trim() ?? "");
    });
  });

  /** Mark the widget inactive, abort the outstanding request, and remove its DOM. */
  return () => {
    disposed = true;
    request?.abort();
    widget.remove();
  };
}
