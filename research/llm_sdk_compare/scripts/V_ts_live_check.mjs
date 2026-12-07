// Small live check of the TypeScript AI SDK (ai@7) through OpenRouter.
//
// Run from a scratch dir that has `npm i ai@7.1.1 @openrouter/ai-sdk-provider @ai-sdk/openai-compatible zod`:
//   cp scripts/V_ts_live_check.mjs <scratch>/ && cd <scratch> && node V_ts_live_check.mjs > out.json
// Needs OPENROUTER_QA_KEY in the environment. The key is read from the environment only and is never logged:
// the fetch wrapper records request *bodies* (JSON) and response status, never headers.
//
// Cases (per model): tool round-trip, streamed tool-call deltas, structured output, and reasoning replayed on a
// second turn (checks whether reasoning_details / signatures are in the outgoing request body).
import { generateText, streamText, tool, Output, stepCountIs } from 'ai';
import { createOpenRouter } from '@openrouter/ai-sdk-provider';
import { createOpenAICompatible } from '@ai-sdk/openai-compatible';
import { z } from 'zod';

const MODELS = ['anthropic/claude-haiku-5.5', 'openai/gpt-5.4-mini'];
const requests = [];

const recordingFetch = async (url, init) => {
  let body = null;
  try {
    body = init?.body ? JSON.parse(init.body) : null;
  } catch {
    body = '<non-json>';
  }
  const res = await fetch(url, init);
  requests.push({ url: String(url).replace(/\?.*$/, ''), status: res.status, body });
  return res;
};

const openrouter = createOpenRouter({
  apiKey: process.env.OPENROUTER_QA_KEY,
  fetch: recordingFetch,
});
const compat = createOpenAICompatible({
  name: 'openrouter-compat',
  baseURL: 'https://openrouter.ai/api/v1',
  apiKey: process.env.OPENROUTER_QA_KEY,
  fetch: recordingFetch,
  includeUsage: true,
});

const weather = tool({
  description: 'Get the current temperature for a city in Celsius.',
  inputSchema: z.object({ city: z.string() }),
  execute: async ({ city }) => ({ city, celsius: city.toLowerCase().includes('paris') ? 18 : 25 }),
});

const costOf = r => {
  const steps = r.steps ?? [];
  let c = 0;
  for (const s of steps) c += s.providerMetadata?.openrouter?.usage?.cost ?? 0;
  return c;
};

const summarizeRequest = req => {
  const msgs = req?.body?.messages ?? [];
  const assistant = msgs.filter(m => m.role === 'assistant');
  return {
    url: req?.url,
    status: req?.status,
    n_messages: msgs.length,
    assistant_keys: assistant.map(m => Object.keys(m).sort()),
    assistant_has_reasoning_details: assistant.some(m => Array.isArray(m.reasoning_details) && m.reasoning_details.length > 0),
    reasoning_detail_types: assistant.flatMap(m => (m.reasoning_details ?? []).map(d => d.type)),
    reasoning_detail_has_signature: assistant.some(m => (m.reasoning_details ?? []).some(d => typeof d.signature === 'string' && d.signature.length > 0)),
    reasoning_detail_has_encrypted: assistant.some(m => (m.reasoning_details ?? []).some(d => d.type === 'reasoning.encrypted' && d.data)),
    assistant_has_reasoning_field: assistant.some(m => typeof m.reasoning === 'string' || typeof m.reasoning_content === 'string'),
    request_reasoning_param: req?.body?.reasoning ?? null,
  };
};

async function run(name, fn) {
  const before = requests.length;
  const t0 = Date.now();
  try {
    const out = await fn();
    return { name, ok: true, ms: Date.now() - t0, ...out, n_requests: requests.length - before };
  } catch (e) {
    return { name, ok: false, ms: Date.now() - t0, error: `${e?.name}: ${String(e?.message).slice(0, 300)}`, n_requests: requests.length - before };
  }
}

const results = [];
let totalCost = 0;

