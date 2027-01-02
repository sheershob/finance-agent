"""Interactive, tool-using agent for post-analysis financial-plan questions."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel, ValidationError

from agents.llm import LLMConnectionError, LLMManager, LLMProvider
from schemas.analysis import FinancialAnalysis
from tools.what_if_calculator import (
    AdditionalMonthlySavingsInput,
    SavingsScenario,
    WhatIfCalculator,
)


class ChatResponse(BaseModel):
    """A user-facing response and optional rendered scenario metadata."""

    content: str
    scenario: SavingsScenario | None = None


class ChatAgent:
    """Answers a bounded set of questions using only analysis data and safe tools."""

    MAX_TOOL_ROUNDS = 3

    def __init__(
        self,
        model: str | None = None,
        chat_model: Any | None = None,
        calculator: WhatIfCalculator | None = None,
        provider: LLMProvider = "ollama",
    ) -> None:
        self.chat_model = chat_model or LLMManager(
            model=model, provider=provider
        ).llm
        self.calculator = calculator or WhatIfCalculator()

    def answer(
        self,
        question: str,
        analysis: FinancialAnalysis,
        history: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        """Run the bounded LLM/tool loop for one user message."""
        tools = self._tools_for(analysis)
        try:
            bound_model = self.chat_model.bind_tools(tools)
        except Exception as exc:
            raise LLMConnectionError(
                "The selected model could not enable Plan Chat tools. "
                "Choose a tool-capable model and try again."
            ) from exc

        messages = [SystemMessage(content=self._system_prompt())]
        messages.extend(self._history_messages(history or []))
        messages.append(HumanMessage(content=question.strip()))
        scenario: SavingsScenario | None = None

        for _ in range(self.MAX_TOOL_ROUNDS):
            try:
                response = bound_model.invoke(messages)
            except Exception as exc:
                raise LLMConnectionError(
                    "Plan Chat could not reach the selected LLM provider. "
                    "Please try again in a moment."
                ) from exc

            if not isinstance(response, AIMessage):
                response = AIMessage(content=str(getattr(response, "content", response)))
            messages.append(response)
            tool_calls = response.tool_calls or []
            if not tool_calls:
                return ChatResponse(content=self._content_text(response.content), scenario=scenario)

            for tool_call in tool_calls:
                result, tool_scenario = self._execute_tool(tool_call, analysis)
                if tool_scenario is not None:
                    scenario = tool_scenario
                messages.append(
                    ToolMessage(
                        content=result,
                        tool_call_id=str(tool_call.get("id", "unknown-tool-call")),
                    )
                )

        return ChatResponse(
            content=(
                "I could not complete that request because it required too many "
                "tool steps. Please rephrase it as one question or one savings scenario."
            ),
            scenario=scenario,
        )

    def _tools_for(self, analysis: FinancialAnalysis):
        @tool("get_financial_summary")
        def get_financial_summary() -> str:
            """Get the current completed financial analysis for grounded plan questions."""
            return json.dumps(analysis.model_dump(mode="json"), ensure_ascii=False)

        @tool("simulate_additional_monthly_savings", args_schema=AdditionalMonthlySavingsInput)
        def simulate_additional_monthly_savings(amount: Decimal) -> str:
            """Project an additional recurring monthly saving amount in INR without changing the plan."""
            scenario = self.calculator.simulate_additional_monthly_savings(
                analysis,
                AdditionalMonthlySavingsInput(amount=amount).amount,
            )
            return json.dumps(scenario.model_dump(mode="json"), ensure_ascii=False)

        return [get_financial_summary, simulate_additional_monthly_savings]

    def _execute_tool(
        self,
        tool_call: dict[str, Any],
        analysis: FinancialAnalysis,
    ) -> tuple[str, SavingsScenario | None]:
        name = tool_call.get("name")
        arguments = tool_call.get("args") or {}
        if name == "get_financial_summary":
            return json.dumps(analysis.model_dump(mode="json"), ensure_ascii=False), None

        if name == "simulate_additional_monthly_savings":
            try:
                parsed = AdditionalMonthlySavingsInput.model_validate(arguments)
                scenario = self.calculator.simulate_additional_monthly_savings(
                    analysis, parsed.amount
                )
            except ValidationError as exc:
                return self._tool_error("The savings amount must be a positive number.", exc), None
            return json.dumps(scenario.model_dump(mode="json"), ensure_ascii=False), scenario

        return json.dumps(
            {"error": f"Tool '{name}' is not available for Plan Chat."}, ensure_ascii=False
        ), None

    def _history_messages(self, history: list[dict[str, Any]]) -> list[BaseMessage]:
        messages: list[BaseMessage] = []
        for item in history[-12:]:
            content = str(item.get("content", "")).strip()
            if not content:
                continue
            if item.get("role") == "assistant":
                messages.append(AIMessage(content=content))
            elif item.get("role") == "user":
                messages.append(HumanMessage(content=content))
        return messages

    def _system_prompt(self) -> str:
        return """You are Plan Chat for an Indian personal-finance planner.
Answer only questions about the user's completed financial analysis. Use the
get_financial_summary tool before giving factual figures about the plan. For a
request to save a stated amount more each month, call
simulate_additional_monthly_savings exactly once with the positive INR amount.
Do not change the plan, invent expense cuts, promise investment returns, or
provide broad financial advice outside this analysis. Explain scenario results
as temporary projections and repeat that extra savings must come from lower
spending or higher income. Use ₹ and concise, friendly language. If a request
is outside scope, say that Plan Chat can explain this plan or model additional
monthly savings."""

    def _content_text(self, content: Any) -> str:
        if isinstance(content, str) and content.strip():
            return content.strip()
        return "I could not generate a text response. Please try again."

    def _tool_error(self, message: str, exc: ValidationError) -> str:
        return json.dumps({"error": message, "details": exc.errors()}, default=str)
