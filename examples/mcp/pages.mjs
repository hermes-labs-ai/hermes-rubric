// Replay at the SDK request boundary. No server, network or model.
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { readFileSync } from 'node:fs';

const [trace] = JSON.parse(readFileSync(new URL('./traces.json', import.meta.url)));
const [temperature, humidity] = trace.tools;
const reading = trace.cases[0];
temperature.outputSchema = {
  type: 'object', properties: { celsius: { type: 'number' } }, required: ['celsius']
};

for (const [label, extra] of [
  ['valid', { structuredContent: { celsius: 17 } }],
  ['missing', {}],
  ['wrong type', { structuredContent: { celsius: '17' } }]
]) {
  const client = new Client({ name: 'page-replay', version: '1' });
  client.request = async ({ method, params }) => {
    if (method === 'tools/call') return { ...reading.result.result, ...extra };
    if (method !== 'tools/list') throw new Error(method);
    return params?.cursor === 'more'
      ? { tools: [humidity] }
      : { tools: [temperature], nextCursor: 'more' };
  };
  const first = await client.listTools();
  for (const phase of ['first page', 'both pages']) {
    if (phase === 'both pages') await client.listTools({ cursor: first.nextCursor });
    try {
      await client.callTool({ name: reading.tool, arguments: reading.arguments });
      console.log(label, phase, 'accepted');
    } catch (error) {
      if (label === 'valid' || ![-32600, -32602].includes(error.code)) throw error;
      console.log(label, phase, error.message);
    }
  }
}