for (const modelId of MODELS) {
  const model = openrouter(modelId, { usage: { include: true } });

  results.push(await run(`${modelId} tool_roundtrip`, async () => {
    const r = await generateText({
      model,
      tools: { weather },
      stopWhen: stepCountIs(3),
      maxOutputTokens: 300,
      prompt: 'Use the weather tool for Paris, then answer in one short sentence.',
    });
    totalCost += costOf(r);
    const toolCalls = r.steps.flatMap(s => s.toolCalls);
    return { steps: r.steps.length, tool_calls: toolCalls.map(t => ({ name: t.toolName, input: t.input })), text: r.text.slice(0, 160), finish: r.finishReason, cost: costOf(r) };
  }));

  results.push(await run(`${modelId} stream_tool_deltas`, async () => {
    const r = streamText({
      model,
      tools: { weather },
      toolChoice: 'required',
      stopWhen: stepCountIs(1),
      maxOutputTokens: 200,
      prompt: 'Call the weather tool for Lisbon.',
    });
    const counts = {};
    for await (const part of r.fullStream) counts[part.type] = (counts[part.type] ?? 0) + 1;
    const steps = await r.steps;
    const c = steps.reduce((a, s) => a + (s.providerMetadata?.openrouter?.usage?.cost ?? 0), 0);
    totalCost += c;
    const calls = steps.flatMap(s => s.toolCalls);
    return { part_counts: counts, tool_calls: calls.map(t => ({ name: t.toolName, input: t.input })), cost: c };
  }));

  results.push(await run(`${modelId} structured_output`, async () => {
    const r = await generateText({
      model,
      maxOutputTokens: 300,
      output: Output.object({ schema: z.object({ city: z.string(), country: z.string(), population_millions: z.number() }) }),
      prompt: 'Give the capital of Portugal with its country and approximate population in millions.',
    });
    totalCost += costOf(r);
    return { output: r.output, cost: costOf(r), response_format_sent: requests.at(-1)?.body?.response_format?.type ?? null };
  }));
}

// Reasoning replay: turn 1 with reasoning + a tool, turn 2 replays response.messages. Inspect the turn-2 request.
for (const [label, mk] of [
  ['openrouter-provider', id => openrouter(id, { usage: { include: true }, reasoning: { max_tokens: 1024 } })],
  ['openai-compatible', id => compat(id)],
]) {
  for (const modelId of MODELS) {
    results.push(await run(`${modelId} reasoning_replay via ${label}`, async () => {
      const model = mk(modelId);
      // Generic provider: the top-level, provider-agnostic `reasoning` option (ai@7) maps to reasoning.effort.
      const extra = {};
      const reasoningOpt = label === 'openai-compatible' ? { reasoning: 'low' } : {};
      const r1 = await generateText({
        model,
        tools: { weather },
        // toolChoice stays 'auto': Anthropic does not allow extended thinking with a forced tool choice.
        stopWhen: stepCountIs(1),
        maxOutputTokens: 1500,
        prompt: 'Which is warmer right now, Paris or Rome? Reason about it, then call the weather tool for Paris first.',
        ...reasoningOpt,
        ...extra,
      });
      totalCost += costOf(r1);
      const reasoningParts = r1.responseMessages
        .flatMap(m => (Array.isArray(m.content) ? m.content : []))
        .filter(p => p.type === 'reasoning');
      const before = requests.length;
      const r2 = await generateText({
        model,
        tools: { weather },
        maxOutputTokens: 400,
        messages: [{ role: 'user', content: 'Which is warmer right now, Paris or Rome? Reason about it, then call the weather tool for Paris first.' }, ...r1.responseMessages],
        ...reasoningOpt,
        ...extra,
      });
      totalCost += costOf(r2);
      return {
        turn1_reasoning_parts: reasoningParts.length,
        turn1_reasoning_text_chars: reasoningParts.reduce((a, p) => a + (p.text?.length ?? 0), 0),
        turn1_reasoning_provider_option_keys: reasoningParts.map(p => Object.entries(p.providerOptions ?? {}).map(([k, v]) => `${k}:${Object.keys(v ?? {}).join('|')}`)),
        turn1_usage_reasoning_tokens: r1.usage?.outputTokenDetails?.reasoningTokens ?? null,
        turn2_request: summarizeRequest(requests[before]),
        turn2_text: r2.text.slice(0, 120),
        turn2_finish: r2.finishReason,
        cost: costOf(r1) + costOf(r2),
      };
    }));
  }
}

console.log(JSON.stringify({ ran_at: new Date().toISOString(), ai_version: '7.1.1', total_openrouter_cost_usd: totalCost, results }, null, 1));
