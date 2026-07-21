from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "web" / "scripts" / "capture-product-matrix.mjs"
CONTRACT_TEST = ROOT / "web" / "scripts" / "capture-product-matrix.contract.mjs"


def test_visual_qa_script_covers_the_approved_matrix_and_uses_api_routes() -> None:
    source = SCRIPT.read_text(encoding="utf-8")

    for viewport in ("390x844", "768x1024", "1440x900"):
        assert viewport in source
    for theme in ("light", "dark"):
        assert f'"{theme}"' in source
    for state in (
        "auth",
        "onboarding",
        "empty",
        "waiting",
        "queued",
        "failed",
        "rename",
        "memory",
        "follow-up",
    ):
        assert f'"{state}"' in source

    assert 'page.route("**/api/v1/**"' in source
    assert "path.resolve(import.meta.dirname, \"../../artifacts/visual-qa\")" in source
    assert "page.screenshot" in source
    assert "/__test" not in source


def test_visual_qa_script_checks_browser_only_product_contracts() -> None:
    source = SCRIPT.read_text(encoding="utf-8")

    for contract in (
        "assertNoHorizontalOverflow",
        "assertMinimumTouchTargets",
        "assertMobileDialog",
        "assertThemePrepaint",
        "assertReducedMotion",
        "assertLongContent",
        "assertKeyboardFocus",
        "assertCompanionHeadingContrast",
    ):
        assert contract in source
    assert "document.activeElement" in source
    assert "prefers-reduced-motion" in source
    assert "safe-area-inset-bottom" in source


def test_visual_qa_executable_contract() -> None:
    result = subprocess.run(
        ["node", "--test", str(CONTRACT_TEST)],
        cwd=ROOT / "web",
        capture_output=True,
        check=False,
        encoding="utf-8",
    )

    assert result.returncode == 0, result.stdout + result.stderr
