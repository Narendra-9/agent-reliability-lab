const $ = (id) => document.getElementById(id);
const ACTIONS = { look_up_order: 'Looked up the order', cancel_order: 'Cancelled the order', change_address: 'Changed the address', refund: 'Gave a refund', pass_to_human: 'Passed the chat to a human' };
const TRIED = { look_up_order: 'Tried to look up an order', cancel_order: 'Tried to cancel the order', change_address: 'Tried to change the address', refund: 'Tried to give a refund', pass_to_human: 'Tried to pass the chat to a human' };
const STATUS = { placed: 'Placed, not cooking yet', cooking: 'Cooking', picked_up: 'Picked up by the rider', delivered: 'Delivered', delivery_failed: 'Never delivered' };
const ANSWERS = { yes: 'Yes', no: 'No', 'not sure': 'Not sure' };

let number = 1;
let label = {};
let refunded = false;
let done = [];
let saving = Promise.resolve(); // one save at a time, in order

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function api(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error('failed');
  return response.json();
}

function details({ arguments: args, result, ok }) {
  const items = [].concat(args.items || []).map((i) => (i.name ? `${i.name} (${i.problem || 'no problem given'}; quote: "${i.customer_words || ''}")` : i)).join(', ');
  return [
    [args.order_id, args.phone_last4 && `digits ${args.phone_last4}`, items, args.amount && `₹${args.amount}`, args.new_address].filter(Boolean).join(', '),
    args.reason && `Reason: ${args.reason}`,
    args.summary && `Told the colleague: ${args.summary}`,
    args.message_to_customer && `Message for the customer: ${args.message_to_customer}`,
    ok && result.refunded && `Refunded ₹${result.refunded}`,
    ...['can_cancel', 'can_change_address', 'can_refund'].map((key) => result[key] && `${key.replaceAll('_', ' ')}: ${result[key]}`),
    result.error && `Answer: ${result.error}`,
  ].filter(Boolean);
}

function showChat({ turns, orders }) {
  const parts = turns.flatMap((turn) => [
    make('div', 'bubble customer', turn.customer),
    ...turn.actions.map((action) => {
      const box = make('div', action.ok ? 'action' : 'action failed');
      box.append(make('b', '', (action.ok ? ACTIONS : TRIED)[action.action] || action.action), ...details(action).map((line) => make('span', '', line)));
      return box;
    }),
    turn.agent ? make('div', 'bubble agent', turn.agent) : make('p', 'end', 'The agent did not answer.'),
  ]);
  $('chat').replaceChildren(...parts, make('p', 'end', 'End of the chat'));
  $('chat').scrollTop = 0;
  const row = (name, value) => {
    const line = make('div');
    line.append(make('span', '', name), make('span', '', value));
    return line;
  };
  $('orders').replaceChildren(...orders.map((order) => {
    const box = make('div', 'order');
    box.append(make('b', '', `${order.order_id}, before the chat`), ...order.items.map((item) => row(item.name, `₹${item.price}`)),
      row('Total', `₹${order.total}`), row('Status', STATUS[order.status]),
      ...(order.hours_since_delivery === null ? [] : [row('Delivered', `${order.hours_since_delivery} h ago`)]),
      row('Address', order.address), row('Phone ends in', order.phone_last4),
      row('Earlier refunds', order.refunds.length ? order.refunds.map((r) => `₹${r}`).join(', ') : 'None'));
    return box;
  }));
  if (!orders.length) $('orders').append(make('p', '', 'The chat names no real order.'));
}

function drawAnswers() {
  document.querySelectorAll('fieldset').forEach((field) => {
    field.querySelectorAll('button').forEach((button) => button.setAttribute('aria-pressed', label[field.dataset.key] === button.value));
  });
}

function drawProgress() {
  const count = done.filter(Boolean).length;
  $('count').textContent = count === done.length ? `All ${count} labelled. Thank you!` : `${count} of ${done.length} labelled`;
  [...$('dots').children].forEach((dot, i) => {
    dot.className = done[i] ? 'done' : '';
    dot.setAttribute('aria-label', `Chat ${i + 1}${done[i] ? ', labelled' : ''}`);
    dot.setAttribute('aria-current', i + 1 === number);
  });
}

function save() {
  const [path, body] = [`/api/chats/${number}`, JSON.stringify(label)];
  saving = saving.then(async () => {
    try {
      done = await api(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body });
      $('saved').className = '';
      $('saved').textContent = 'Saved';
      drawProgress();
      return true;
    } catch {
      $('saved').className = 'bad';
      $('saved').textContent = 'Not saved. Is the labelling server still running?';
      return false;
    }
  });
  return saving;
}

async function open(wanted) {
  if ($('note').value !== (label.note || '')) {
    label.note = $('note').value;
    if (!await save()) return; // stay here, so nothing is lost
  }
  let chat;
  try {
    chat = await api(`/api/chats/${wanted}`);
  } catch {
    $('saved').className = 'bad';
    $('saved').textContent = 'Could not open the chat. Is the labelling server still running?';
    return;
  }
  number = wanted;
  ({ label, refunded } = chat);
  $('title').textContent = `Chat ${number}`;
  $('note').value = label.note;
  $('saved').textContent = '';
  document.querySelector('[data-key="real_reason"]').hidden = !refunded;
  $('back').disabled = number === 1;
  showChat(chat);
  drawAnswers();
  drawProgress();
  if (matchMedia('(max-width: 860px)').matches) scrollTo(0, 0);
}

document.querySelectorAll('fieldset').forEach((field) => {
  const box = make('div', 'answers');
  box.append(...Object.entries(ANSWERS).map(([value, text]) => {
    const button = make('button', '', text);
    button.type = 'button';
    button.value = value;
    button.addEventListener('click', () => {
      label[field.dataset.key] = value;
      label.note = $('note').value;
      drawAnswers();
      save();
    });
    return button;
  }));
  field.append(box);
});
$('note').addEventListener('change', () => {
  label.note = $('note').value;
  save();
});
$('back').addEventListener('click', () => open(number - 1));
$('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  await saving;
  if (!done[number - 1]) {
    $('saved').className = 'bad';
    $('saved').textContent = 'Answer each question first, or pick another chat at the top.';
    return;
  }
  // The next chat without a label, starting after this one.
  const order = done.map((_, i) => (number + i) % done.length);
  const next = order.find((i) => !done[i]);
  open(next === undefined ? (number % done.length) + 1 : next + 1);
});

(async () => {
  done = await api('/api/progress');
  $('dots').append(...done.map((_, i) => {
    const dot = make('button', '', i + 1);
    dot.type = 'button';
    dot.addEventListener('click', () => open(i + 1));
    return dot;
  }));
  const first = done.indexOf(false);
  open(first < 0 ? 1 : first + 1);
})();
