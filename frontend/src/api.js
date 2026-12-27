const DOWN = 'The backend is not running. Start it and try again.';
const STARTING = 'The app is starting. Try again in a few seconds.';

// The host answers with these while the app wakes up or a new version replaces the old one.
const NOT_READY = [502, 503, 504];
const WAITS = [1000, 2000, 4000, 8000];

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error(DOWN);
  }
  if (NOT_READY.includes(response.status)) throw Object.assign(new Error(STARTING), { notReady: true });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Something went wrong. Try again.');
  }
  return response;
}

const withBody = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

// Only reading is tried again: sending a message twice could do things twice.
export async function get(path) {
  for (const wait of WAITS) {
    try {
      return await (await request(path)).json();
    } catch (problem) {
      if (!problem.notReady) throw problem;
      await new Promise((resolve) => setTimeout(resolve, wait));
    }
  }
  return (await request(path)).json();
}
export const post = async (path) => (await request(path, { method: 'POST' })).json();
export const put = (path, body) => request(path, withBody('PUT', body));

// The answer comes as one JSON object per line: "text" and "busy", then "done" or "error".
export async function ask(path, text, onEvent) {
  const response = await request(path, withBody('POST', { text }));
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = '';
  for (;;) {
    const { value, done } = await reader.read().catch(() => ({ done: true }));
    if (done) throw new Error('The answer stopped before the end. Start a new chat.');
    const lines = (rest + value).split('\n');
    rest = lines.pop();
    for (const event of lines.map((line) => JSON.parse(line))) {
      if (event.type === 'error') throw new Error(event.detail);
      if (event.type === 'done') return event;
      onEvent(event);
    }
  }
}
