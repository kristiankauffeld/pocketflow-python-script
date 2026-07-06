import logging
import os
import re
import time

import yaml
from dotenv import load_dotenv
from openai import OpenAI

from prompts import (
    ANALYZE_PROMPT,
    CHAPTER_INSTRUCTIONS,
    RELATIONSHIPS_PROMPT,
    SELECTION_RULES,
    WRITE_CHAPTER_PROMPT,
)

load_dotenv()

API_KEY = os.getenv("OPENAI_API_KEY")
MODEL = "gpt-5.5"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

client = OpenAI(api_key=API_KEY)

_call_counter = 0

INCLUDED_EXTENSIONS = frozenset(
    {
        ".py",
        ".md",
        ".txt",
        ".yaml",
        ".yml",
        ".json",
        ".toml",
    }
)

IGNORED_DIRECTORIES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "test",
        "tests",
    }
)


def smart_crawl(root, context_window=500_000):
    files = crawl(root)
    manifest = build_manifest(files, context_window)

    prompt = (
        f"Below is a codebase index: "
        f"{len(files)} files."
        f"\n\nPick the files most important for "
        f"understanding the core architecture."
        f"\n\n{SELECTION_RULES}"
        f"\n\n{manifest}"
        f"\n\nRespond in YAML — reasoning FIRST,"
        f" then selected file indices:"
        f"\n```yaml"
        f"\nreasoning: |"
        f"\n  Explain what this codebase is, what"
        f" subsystems you see,"
        f"\n  and why you picked these files."
        f"\nselected:"
        f"\n  - 0  # path/to/file.py"
        f"\n  - 12 # path/to/other.py"
        f"\n```"
    )

    response = call_llm_openai(prompt)
    selected = parse_selection(response, len(files))

    return response, [files[i] for i in selected]


def crawl(root):
    # Collect the paths of files that smart_crawl may inspect.
    files = []

    # Walk recursively through the repository.
    for directory, directories, filenames in os.walk(root):
        # Prevent os.walk from entering ignored directories.
        directories[:] = sorted(
            name for name in directories if name not in IGNORED_DIRECTORIES
        )

        # Process files in a deterministic order.
        for filename in sorted(filenames):
            # Extract the file extension in lowercase.
            extension = os.path.splitext(filename)[1].lower()

            # Ignore files that are not relevant source or text files.
            if extension not in INCLUDED_EXTENSIONS:
                continue

            # Store the complete path so smart_crawl can pass it to open().
            path = os.path.join(directory, filename)
            files.append(path)

    # Return the ordered list of matching file paths.
    return files


def build_manifest(files, context_window):
    chars_per_file = context_window // len(files)
    manifest = ""

    for i, f in enumerate(files):
        text = read_file(f)
        preview = text[:chars_per_file]
        manifest += f"  [{i}] {f}\n{preview}\n\n"

    return manifest


