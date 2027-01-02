from decimal import Decimal

import pytest
from langchain_core.messages import AIMessage

from agents.chat_agent import ChatAgent
from agents.llm import OllamaConnectionError
from tests.what_if_calculator import make_analysis


class FakeToolModel:
    def __init__(self, responses):
        self.responses = list(responses)
        self.invocations = []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    def invoke(self, messages):
        self.invocations.append(messages)
        return self.responses.pop(0)


def tool_call(name, args, call_id="call-1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def test_chat_agent_executes_savings_tool_and_returns_final_answer():
    model = FakeToolModel(
        [
            tool_call("simulate_additional_monthly_savings", {"amount": "5000"}),
            AIMessage(content="Saving ₹5,000 more each month improves your projection."),
        ]
    )

    response = ChatAgent(chat_model=model).answer(
        "What if I save ₹5k more?", make_analysis()
    )

    assert response.scenario is not None
    assert response.scenario.after.monthly_surplus == Decimal("10000.00")
    assert "₹5,000" in response.content
    assert len(model.invocations) == 2


def test_chat_agent_rejects_unknown_tool_but_allows_model_to_recover():
    model = FakeToolModel(
        [
            tool_call("delete_financial_plan", {}),
            AIMessage(content="I can only explain this plan or model extra monthly savings."),
        ]
    )

    response = ChatAgent(chat_model=model).answer("Delete my plan", make_analysis())

    assert response.scenario is None
    assert "only explain" in response.content


def test_chat_agent_returns_a_tool_error_for_invalid_savings_arguments():
    model = FakeToolModel(
        [
            tool_call("simulate_additional_monthly_savings", {"amount": "0"}),
            AIMessage(content="Please provide a positive monthly savings amount."),
        ]
    )

    response = ChatAgent(chat_model=model).answer("Save nothing", make_analysis())

    assert response.scenario is None
    assert "positive" in response.content


def test_chat_agent_stops_repeated_tool_calls():
    model = FakeToolModel([tool_call("get_financial_summary", {}, f"call-{i}") for i in range(3)])

    response = ChatAgent(chat_model=model).answer("What is my surplus?", make_analysis())

    assert "too many tool steps" in response.content


def test_chat_agent_reports_model_failure():
    class FailingModel:
        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            raise RuntimeError("Ollama unavailable")

    with pytest.raises(OllamaConnectionError):
        ChatAgent(chat_model=FailingModel()).answer("What is my surplus?", make_analysis())
