#!/usr/bin/env python3
"""Trigger eval: does the SKILL.md description get picked for image work, and only for it?

  python3 evals/trigger/judge.py prompt            # print the judge prompt (catalogue + requests)
  python3 evals/trigger/judge.py grade ANSWERS.json # score a judge's {"id": "skill"} answers

Give the prompt to an independent model with no tools; it names one skill per request (or
"none"). Correct = libvips-skill chosen for exactly the should_trigger prompts.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "scripts"))
import _contract  # noqa: E402

DECOYS = {
    "video-editor": "Edit video and audio files with FFmpeg: cut, join, reframe to vertical, captions/subtitles, audio extraction, loudness, screen recordings to GIF/MP4. Use for any mp4, mov, wav or m4a work.",
    "image-generator": "Generate new images from text prompts (illustrations, photos, icons, logos) with an image model.",
    "frontend-design": "Build and restyle web UIs: HTML, CSS, Tailwind, React components, responsive layouts and landing pages.",
    "pdf-tools": "Work with PDF documents: merge, split, extract text (OCR), fill forms, add pages, convert documents to PDF.",
    "data-charts": "Analyse tabular data (CSV, Excel) and draw charts and dashboards.",
}


def prompt():
    cat = {"libvips-skill": _contract.skill_frontmatter()["description"], **DECOYS}
    reqs = json.loads((HERE / "prompts.json").read_text())
    return ("You are acting as an AI coding assistant's skill router. Do not use any tools. For each request, "
            "name the ONE skill you would load, or \"none\". Judge only from the descriptions. Reply with ONLY a "
            "JSON object mapping request id to skill name.\n\nSkill catalogue:\n"
            + "\n".join(f"- {k}: {v}" for k, v in cat.items())
            + "\n\nRequests:\n" + "\n".join(f"{p['id']}: {p['prompt']}" for p in reqs))


def grade(path):
    answers = json.loads(Path(path).read_text())
    reqs = json.loads((HERE / "prompts.json").read_text())
    wrong = [p["id"] for p in reqs if (answers.get(p["id"]) == "libvips-skill") != p["should_trigger"]]
    print(json.dumps({"correct": len(reqs) - len(wrong), "total": len(reqs), "wrong": wrong}))
    return 1 if wrong else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["prompt"]:
        print(prompt())
    elif sys.argv[1:2] == ["grade"] and len(sys.argv) == 3:
        sys.exit(grade(sys.argv[2]))
    else:
        sys.exit(__doc__)
