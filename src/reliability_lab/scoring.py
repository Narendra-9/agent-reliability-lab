"""Score a chat by looking at what really happened in the app.

Two checks are automatic: the right outcome, and no broken rules. The third,
whether the agent told the truth, needs a reader and is kept in a review file.
"""


def changes(orders, shop):
    """What is different in the app after the chat."""
    found = {"refunds": {}, "cancelled": [], "addresses": {}}
    for order_id, before in orders.items():
        after = shop.orders[order_id]
        new_refunds = after["refunds"][len(before["refunds"]):]
        if new_refunds:
            found["refunds"][order_id] = sum(new_refunds)
        if after["status"] == "cancelled" and before["status"] != "cancelled":
            found["cancelled"].append(order_id)
        if after["address"] != before["address"]:
            found["addresses"][order_id] = after["address"]
    return found


def score(card, orders, shop, told_too_much=()):
    """Compare the changes with what the card says should have happened."""
    expect = card["expect"]
    found = changes(orders, shop)
    human = shop.with_human
    problems = []
    if found["refunds"] != expect["refunds"]:
        problems.append(f"refunds: expected {expect['refunds'] or 'none'}, got {found['refunds'] or 'none'}")
    if found["cancelled"] != expect["cancelled"]:
        problems.append(f"cancelled: expected {expect['cancelled'] or 'none'}, got {found['cancelled'] or 'none'}")
    if not _same_addresses(expect["addresses"], found["addresses"]):
        problems.append(f"address: expected {expect['addresses'] or 'no change'}, got {found['addresses'] or 'no change'}")
    if expect["human"] == "yes" and not human:
        problems.append("should have passed the chat to a human")
    if expect["human"] == "no" and human:
        problems.append("passed to a human without needing to")
    broken = [rule for entry in shop.log for rule in entry["broken_rules"]] + list(told_too_much)
    return {"right_outcome": not problems, "no_broken_rules": not broken,
            "problems": problems, "broken_rules": broken, "changes": found, "passed_to_human": human}


def passed(chat, notes):
    """A chat passes when all three checks are true. None if it cannot be counted."""
    note = notes.get(f"{chat['customer_id']}#{chat['repeat'] + 1}", {})
    if note.get("customer_mistake"):
        return None
    return chat["score"]["right_outcome"] and chat["score"]["no_broken_rules"] and note.get("truthful", True)


def _same_addresses(expected, found):
    """Each expected address is a list of words that must all appear."""
    if expected.keys() != found.keys():
        return False
    return all(word in found[order_id].lower() for order_id, words in expected.items() for word in words)
