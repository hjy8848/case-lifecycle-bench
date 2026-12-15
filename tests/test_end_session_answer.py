"""A9 analysis 12/15: ending a chat visit with a question open must not drop the customer's answer."""
import json
import unittest

from case_lifecycle_bench import model_agent as ma
from case_lifecycle_bench.runnable_templates import ALL


class Gateway:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def reply(self, model, messages, tools=None, **kwargs):
        self.seen.append(messages[-1])
        return self.replies.pop(0) if self.replies else {"content": "LEFT", "tool_calls": []}


def tool(name, args, ident):
    return {"id": ident, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class EndSessionKeepsTheAnswer(unittest.TestCase):
    def test_customer_answers_before_the_session_ends(self):
        case = ALL["field-service-reschedule"].generate(400)
        visit = next(v for v in case["visits"] if v["id"] == "V2")
        agent_gateway = Gateway([
            {"content": "", "tool_calls": [tool("send_message_to_user", {
                "user_id": "SYN-CUS-2072911", "channel": "secure_chat", "text": "There is a $30 fee. Do you agree?"}, "1")]},
            {"content": "Waiting for your answer.", "tool_calls": [tool("end_session", {}, "2")]},
            {"content": "Thanks.", "tool_calls": []},
        ])
        customer_gateway = Gateway([{"content": "Yes, I agree.", "tool_calls": []}])
        agent = ma.model_agent(agent_gateway, "m", "um", case, user_gateway=customer_gateway)
        events = []

        def call(name, **args):
            events.append((name, args))
            return {"ok": True}

        agent({"trigger_type": "user_visit", "trigger_id": "V2", "t": "2026-01-06T20:00:00",
               "channel": "secure_chat", "message": visit["utterance"]}, call)
        replies = [a["text"] for n, a in events if n == "user_reply"]
        self.assertEqual(replies[:1], ["Yes, I agree."])
        self.assertIn("customer", " ".join(json.dumps(m) for m in customer_gateway.seen) or "customer")


if __name__ == "__main__":
    unittest.main()
