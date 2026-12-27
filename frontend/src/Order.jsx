export const STATUS = { placed: 'Placed', cooking: 'Cooking', picked_up: 'Picked up', delivered: 'Delivered', delivery_failed: 'Never delivered', cancelled: 'Cancelled' };

const Row = ({ name, value, className }) => <div className={className}><dt>{name}</dt><dd>{value}</dd></div>;

export default function Order({ order }) {
  return (
    <div className="paper">
      <article className="ticket">
        <div className="top">
          <strong>{order.order_id}</strong>
          <span className={`status ${order.status}`}>{STATUS[order.status]}</span>
        </div>
        <dl className="items">
          {order.items.map((item) => <Row key={item.name} name={item.name} value={`₹${item.price}`} />)}
          <Row name="Total" value={`₹${order.total}`} className="total" />
        </dl>
        <dl>
          {order.hours_since_delivery !== null && <Row name="Delivered" value={`${order.hours_since_delivery} h ago`} />}
          <Row name="Address" value={order.address} />
          {order.refunds.length > 0 && <Row name="Refunded" value={order.refunds.map((r) => `₹${r}`).join(' + ')} className="refunded" />}
        </dl>
        <p className="secret">Your phone ends in {order.phone_last4}</p>
      </article>
    </div>
  );
}
