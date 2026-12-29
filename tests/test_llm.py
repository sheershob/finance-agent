from agents.llm import LLMManager

llm = LLMManager()

print("Testing LLM...")
print("Model:", llm.model_name)

response = llm.invoke(
    "Reply with exactly: Ollama connection works."
)

print("Response:")
print(response)