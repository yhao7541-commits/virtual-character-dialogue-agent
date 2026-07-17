from pathlib import Path
import re


STYLES = Path("web/src/styles.css")


def test_rag_context_content_is_not_line_clamped() -> None:
    styles = STYLES.read_text(encoding="utf-8")
    rag_content_blocks = re.findall(r"(^|\n)\.rag-item p\s*\{(?P<body>.*?)\}", styles, re.DOTALL)
    combined_rules = "\n".join(match[1] for match in rag_content_blocks)

    assert rag_content_blocks
    assert "-webkit-line-clamp" not in combined_rules
    assert "overflow: hidden" not in combined_rules