def read_file(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def call_llm_openai(prompt):
    global _call_counter
    _call_counter += 1
    call_id = _call_counter

    logger.info(
        "LLM call #%d -> model=%s, prompt=%d chars (~%d tokens)",
        call_id,
        MODEL,
        len(prompt),
        len(prompt) // 4,
    )

    start = time.perf_counter()
    response = client.chat.completions.create(
        model=MODEL, messages=[{"role": "user", "content": prompt}]
    )
    elapsed = time.perf_counter() - start

    content = response.choices[0].message.content
    if content is None:
        logger.error(
            "LLM call #%d returned no content (finish_reason=%r)",
            call_id,
            response.choices[0].finish_reason,
        )
        raise RuntimeError(
            f"LLM returned no text content "
            f"(finish_reason={response.choices[0].finish_reason!r})"
        )

    usage = response.usage
    logger.info(
        "LLM call #%d <- %.1fs, tokens: %d in / %d out",
        call_id,
        elapsed,
        usage.prompt_tokens if usage else -1,
        usage.completion_tokens if usage else -1,
    )
    return content


def parse_yaml(raw):
    # Strip markdown fences if the model wrapped its output.
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        cleaned = cleaned.removeprefix("yaml").strip()

    data = yaml.safe_load(cleaned)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping, got: {type(data).__name__}")
    return data


def parse_selection(raw, n_files):
    try:
        data = parse_yaml(raw)
    except (yaml.YAMLError, ValueError):
        return []

    seen = set()
    selected = []
    for i in data.get("selected", []):
        if isinstance(i, int) and 0 <= i < n_files and i not in seen:
            seen.add(i)
            selected.append(i)
    return selected


def analyze(codebase):
    prompt = ANALYZE_PROMPT.format(codebase=codebase)
    result = parse_yaml(call_llm_openai(prompt))

    names = {a["name"] for a in result["abstractions"]}
    order = result.get("learning_order", [])
    if names != set(order):
        order = [n for n in order if n in names]
        order += [n for n in names if n not in order]
        result["learning_order"] = order
    return result


def get_relationships(abstractions, codebase):
    listing = "\n".join(
        f"- {a['name']}: {a['description'].strip()}" for a in abstractions
    )
    prompt = RELATIONSHIPS_PROMPT.format(listing=listing, codebase=codebase)
    result = parse_yaml(call_llm_openai(prompt))

    names = {a["name"] for a in abstractions}
    relationships = [
        r
        for r in result.get("relationships", [])
        if isinstance(r, dict)
        and r.get("from") in names
        and r.get("to") in names
        and r.get("from") != r.get("to")
    ]
    return relationships


def build_mermaid(abstractions, relationships):
    def node_id(name):
        return re.sub(r"\W+", "_", name).strip("_")

    lines = ["flowchart TD"]
    for a in abstractions:
        lines.append(f'    {node_id(a["name"])}["{a["name"]}"]')
    for r in relationships:
        lines.append(f"    {node_id(r['from'])} -->|{r['label']}| {node_id(r['to'])}")
    return "\n".join(lines)


def write_chapter(
    name, description, chapter_num, total, codebase, prev_chapters, chapter_list
):
    prev = (
        "\n\n---\n\n".join(prev_chapters)
        if prev_chapters
        else "This is the first chapter."
    )
    prompt = WRITE_CHAPTER_PROMPT.format(
        name=name,
        description=description,
        chapter_num=chapter_num,
        total=total,
        prev=prev,
        chapter_list=chapter_list,
        codebase=codebase,
        instructions=CHAPTER_INSTRUCTIONS,
    )
    return call_llm_openai(prompt)


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def write_tutorial(result, codebase, out_dir="tutorial"):
    os.makedirs(out_dir, exist_ok=True)

    by_name = {a["name"]: a for a in result["abstractions"]}
    order = result["learning_order"]
    total = len(order)

    filenames = [f"{i + 1:02d}-{slugify(n)}.md" for i, n in enumerate(order)]
    chapter_list = "\n".join(
        f"{i + 1}. {n} -> {fn}" for i, (n, fn) in enumerate(zip(order, filenames))
    )

    prev_chapters = []
    for i, name in enumerate(order):
        print(f"Writing chapter {i + 1}/{total}: {name} ...")
        chapter = write_chapter(
            name=name,
            description=by_name[name]["description"],
            chapter_num=i + 1,
            total=total,
            codebase=codebase,
            prev_chapters=prev_chapters,
            chapter_list=chapter_list,
        )
        path = os.path.join(out_dir, filenames[i])
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(chapter)
        prev_chapters.append(chapter)

    return filenames


def run_pipeline(repo_path, output_dir="tutorial"):
    print("Step 1: Crawling repo...")
    reasoning, paths = smart_crawl(repo_path)
    if not paths:
        raise SystemExit("Triage selected no files:\n" + reasoning)
    codebase = "\n".join(read_file(p) for p in paths)[:90_000]

    print("Step 2: Analyzing...")
    analysis = analyze(codebase)
    names = {a["name"]: a for a in analysis["abstractions"]}

    print("Step 3: Mapping relationships...")
    relationships = get_relationships(analysis["abstractions"], codebase)

    order = analysis["learning_order"]
    filenames = {}
    for i, name in enumerate(order):
        safe = re.sub(r"\W+", "_", name.lower())
        filenames[name] = f"{i + 1:02d}_{safe.strip('_')}.md"
    chapter_list = "\n".join(f"- [{n}]({filenames[n]})" for n in order)

    print("Step 4: Writing chapters...")
    chapters, prev_chapters = [], []
    for i, name in enumerate(order):
        print(f"  Chapter {i + 1}/{len(order)}: {name}...")
        content = write_chapter(
            name,
            names[name]["description"],
            i + 1,
            len(order),
            codebase,
            prev_chapters,
            chapter_list,
        )
        chapters.append({"name": name, "filename": filenames[name], "content": content})
        prev_chapters.append(content)

    print("Step 5: Writing output...")
    os.makedirs(output_dir, exist_ok=True)
    for ch in chapters:
        with open(
            os.path.join(output_dir, ch["filename"]), "w", encoding="utf-8"
        ) as fh:
            fh.write(ch["content"])

    mermaid = build_mermaid(analysis["abstractions"], relationships)
    index = (
        f"# {os.path.basename(repo_path)}\n\n"
        f"{analysis['summary']}\n\n"
        f"```mermaid\n{mermaid}\n```\n\n"
        f"## Chapters\n\n"
    )
    index += "\n".join(f"- [{ch['name']}]({ch['filename']})" for ch in chapters)
    with open(os.path.join(output_dir, "index.md"), "w", encoding="utf-8") as fh:
        fh.write(index)
    print(f"\nDone! Open {output_dir}/index.md")


if __name__ == "__main__":
    run_pipeline("/Users/kristian/Desktop/yt-dlp")
