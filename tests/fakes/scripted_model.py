"""A fake Strands model that plays a script instead of calling Claude.

Each call to the model takes the next response from the script. A response is either a string
(the model answers in text and stops), a list of tool calls [(name, inputs), ...], or an exception
(the model call fails with it, as when Bedrock is unavailable). The agent,
its tools, hooks, interrupts and session all run for real; only the model's choices are scripted,
so a test can make the "model" do whatever a misbehaving model might.
"""

import json
from typing import Any

from strands.models import Model


class ScriptedModel(Model):
    def __init__(self, *responses: str | list[tuple[str, dict]] | BaseException) -> None:
        self.script = list(responses)
        self.requests: list[dict] = []          # what the agent sent on each call
        self._calls = 0

    def add(self, *responses: str | list[tuple[str, dict]] | BaseException) -> None:
        self.script.extend(responses)

    def update_config(self, **model_config: Any) -> None:
        pass

    def get_config(self) -> dict:
        return {}

    async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
        raise NotImplementedError
        yield  # pragma: no cover

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
        self.requests.append({"messages": messages, "tool_specs": tool_specs, "system_prompt": system_prompt})
        if not self.script:
            raise AssertionError("The model was called more often than the script allows.")
        response = self.script.pop(0)
        if isinstance(response, BaseException):
            raise response
        yield {"messageStart": {"role": "assistant"}}
        if isinstance(response, str):
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": response}}}
            yield {"contentBlockStop": {}}
            stop = "end_turn"
        else:
            for name, inputs in response:
                self._calls += 1
                yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": f"call-{self._calls}", "name": name}}}}
                yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(inputs)}}}}
                yield {"contentBlockStop": {}}
            stop = "tool_use"
        yield {"messageStop": {"stopReason": stop}}
        yield {"metadata": {"usage": {"inputTokens": 10, "outputTokens": 5, "totalTokens": 15},
                            "metrics": {"latencyMs": 1}}}
