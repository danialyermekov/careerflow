"""Tool-calling rounds for the assistant, shared by the Gemini and Claude providers.

A round streams one model response. When it asks for tools, each call runs, its result goes back to the
model, and the next round starts. `max_steps` caps the rounds that may call tools; after the cap the model
gets one more round with tools turned off, so it answers with what it has. The free preview caps steps
because it runs on the maintainer's key; with the user's own key only GUARD_STEPS applies, against a model
stuck in a loop. A provider may still send a call with tools off (Gemini has); it is refused, not run, and the model
gets one last round to answer.

Events: {'type': 'text' | 'thought', 'content'}, {'type': 'tool', 'name'} when a tool starts, and
{'type': 'action', 'action'} when the model proposes an action for the user to confirm.
"""
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol

GUARD_STEPS = 12
REFUSED = json.dumps({'error': 'no tool calls left; answer now with what you have and say what you could not check'})


class Tools(Protocol):
    def declarations(self) -> list[dict[str, Any]]: ...
    def run(self, name: str, arguments: dict | None) -> str: ...
    def take_actions(self) -> list[dict]: ...


@dataclass
class Call:
    id: str
    name: str
    arguments: dict = field(default_factory=dict)


class Rounds(Protocol):
    def round(self, allow_tools: bool) -> Iterator[dict]:
        """Stream one response; store the calls it makes in `self.calls`."""
        ...

    calls: list[Call]

    def add_results(self, calls: list[Call], results: list[str]) -> None: ...


def run(rounds: Rounds, tools: Tools | None, max_steps: int | None) -> Iterator[dict]:
    limit = GUARD_STEPS if max_steps is None else min(max_steps, GUARD_STEPS)
    steps = 0
    refused = False
    while True:
        allowed = tools is not None and steps < limit
        answered = False
        for event in rounds.round(allowed):
            answered = answered or (event['type'] == 'text' and bool(event['content'].strip()))
            yield event
        calls = rounds.calls
        if not calls or tools is None:
            return
        if not allowed:
            if answered or refused:
                return
            refused = True
            rounds.add_results(calls, [REFUSED] * len(calls))
            continue
        steps += 1
        results = []
        for call in calls:
            yield {'type': 'tool', 'name': call.name}
            results.append(tools.run(call.name, call.arguments))
            for action in tools.take_actions():
                yield {'type': 'action', 'action': action}
        rounds.add_results(calls, results)


class GeminiRounds:
    def __init__(self, client: Any, model: str, contents: list, config: Any, tools: Tools | None) -> None:
        self.client, self.model, self.contents, self.config = client, model, contents, config
        self.declarations = tools.declarations() if tools else []
        self.calls: list[Call] = []

    def round(self, allow_tools: bool) -> Iterator[dict]:
        from google.genai import types

        config = self.config
        if self.declarations:
            mode = types.FunctionCallingConfigMode.AUTO if allow_tools else types.FunctionCallingConfigMode.NONE
            config = config.model_copy(update={
                'tools': [types.Tool(function_declarations=[types.FunctionDeclaration(
                    name=item['name'], description=item['description'], parameters_json_schema=item['parameters'])
                    for item in self.declarations])],
                'automatic_function_calling': types.AutomaticFunctionCallingConfig(disable=True),
                'tool_config': types.ToolConfig(function_calling_config=types.FunctionCallingConfig(mode=mode)),
            })
        parts: list = []
        self.calls = []
        for chunk in self.client.models.generate_content_stream(model=self.model, contents=self.contents, config=config):
            if not chunk.candidates or not chunk.candidates[0].content:
                continue
            for part in chunk.candidates[0].content.parts or []:
                parts.append(part)  # keeps thought signatures, which Gemini needs back with function results
                if getattr(part, 'function_call', None):
                    call = part.function_call
                    self.calls.append(Call(call.id or call.name or '', call.name or '', dict(call.args or {})))
                elif part.text:
                    yield {'type': 'thought' if part.thought else 'text', 'content': part.text}
        if self.calls:  # the next round needs this turn, function calls and signatures included
            self.contents.append(types.Content(role='model', parts=parts))

    def add_results(self, calls: list[Call], results: list[str]) -> None:
        from google.genai import types

        self.contents.append(types.Content(role='user', parts=[
            types.Part(function_response=types.FunctionResponse(id=call.id or None, name=call.name, response={'result': result}))
            for call, result in zip(calls, results)]))


class ClaudeRounds:
    def __init__(self, client: Any, request: dict, tools: Tools | None) -> None:
        self.client, self.request = client, request
        self.messages: list = list(request['messages'])
        self.declarations = [{'name': item['name'], 'description': item['description'], 'input_schema': item['parameters']}
                             for item in (tools.declarations() if tools else [])]
        self.calls: list[Call] = []

    def round(self, allow_tools: bool) -> Iterator[dict]:
        request = {**self.request, 'messages': self.messages}
        if self.declarations:
            request['tools'] = self.declarations
            request['tool_choice'] = {'type': 'auto' if allow_tools else 'none'}
        with self.client.messages.stream(**request) as stream:
            for event in stream:
                if event.type == 'content_block_delta':
                    if event.delta.type == 'text_delta':
                        yield {'type': 'text', 'content': event.delta.text}
                    elif event.delta.type == 'thinking_delta':
                        yield {'type': 'thought', 'content': event.delta.thinking}
            final = stream.get_final_message() if self.declarations else None
        self.calls = [Call(block.id, block.name, dict(block.input or {}))
                      for block in (final.content if final else []) if block.type == 'tool_use']
        if final and self.calls:  # thinking blocks included: Claude needs them back with the tool results
            self.messages.append({'role': 'assistant', 'content': final.content})

    def add_results(self, calls: list[Call], results: list[str]) -> None:
        self.messages.append({'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': call.id, 'content': result} for call, result in zip(calls, results)]})


def collect(events: Iterator[dict], on_event: Callable[[dict], None] | None = None) -> tuple[str, list[dict]]:
    """Run to the end and return the answer text and the proposed actions (for the non-streaming preview)."""
    text, actions = [], []
    for event in events:
        if on_event:
            on_event(event)
        if event['type'] == 'text':
            text.append(event['content'])
        elif event['type'] == 'action':
            actions.append(event['action'])
    return ''.join(text), actions
