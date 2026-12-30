"""Identifiers typed into the chat never reach the agent (or its memory); red-flag checks still see the original text."""
import test_api  # noqa: F401  (sets the demo env vars before the app is imported)
from menoease_api import writer
from test_api import H, client  # noqa: F401


class FakeAgent:
    seen = []

    @staticmethod
    def live():
        return True

    @staticmethod
    def chat(conn, uid, message):
        FakeAgent.seen.append(message)
        return dict(text="Your sleep was shorter this week.", mode="open_chat", tools=[], generated_by="MenoEase agent (test)")


def test_agent_gets_scrubbed_message(H, monkeypatch):
    FakeAgent.seen = []
    monkeypatch.setattr(writer, "AG", FakeAgent)
    r = client.post("/api/chat", headers=H, json={"message": "my name is Jane Smith, call me at 212-555-0188 about my sleep"}).json()
    assert FakeAgent.seen == ["my name is [NAME], call me at [PHONE] about my sleep"]
    assert set(r["privacy_scrubbed"]) == {"NAME", "PHONE"}


def test_red_flags_use_the_original_text(H, monkeypatch):
    FakeAgent.seen = []
    monkeypatch.setattr(writer, "AG", FakeAgent)
    r = client.post("/api/chat", headers=H, json={"message": "my number is 212-555-0188 and I have chest pain"}).json()
    assert r["escalated"] and FakeAgent.seen == []


def test_mock_chat_reports_nothing_removed(H):
    r = client.post("/api/chat", headers=H, json={"message": "How did I sleep this week?"}).json()
    assert r["privacy_scrubbed"] == []
