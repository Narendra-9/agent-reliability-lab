const DOWN = 'The backend is not running. Start it and try again.';

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error(DOWN);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Something went wrong. Try again.');
  }
  return response;
}

const withBody = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

export const get = async (path) => (await request(path)).json();
export const post = async (path) => (await request(path, { method: 'POST' })).json();
export const put = (path, body) => request(path, withBody('PUT', body));

// The answer comes as one JSON object per line: pieces of text, then "done" or "error".
export async function ask(path, text, onText) {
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
      onText(event.text);
    }
  }
}
