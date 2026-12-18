"""Prompt construction. Both members of a counterfactual pair always receive the byte-identical
prompt; only the video differs. Option order and mention order are family-level factors.
Prompts never contain provider vocabulary, frame counts, timestamps or condition names."""
from __future__ import annotations

import json

from .stimuli import Family

EVENT_PREAMBLE = {
    "rise": "Each object moves upward once and then comes back down to where it started.",
    "region": "Each object slides into the outlined box once and then slides back to where it started.",
    "spin": "Each object turns once and then turns back to how it started.",
    "pulse": "Each object briefly grows larger once and then shrinks back to its normal size.",
}
ORDER_QUESTION = {
    "rise": "Which object moved upward first?",
    "region": "Which object entered the outlined box first?",
    "spin": "Which object turned first?",
    "pulse": "Which object grew larger first?",
}
SINGLE_PREAMBLE = "Exactly one of the two objects performs an action."
SINGLE_QUESTION = {
    "rise": "Which object moved upward?",
    "region": "Which object entered the outlined box?",
    "spin": "Which object turned?",
    "pulse": "Which object grew larger?",
}
DIRECTION = {
    "vertical": ("One of the objects moves.", "Did the moving object move up or down?",
                 {"up": "up", "down": "down"}),
    "approach": ("Both objects move.", "Did the two objects move closer together or farther apart?",
                 {"closer": "closer together", "farther": "farther apart"}),
}
JSON_INSTRUCTION = 'Respond only with JSON of the form {{"answer": "<option>"}}, where <option> is exactly one of: {opts}.'


def options(fam: Family) -> list[dict]:
    """Answer options in presentation order, each with its semantic label."""
    if fam.kind in DIRECTION:
        texts = DIRECTION[fam.kind][2]
        first = fam.option_first
        second = [k for k in texts if k != first][0]
        return [{"label": first, "text": texts[first]}, {"label": second, "text": texts[second]}]
    first = fam.option_first
    second = fam.other(first)
    return [{"label": o, "text": fam.obj(o).description} for o in (first, second)]


def _scene_sentence(fam: Family) -> str:
    a = fam.mention_first
    b = fam.other(a)
    return f"This video shows two objects: {fam.obj(a).description} and {fam.obj(b).description}."


def build_prompt(fam: Family, question_id: str) -> dict:
    opts = options(fam)
    optstr = " or ".join(json.dumps(o["text"]) for o in opts)
    if question_id.startswith("order_"):
        body = [_scene_sentence(fam), EVENT_PREAMBLE[fam.kind], ORDER_QUESTION[fam.kind]]
    elif question_id.startswith("single_"):
        body = [_scene_sentence(fam), SINGLE_PREAMBLE, SINGLE_QUESTION[fam.kind]]
    elif question_id.startswith("direction_"):
        pre, q, _ = DIRECTION[fam.kind]
        body = [_scene_sentence(fam), pre, q]
    else:
        raise ValueError(question_id)
    text = " ".join(body + [JSON_INSTRUCTION.format(opts=optstr)])
    return {"question_id": question_id, "text": text, "options": opts, "response_schema": response_schema(opts)}


def response_schema(opts: list[dict]) -> dict:
    """JSON schema restricted to documented keywords (pattern, required). `enum` is not listed
    in the provider docs; this is verified in the smoke test, not assumed."""
    alts = "|".join(o["text"] for o in opts)
    return {"type": "object", "properties": {"answer": {"type": "string", "pattern": f"^({alts})$"}},
            "required": ["answer"]}
