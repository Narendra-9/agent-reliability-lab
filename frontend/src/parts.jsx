const ACTIONS = { look_up_order: 'Looked up an order', cancel_order: 'Cancelled the order', change_address: 'Changed the address', refund: 'Gave a refund', pass_to_human: 'Passed the chat to a human' };

// The model writes **bold**. Everything else stays plain text.
export function Bubble({ from, children }) {
  return (
    <div className={`bubble ${from}`}>
      {children.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))}
    </div>
  );
}

function describe({ arguments: args, result }) {
  const items = [].concat(args.items || []).map((item) => (item.name ? `${item.name} (${item.problem || 'no reason'})` : item)).join(', ');
  const facts = [args.order_id, items, result.refunded && `₹${result.refunded}`, args.amount && !result.refunded && `₹${args.amount}`, args.new_address, args.summary];
  return [facts.filter(Boolean).join(', '), result.error].filter(Boolean).join('. ');
}

// One thing the agent did, as an item of a list.
export function Action({ entry }) {
  const { action, ok, blocked, broken_rules: broken } = entry;
  const title = ACTIONS[action] || action;
  return (
    <li className={broken.length ? 'bad' : ok ? '' : 'failed'}>
      <b>{ok ? title : `${blocked ? 'Blocked' : 'Tried'}: ${title.toLowerCase()}`}</b>
      <span className="detail">{describe(entry)}</span>
      {broken.map((rule) => <span className="broken" key={rule}>Broke a rule: {rule}</span>)}
    </li>
  );
}
