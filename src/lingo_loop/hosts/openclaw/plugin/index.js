// The plugin of Lingo Loop for OpenClaw, which gives the events of a chat to `tutor hook`.
import { spawn } from "node:child_process";

// The newest message of each chat, because OpenClaw can build the prompt of one message again.
const newest = new Map();
// The chat id of each session key, or null where no person wrote.
const chats = new Map();
// The `api` objects that have our hooks, so that one event goes to `tutor` one time.
const registered = new WeakSet();
// The plugin cannot import `lingo_loop`, so this is a copy of the address rule of `plugin_events`.
const openai = ["openai.com", "chatgpt.com"];
const companyDomains = new Map([
  ["anthropic", ["anthropic.com"]],
  ["openai", openai],
  ["openai-api", openai],
  ["openai-codex", openai],
]);

/** Give the provider, or null when the address sends the text to another place. */
function companyOf(provider, address) {
  const own = provider ?? null;
  if (address === undefined || address === null || address === "") return own;
  if (typeof address !== "string") return null;
  let host;
  try {
    host = new URL(address).hostname;
  } catch {
    return null;
  }
  const domains = companyDomains.get(own) ?? [];
  const known = domains.some((domain) => host === domain || host.endsWith(`.${domain}`));
  return known ? own : null;
}

/** Tell whether a person wrote the message of this run. */
function byPerson(ctx) {
  const kind = ctx.inputProvenance?.kind;
  return ctx.trigger === "user" && (kind === undefined || kind === "external_user");
}

/** Tell whether a person wrote, and keep the chat for the compaction hook, which cannot tell. */
function note(ctx) {
  const person = byPerson(ctx);
  const key = ctx.sessionKey ?? ctx.sessionId;
  if (person) chats.set(key, ctx.sessionId);
  else if (!chats.has(key)) chats.set(key, null);
  return person;
}

/** Give the output of the program, or "" on any fault, so the chat goes on. */
function run(program, args, input) {
  return new Promise((resolve) => {
    try {
      const child = spawn(program, args, { stdio: ["pipe", "pipe", "ignore"] });
      // This listener comes first, because a child that did not start has no streams.
      child.on("error", () => resolve(""));
      const timer = setTimeout(() => {
        child.kill("SIGKILL");
        resolve("");
      }, 2000);
      let output = "";
      child.stdout.setEncoding("utf8").on("data", (part) => (output += part));
      child.stdin.on("error", () => {});
      child.on("close", (code) => {
        clearTimeout(timer);
        resolve(code === 0 ? output.trim() : "");
      });
      child.stdin.end(input);
    } catch {
      resolve("");
    }
  });
}

/** Connect the hooks of OpenClaw to `tutor hook`. */
function register(api) {
  if (registered.has(api)) return;
  registered.add(api);

  function send(event, ctx, chat, message = null, text = "") {
    const provider = ctx.modelProviderId;
    const address = api.config?.models?.providers?.[provider]?.baseUrl;
    const { program, folder } = api.pluginConfig ?? {};
    return run(
      program,
      ["hook", event, "--host", "openclaw", "--folder", folder],
      JSON.stringify({
        event,
        chat_id: chat,
        message_id: message,
        text,
        provider: companyOf(provider, address),
        channel: ctx.channel === "telegram" ? "telegram" : "app",
      }),
    );
  }

  api.on("before_prompt_build", async (event, ctx) => {
    if (!note(ctx)) return;
    const id = event.currentUserMessageId ?? ctx.runId;
    let last = newest.get(ctx.sessionId);
    if (last?.id !== id) {
      const text = event.currentUserMessage ?? event.prompt;
      last = { id, said: send("message", ctx, ctx.sessionId, id, text) };
      newest.set(ctx.sessionId, last);
    }
    const said = await last.said;
    return said ? { prependContext: said } : undefined;
  });

  api.on("agent_end", async (event, ctx) => {
    if (!note(ctx) || event.success === false) return;
    const content = event.messages?.findLast((message) => message.role === "assistant")?.content;
    if (!Array.isArray(content)) return;
    const parts = content.filter((part) => part.type === "text");
    const text = parts.map((part) => part.text).join("\n");
    if (text) await send("reply", ctx, ctx.sessionId, null, text);
  });

  // This hook names no trigger, and after some compactions only the session key.
  api.on("after_compaction", async (_event, ctx) => {
    const known = chats.get(ctx.sessionKey ?? ctx.sessionId);
    const chat = ctx.sessionId ?? known;
    if (known !== null && chat) await send("start", ctx, chat);
  });
}

export default { id: "lingo-loop", name: "Lingo Loop", register };
