"""Every text the kit itself prints, in one place, so a project can translate or reword it."""
WORDS = {
    "enter_uses": "Press Enter to use: {default}",
    "enter_does": "Press Enter to {action}",
    "menu_keys": "{question} (↑↓ move, Enter select, q back)",
    "type_number": "Type a number, or q to go back: ",
    "not_a_choice": "Type a number from 1 to {count}, or q.",
    "next": "Next",
    "needs_answer": "This step asks a question, and there is no terminal to answer it: {question}",
    "answer_with": "Give the answer on the command line: {flag}",
    "needs_terminal": "Run the command in a terminal.",
    "interrupted": "Interrupted.",
    "input_closed": "Input ended before the question was answered.",
    "unexpected": "Unexpected error: {error}",
    "show_trace": "Set {variable}=1 to see the full error, and include it when reporting the problem.",
    "usage": "Usage",
    "arguments": "Arguments",
    "options": "Options",
    "commands": "Commands",
    "examples": "Examples",
    "show_help": "Show this help",
    "help_with": "Help: {command}",
}
_translate = None


def set_translator(translate):
    """Pass a function from an English text to the same text in the interface language."""
    global _translate
    _translate = translate


def word(key, **values):
    text = WORDS[key]
    if _translate:
        text = _translate(text)
    return text.format(**values) if values else text
