"""Use the real pages in a real browser. The AI is a fake with fixed answers, so this is free.

Build the pages first: cd frontend && npm ci && npm run build"""

import re
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect

from reliability_lab.limits import BUSY, Limits
from reliability_lab.server import WEB, create_app

REFUND = {"order_id": "QB1207", "items": [{"name": "Butter Naan", "problem": "missing", "customer_words": "naan was missing"}]}


def fake_agent(messages, on_text=None, **_):
    """Asks for the order, then refunds the naan, then says so."""
    refunded = any(call["function"]["name"] == "refund" for message in messages for call in message.get("tool_calls") or [])
    if not refunded and any(message["role"] == "user" and "4821" in message["content"] for message in messages):
        return {"content": "", "tool_calls": [{"function": {"name": "refund", "arguments": REFUND}}]}
    text = "I refunded **₹60**." if messages[-1]["role"] == "tool" else "What is your order number?"
    if on_text:
        if "busy" in messages[-1]["content"]:
            on_text(BUSY)
            time.sleep(1)
        on_text(text)
    return {"content": text}


@pytest.fixture
def site():
    assert WEB.exists(), "Build the pages first: cd frontend && npm ci && npm run build"
    config = uvicorn.Config(create_app(fake_agent, limits=Limits(messages_per_chat=3)), port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "The server did not start."
        time.sleep(0.02)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join()


@pytest.fixture(autouse=True)
def no_errors_or_outside_calls(page):
    """The page may not crash, and the test may not need the internet."""
    crashes = []
    page.on("pageerror", crashes.append)
    page.route(re.compile(r"^https://"), lambda route: route.abort())
    yield
    assert not crashes


def send(page, text):
    page.get_by_label("Your message").fill(text)
    page.get_by_role("button", name="Send").click()


def test_a_refund_a_thumbs_down_and_a_reload(page, site):
    page.goto(site)
    expect(page.get_by_text("Chats are saved, so don't share personal details.")).to_be_visible()
    page.get_by_role("button", name="An item was missing").click()
    expect(page.get_by_text("What is your order number?")).to_be_visible()

    send(page, "QB1207, digits 4821. The naan was missing.")
    expect(page.get_by_text("I refunded ₹60.")).to_be_visible()
    side = page.get_by_role("complementary")
    expect(side.get_by_text("Gave a refund")).to_be_visible()
    expect(side.get_by_text("No rules broken")).to_be_visible()

    page.get_by_role("button", name="Bad answer").last.click()
    page.get_by_role("button", name="Too slow").click()
    expect(page.get_by_text("Thanks, saved.")).to_be_visible()

    page.reload()
    expect(page.get_by_text("I refunded ₹60.")).to_be_visible()
    expect(page.get_by_role("button", name="Too slow")).to_have_attribute("aria-pressed", "true")

    send(page, "Thanks")
    expect(page.get_by_text("What is your order number?")).to_have_count(2)
    send(page, "One more")
    expect(page.get_by_role("alert")).to_contain_text("message limit")
    expect(page.get_by_label("Your message")).to_have_value("One more")  # so it is not lost

    page.get_by_role("button", name="New chat").click()
    expect(page.get_by_role("heading", name="You're the customer")).to_be_visible()


def test_a_busy_agent_says_so(page, site):
    page.goto(site)
    send(page, "Are you busy?")
    expect(page.get_by_text("The agent is busy, one moment")).to_be_visible()
    expect(page.get_by_text("What is your order number?")).to_be_visible()
    expect(page.get_by_text("The agent is busy, one moment")).to_have_count(0)


def test_reading_a_failed_chat(page, site):
    page.goto(site)
    page.get_by_role("link", name="Results").click()
    expect(page.get_by_role("heading", name="The final agent handled 92% of chats correctly.")).to_be_visible()
    page.get_by_role("link", name="Refunds need a reason").first.click()
    expect(page.get_by_role("button", name="Failed (7)")).to_be_visible()
    page.get_by_role("link", name="Changes the story").first.click()
    expect(page.get_by_text("I did not like the kadai chicken")).to_be_visible()
    page.go_back()
    expect(page.get_by_role("button", name="All (90)")).to_be_visible()


@pytest.mark.parametrize("place", ["", "#/results", "#/results/08-refund-reasons", "#/results/08-refund-reasons/fresh-cheating-01/2"])
def test_pages_fit_on_a_phone(page, site, place):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(f"{site}/{place}")
    expect(page.get_by_role("heading", level=2).first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") == 375


def test_a_page_waits_while_the_app_is_starting(page, site):
    answers = [502, 502]

    def host(route):
        if answers:
            route.fulfill(status=answers.pop(), json={"message": "Application failed to respond"})
        else:
            route.continue_()

    page.route("**/api/results/08-refund-reasons", host)
    page.goto(f"{site}/#/results/08-refund-reasons")
    expect(page.get_by_text("Loading the results…")).to_be_visible()
    expect(page.get_by_role("link", name="All tests")).to_be_visible()
    expect(page.get_by_text("Loading the results…")).to_have_count(0, timeout=10_000)
    expect(page.get_by_role("alert")).to_have_count(0)
    assert answers == []


def test_a_message_is_not_sent_twice(page, site):
    sent = []

    def host(route):
        sent.append(1)
        route.fulfill(status=502, json={"message": "Application failed to respond"})

    page.route("**/api/chats/*/messages", host)
    page.goto(site)
    page.get_by_role("button", name="An item was missing").click(timeout=5000)
    expect(page.get_by_text("The app is starting. Try again in a few seconds.")).to_be_visible()
    assert len(sent) == 1
