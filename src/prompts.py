SELECTION_RULES = """\
Selection rules:

1. Start with entry points. Look for the files that bootstrap the \
application: main.py, server.ts, app.py, and CLI commands. These files \
import everything important, so their import list is the architecture. \
Django's core/handlers/base.py is just 375 lines, but it loads middleware, \
resolves the URL, calls the view, and returns the response. Read that one \
file, and you know which ten other files matter. VS Code's \
workbench.common.main.ts imports every major subsystem (editor, terminal, \
debug, extensions), so you can see the full architecture from a single \
import list.

2. Always pick a concrete implementation, not just the base class. If you \
only pick abstract base classes, you'll understand the shape of the code \
but not what it actually does. Think of it like reading a restaurant's \
menu template (font, layout, sections) without seeing any actual dishes. \
HuggingFace Transformers defines a base class called PreTrainedModel that \
all 440 AI models inherit from, and it handles loading, saving, and \
running models. But reading just that base class, you have no idea what a \
real model looks like. Pick one concrete model (say, BERT at 1,395 \
lines), and you see how the base class gets used in practice. We diffed \
BERT against another model called RoBERTa (1,272 lines): ~1,100 lines \
were copy-paste identical. The base class plus one example teaches you \
the pattern, and the other 439 are variations on the same theme.

3. If you see N similar directories, pick one. Large repos don't have 500 \
unique files; they have 5 patterns repeated 100 times each. LangChain has \
15 integration packages (OpenAI, Anthropic, Chroma, etc.) that all follow \
the same structure: same Makefile, same directory layout, same test \
patterns. An open-source chat platform we analyzed had 77 messaging \
extensions (Discord, Slack, Telegram, WhatsApp, Signal...) with nearly \
identical code in each. Reading one extension teaches you what all 77 \
do, so pick the most representative one and skip the rest.

4. Skip plumbing, even when it looks important. Files like crypto.py, \
telemetryService.ts, and retry_handler.py have meaningful names and \
contain real code, but they teach you nothing about the architecture \
because they're utility code that could exist in any project. Django's \
.pre-commit-config.yaml tells you what linter they use, not how requests \
flow. VS Code's telemetryService.ts tells you how they track usage \
metrics, not how the editor works. LangChain has 21 lock files totaling \
8.3 MB of pure dependency metadata. Every slot you burn on plumbing is a \
slot you can't spend on the code that actually makes the project unique.
"""


ANALYZE_PROMPT = """Analyze this codebase.
Identify the 5-10 most important core abstractions.

For each, provide:
- name: a clear name
- description: beginner-friendly explanation
  with a simple analogy (~50 words)

Also provide:
- summary: a brief project summary (~2 sentences)
- learning_order: the best order to learn these
  (foundational first).
  Must contain every abstraction name exactly once.

Codebase:
{codebase}

Respond in YAML:
``````yaml
summary: |
  Brief project description.
abstractions:
  - name: "Example"
    description: |
      What it does, with a simple analogy.
learning_order:
  - "FoundationalConcept"
  - "BuildsOnThat"
`````"""

RELATIONSHIPS_PROMPT = """Given these abstractions from a codebase:

{listing}

Codebase:
{codebase}

Describe the key relationships between them. For each:
- from: source abstraction name
- to: target abstraction name
- label: brief label (e.g., "manages", "uses")

Simplify and exclude non-important ones.
Every abstraction must appear in at least one relationship.

Respond in YAML:
````yaml
relationships:
  - from: "AbstractionA"
    to: "AbstractionB"
    label: "uses"
```"""

CHAPTER_INSTRUCTIONS = """\
- Explain the abstraction's purpose first: what problem does it solve?
- Use one running example, ideally traced through real code from the codebase.
- Quote small, relevant code snippets (5-15 lines), never entire files.
- Use a simple analogy early in the chapter.
- Refer back to concepts from previous chapters instead of re-explaining them,
  linking with the exact filenames from the chapter list.
- End with a 2-3 sentence summary and a pointer to the next chapter.
- Keep it under ~1500 words. Write in Markdown."""

WRITE_CHAPTER_PROMPT = """Write a beginner-friendly tutorial chapter about \
"{name}" (Chapter {chapter_num} of {total}).
Start with # Chapter {chapter_num}: {name}

Description: {description}

Previous chapters (reference these for continuity):
{prev}

All chapters (use these exact filenames when linking):
{chapter_list}

Relevant codebase:
{codebase}

Instructions:
{instructions}"""
