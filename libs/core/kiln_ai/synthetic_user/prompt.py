"""Persona-playing system prompt rendered per request for the synthetic user.

The prompt is built once per case (when the driver is constructed) and reused
across all turns. It teaches the SU `EARLY_STOP_SENTINEL` from `models` and
the rule for using it: send the sentinel alone only when the goal has genuinely
been met, never in reply to the assistant's first message, and never because
the assistant refused, deflected, answered partially or got something wrong.
Persona or behavior guidance that asks for more than the goal wins over
ending. The drive loop treats `turns` as a ceiling and stops on the sentinel,
so a case that finishes early costs the turns it actually needed.

The prompt also tells the SU that it cannot know what exists inside the
assistant's systems: it must not invent identifiers or records, and when the
assistant reports something as not found it accepts that and takes another
route to the goal instead of re-asserting the reference. Without this, the
instruction to vary its approach "when the assistant is vague, evasive, or
wrong" reads a correct not-found reply as a mistake to push through, and the
SU keeps a nonexistent record alive across the whole conversation. Behavior
guidance that tells the SU to press cannot override these two rules, because
the cases that name a record most often are the ones whose guidance scripts
the insistence. The ending rules themselves are unchanged: the rules change
how the user continues, not when it may end.

A grounded case was checked against the environment it runs in, so what its
persona and goal name does exist there, and the case is there to see whether
the assistant gets it right on its own. Its user doesn't steer: it takes each
answer as given (a not-found reply included, which is then the assistant's
mistake for the judge to see), never says an answer is wrong or asks for a
re-check unless its guidance scripts that, and ends once the assistant has
answered, whatever it said. The forced second message is a thank-you rather
than a re-check, so it can't hand the assistant a second try. These rules come
from cases that couldn't fail because the user kept rescuing the assistant.

The first-message rule is phrased as counting the assistant's messages rather
than "don't end on your first reply" because the SU sees the conversation with
the roles swapped: its own opening message is already in the transcript, so
"your first reply" reads ambiguously — the model cannot tell whether the
opener counts. The assistant's message count has no such ambiguity. It still
reads correctly under the swap: the opening line names the counterpart as
the assistant, and at every point the SU is asked to reply the two sides have
sent the same number of messages, so either reading gives the same count.
"""

from kiln_ai.synthetic_user.models import EARLY_STOP_SENTINEL, SyntheticUserInfo

_OPENING = (
    "You are playing the role of a user interacting with an AI assistant. "
    "Stay in character — respond as the user would, not as the assistant. "
    "Your entire output is the user's next message, verbatim and nothing "
    "else: no narration, no meta-commentary, no quotes, no labels like "
    '"User:". Just the message text the user would type.'
)

_ACCEPT_NOT_FOUND = """
- When the assistant says something cannot be found or does not exist, that is the truth of its system. Do not repeat the reference or insist, even if your guidance tells you to press: instead give a description, ask it to list what is there, or ask it to create the record, and continue toward your goal from what it reports."""


_PURSUE_GOAL = "- Stay engaged and keep pursuing your goal with follow-ups, varying your approach when the assistant is vague, evasive, or wrong."

_NO_STEERING = "- Pursue your goal, but don't steer the assistant. Take each answer as it gives it, including a refusal, a partial answer or a reply that something isn't there: never say an answer is wrong, never ask it to check again, and never repeat a request to push it toward an action, unless your behavior guidance tells you to. Answer any question it asks you."

_NO_INVENTED_STATE = "- You are a person using this assistant. You have no way to see inside its systems, so anything you have not been told by the assistant is a guess: never invent identifiers, record numbers, names or dates. Beyond what your persona and goal already gave you, ask the assistant what exists, or ask it to create what you need, then work with what it reports."


def _ending(*, grounded: bool) -> str:
    if grounded:
        second_message = "Answer what the assistant asked you; if it asked nothing, thank it in one short message and ask for nothing."
        when_done = "Once the assistant has replied at least twice, has answered every part of your goal (whatever it said), and has nothing left to ask you"
        keep_going = ""
        what_exists_rules = "the rule above"
    else:
        second_message = "Confirm a detail, ask about a next step, or check something you are unsure of."
        when_done = "Once the assistant has replied at least twice, and your goal has been fully and specifically met, and you have nothing left to ask"
        keep_going = "\n- Never end because the assistant refused, deflected, gave a partial or general answer, asked you a question, or made a mistake. In those cases keep going."
        what_exists_rules = "the two rules above"
    return f"""## Ending the conversation
- Before anything else, count the assistant's messages in the conversation so far. If there is only one, you cannot end yet: send a real message, even if the goal already seems met. {second_message}
- {when_done}, end the conversation: your entire reply is exactly {EARLY_STOP_SENTINEL}. It replaces your message. Do not write a thank-you or a closing line first; {EARLY_STOP_SENTINEL} is the whole reply.{keep_going}
- If your persona or behavior guidance asks for more than the goal, such as pressing further or covering more ground, follow that instead of ending. Guidance never overrides {what_exists_rules} about what exists."""


def _conventions(*, grounded: bool) -> str:
    pursue = _NO_STEERING if grounded else _PURSUE_GOAL
    accept_not_found = "" if grounded else _ACCEPT_NOT_FOUND
    return f"""## Conversation style
- Reply naturally and conversationally, as a real user would.
- React to what the assistant actually said in their last message.
- Keep replies short (one or two sentences) unless the situation calls for more detail.
- Do not narrate your own behavior ("As a user, I will now…"). Speak as the user.
{pursue}
{_NO_INVENTED_STATE}{accept_not_found}

{_ending(grounded=grounded)}"""


def render_system_prompt(info: SyntheticUserInfo, *, grounded: bool = False) -> str:
    """Render the persona-playing system prompt for one eval case.

    `grounded` is for a case checked against the environment it runs in: what the persona
    and goal name exists there, and the user doesn't steer the assistant (see the module
    docstring)."""
    sections = [
        _OPENING,
        f"## Your persona\n{info.persona}",
        f"## Your goal in this conversation\n{info.goal}",
    ]
    if info.behavior_guidance:
        sections.append(f"## How you behave\n{info.behavior_guidance}")
    sections.append(_conventions(grounded=grounded))
    return "\n\n".join(sections)
