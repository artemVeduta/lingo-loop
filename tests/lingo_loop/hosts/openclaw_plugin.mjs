// Loads the plugin with a fake `api` of OpenClaw, runs the calls of standard input and prints the results.
import { openSync, readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const { default: plugin } = await import(pathToFileURL(process.argv[2]));
const { pluginConfig, config, registrations, together, noFiles, calls } = JSON.parse(readFileSync(0, "utf8"));
const handlers = {};
const api = { pluginConfig, config, on: (name, handler) => (handlers[name] ??= []).push(handler) };
for (let i = 0; i < registrations; i++) plugin.register(api);

async function run([name, event, ctx]) {
  let result = null;
  for (const handler of handlers[name]) result = (await handler(event, ctx)) ?? result;
  return result;
}

// Takes each free file of the process, so that the next start of a program fails.
if (noFiles) {
  try {
    for (;;) openSync("/dev/null");
  } catch {}
}

const results = [];
if (together) results.push(...(await Promise.all(calls.map(run))));
else for (const call of calls) results.push(await run(call));
console.log(JSON.stringify(results));
