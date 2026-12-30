#!/usr/bin/env python3
"""Validate the public skill, links, prompt parity, and claim guardrails."""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_NAME = "positioning-companion"
REQUIRED = (
    "SKILL.md",
    "README.md",
    "一鍵定位-貼上任何AI.md",
    "新手安裝使用指南.md",
    "references/定位引擎.md",
    "references/01-intake.md",
    "references/02-choose-lane.md",
    "references/賽道庫.md",
    "docs/index.html",
    "docs/og.png",
    "docs/prompt-full.txt",
    "evals/evals.json",
)

CANDIDATE_FIELDS = (
    ("養活自己的方式", "earning_path"),
    ("付費證據", "payer_evidence"),
    ("自媒體放大方式", "media_amplifier"),
)

# Each entry identifies the start and end of a format, whether it prints YAML
# names as well as labels, and the number of candidates printed in that format.
YAML_CANDIDATE = ("\n```yaml\ncandidate:", "\n```", True, 1)
PROFILE_CANDIDATES = ("\n- candidate_directions：", "\n- ", True, 3)
CANDIDATE_FORMATS = {
    "SKILL.md": (("\n### 4. 生候選並讓本人選\n", "\n### ", True, 1),),
    "references/01-intake.md": (PROFILE_CANDIDATES,),
    "references/02-choose-lane.md": (
        YAML_CANDIDATE,
        ("\n```text\n候選 A：", "\n```", False, 1),
    ),
    "references/定位引擎.md": (
        ("\n```text\n候選：", "\n```", False, 1),
        ("\n| 情境 |", "\n", False, 1),
    ),
    "references/對話骨架.md": (("\n### 第五幕", "\n### 第六幕", True, 1),),
    "references/賽道庫.md": (YAML_CANDIDATE,),
    "runners/_範本/profile.md": (PROFILE_CANDIDATES,),
    "一鍵定位-貼上任何AI.md": (("\n```text\n候選：", "\n```", True, 1),),
    "docs/prompt-full.txt": (("\n```text\n候選：", "\n```", True, 1),),
    "docs/index.html": (("\n· 每個候選補三欄：", "\n", True, 1),),
}

CLAIM_PATTERNS = {
    "market rate": re.compile(r"行情(?:參考值)?\s*[:：]"),
    "income claim": re.compile(r"(?:月收|時薪)(?:參考)?(?:區間|落點)?\s*[:：]\s*(?:NT\$|USD|\$|\d)"),
    "guaranteed start timing": re.compile(r"起步時間\s*[:：]"),
    "unsupported money range": re.compile(r"(?:NT\$|USD\s*\$)\s*\d[^\n]{0,60}[-–]\s*\d"),
    "unsupported outcome percentage": re.compile(r"(?:成功率|轉換率|留存率|流失率)[^\n]{0,80}\d+(?:\.\d+)?\s*%"),
}
SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "api credential": re.compile(r"(?i)\b(?:api[_-]?key|secret|token|password)\s*[:=]\s*['\"][^'\"]{8,}['\"]"),
    "provider token": re.compile(r"\b(?:sk-|gh[pousr]_|AIza|xox[baprs]-)[A-Za-z0-9_-]{12,}"),
    "email value": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "Taiwan mobile value": re.compile(r"(?<!\d)(?:\+?886[- ]?|0)9\d{2}[- ]?\d{3}[- ]?\d{3}(?!\d)"),
}


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def normalize(value: str) -> str:
    return value.rstrip("\n") + "\n"


def validate_frontmatter(errors: list[str]) -> None:
    content = text(ROOT / "SKILL.md")
    match = re.match(r"^---\n(.*?)\n---\n", content, re.S)
    if not match:
        errors.append("SKILL.md frontmatter missing or malformed")
        return
    fields: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    if fields.get("name") != EXPECTED_NAME:
        errors.append(f"frontmatter name must be {EXPECTED_NAME!r}")
    description = fields.get("description", "")
    if not description:
        errors.append("frontmatter description is empty")
    elif len(description) > 1024:
        errors.append("frontmatter description exceeds 1024 characters")


def validate_links(errors: list[str]) -> None:
    md_link = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    inline_ref = re.compile(r"`((?:references|runners)/[^`]+?\.md)`")
    for path in ROOT.rglob("*.md"):
        if ".git" in path.parts:
            continue
        content = text(path)
        targets = [m.group(1) for m in md_link.finditer(content)]
        targets.extend(m.group(1) for m in inline_ref.finditer(content))
        for raw in targets:
            target = unquote(raw.split("#", 1)[0].strip())
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            if "<" in target or ">" in target:
                continue
            base = ROOT if target.startswith(("references/", "runners/")) else path.parent
            resolved = (base / target).resolve()
            if not resolved.exists():
                errors.append(f"missing local reference: {path.relative_to(ROOT)} -> {target}")


def validate_assets(errors: list[str]) -> None:
    source = normalize(text(ROOT / "一鍵定位-貼上任何AI.md"))
    generated = normalize(text(ROOT / "docs" / "prompt-full.txt"))
    if source != generated:
        errors.append("docs/prompt-full.txt is stale; run scripts/build_public_assets.py")
    html = text(ROOT / "docs" / "index.html")
    for token in (
        "copyQuickBtn",
        "copyFullBtn",
        "quickPromptText",
        "prompt-full.txt",
        "og.png",
        "fullFallbackLink",
        "retryFullBtn",
    ):
        if token not in html:
            errors.append(f"docs/index.html missing {token}")
    for stale in ("不用帳號", "十幾分鐘"):
        if stale in html:
            errors.append(f"docs/index.html contains stale claim: {stale}")
    og_path = ROOT / "docs" / "og.png"
    if og_path.is_file():
        data = og_path.read_bytes()
        if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
            errors.append("docs/og.png is not a valid PNG")
        else:
            width, height = struct.unpack(">II", data[16:24])
            if (width, height) != (1200, 630):
                errors.append(f"docs/og.png must be 1200x630, got {width}x{height}")


def validate_method(errors: list[str]) -> None:
    one_click = text(ROOT / "一鍵定位-貼上任何AI.md")
    skill = text(ROOT / "SKILL.md")
    lanes = text(ROOT / "references" / "賽道庫.md")
    for token in ("gate_status", "no_product_alternative", "falsifiable_check"):
        if token not in one_click:
            errors.append(f"one-click prompt missing {token}")
    if "本業放大器" not in lanes or "本業放大器" not in skill:
        errors.append("本業放大器 is not wired through skill and lane library")
    if "暫不定位" not in one_click:
        errors.append("one-click prompt lacks 暫不定位 outcome")


def validate_candidate_fields(errors: list[str]) -> None:
    for rel, formats in CANDIDATE_FORMATS.items():
        path = ROOT / rel
        if not path.is_file():
            errors.append(f"missing candidate format file: {rel}")
            continue
        content = text(path)
        for start, end, has_yaml_names, minimum_count in formats:
            _, start_found, remainder = content.partition(start)
            block, end_found, _ = remainder.partition(end)
            location = start.strip().replace("\n", " ")
            if not start_found or not end_found:
                errors.append(f"missing candidate format: {rel} ({location})")
                continue
            for label, key in CANDIDATE_FIELDS:
                # 中文欄名以候選格式的分隔符號界定。
                label_pattern = rf"(?:^|[\s「：、]){re.escape(label)}(?=$|[\s（：」。])"
                if len(re.findall(label_pattern, block)) < minimum_count:
                    errors.append(f"{rel} ({location}) missing candidate field {label}")
                if has_yaml_names and len(re.findall(rf"\b{re.escape(key)}\b", block)) < minimum_count:
                    errors.append(f"{rel} ({location}) missing candidate field {key}")


CANONICAL_GATES = (
    ("A", "本人有親自回答嗎？"),
    ("B", "主訴適合定位嗎？"),
    ("C", "真的需要新方向嗎？"),
    ("D", "真的需要內容嗎？"),
    ("E", "真的需要新產品嗎？"),
    ("F", "財務與安全允許嗎？"),
    ("G", "建議能被推翻嗎？"),
)
GATE_HEADING_FILES = (
    "references/定位引擎.md",
    "references/02-choose-lane.md",
    "一鍵定位-貼上任何AI.md",
    "docs/prompt-full.txt",
)
STALE_GATE_PATTERNS = (
    re.compile(r"Gate D[：:「『\"].{0,12}(?:能被推翻|可推翻)"),
    re.compile(r"Gate E[：:「『\"].{0,12}(?:能被推翻|可推翻)"),
    re.compile(r"Gate B[：:「『\"].{0,12}需要內容"),
    re.compile(r"Gate A[：:「『\"].{0,12}需要新方向"),
    re.compile(r"Gate C[：:「『\"].{0,12}需要新產品"),
    re.compile(r"Gate D[：:「『\"].{0,16}財務與安全"),
    re.compile(r"#gate-d財務與安全允許嗎"),
    re.compile(r"#gate-e"),
)


def validate_reverse_gates(errors: list[str]) -> None:
    skill = text(ROOT / "SKILL.md")
    for letter, title in CANONICAL_GATES:
        token = f"Gate {letter}：{title}"
        if token not in skill:
            errors.append(f"SKILL.md missing canonical reverse gate {token}")
    for rel in GATE_HEADING_FILES:
        content = text(ROOT / rel)
        for letter, title in CANONICAL_GATES:
            heading = f"### Gate {letter}：{title}"
            if heading not in content:
                errors.append(f"{rel} missing reverse-gate heading {heading}")
    scan_roots = [
        ROOT / "SKILL.md",
        ROOT / "README.md",
        ROOT / "一鍵定位-貼上任何AI.md",
        ROOT / "新手安裝使用指南.md",
        ROOT / "docs" / "prompt-full.txt",
        ROOT / "evals" / "evals.json",
    ]
    scan_roots.extend((ROOT / "references").glob("*.md"))
    scan_roots.extend((ROOT / "runners").rglob("*.md"))
    for path in scan_roots:
        if not path.is_file():
            continue
        content = text(path)
        rel = path.relative_to(ROOT)
        for pattern in STALE_GATE_PATTERNS:
            match = pattern.search(content)
            if match:
                line = content.count("\n", 0, match.start()) + 1
                errors.append(f"stale reverse-gate lettering: {rel}:{line}: {match.group(0)}")
    income = text(ROOT / "references/03-第一筆收入.md")
    if "Gate F「財務與安全允許嗎？」" not in income:
        errors.append("references/03-第一筆收入.md missing Gate F finance reference")
    evals = text(ROOT / "evals" / "evals.json")
    if "Gate F「財務與安全允許嗎？」" not in evals:
        errors.append("evals/evals.json missing Gate F finance reference")
    if "Gate D「真的需要內容嗎？」" not in evals:
        errors.append("evals/evals.json missing Gate D content reference")


def validate_report_and_income(errors: list[str]) -> None:
    for rel in ("references/定位引擎.md", "SKILL.md", "一鍵定位-貼上任何AI.md"):
        if "定位報告" not in text(ROOT / rel):
            errors.append(f"{rel} missing 定位報告")

    income_path = ROOT / "references/03-第一筆收入.md"
    if not income_path.is_file():
        errors.append("missing definition file: references/03-第一筆收入.md")
        return
    income = text(income_path)
    definitions = {
        "### 收入形式": (
            "- **替人做**",
            "- **教人做**",
            "- **做成東西**",
            "- **與人合作**",
            "- **在本業內**",
            "- **這個階段不規劃新的收入形式**",
        ),
        "## 8. 分開記兩種進度": (
            "1. **已付款**",
            "2. **付出時間或名聲的具體承諾**",
            "3. **具體詢問**",
            "4. **口頭表態、按讚、稱讚或免費登記**",
        ),
    }
    for heading, entries in definitions.items():
        _, _, remainder = income.partition(f"\n{heading}\n")
        section = re.split(r"(?m)^#{1,6} ", remainder, maxsplit=1)[0]
        for entry in entries:
            if not re.search(rf"(?m)^{re.escape(entry)}", section):
                errors.append(f"{income_path.relative_to(ROOT)} ({heading}) missing {entry}")

    one_click_rel = "一鍵定位-貼上任何AI.md"
    one_click = text(ROOT / one_click_rel)
    _, _, income_line = one_click.partition("\n- 養活自己的方式依線索選一種為主。")
    _, _, evidence_line = one_click.partition("\n證據從強到弱依序為")
    embedded = {
        "### 收入形式": income_line.partition("。")[0].split("、"),
        "## 8. 分開記兩種進度": re.findall(r"「([^」]+)」", evidence_line.partition("。")[0]),
    }
    for heading, names in embedded.items():
        for entry in definitions[heading]:
            name = entry.split("**")[1]
            if name not in names:
                errors.append(f"{one_click_rel} missing {name} ({heading})")


def validate_claims(errors: list[str]) -> None:
    for path in ROOT.rglob("*.md"):
        if ".git" in path.parts or "evals" in path.parts:
            continue
        content = text(path)
        for label, pattern in CLAIM_PATTERNS.items():
            for match in pattern.finditer(content):
                line = content.count("\n", 0, match.start()) + 1
                errors.append(f"{label}: {path.relative_to(ROOT)}:{line}")


def validate_evals(errors: list[str]) -> None:
    path = ROOT / "evals" / "evals.json"
    try:
        data = json.loads(text(path))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"invalid evals/evals.json: {exc}")
        return
    if data.get("skill_name") != EXPECTED_NAME:
        errors.append("eval skill_name mismatch")
    evals = data.get("evals")
    if not isinstance(evals, list) or len(evals) < 3:
        errors.append("eval suite needs at least three cases")
        return
    for case in evals:
        for key in ("id", "prompt", "expected_output", "assertions"):
            if not case.get(key):
                errors.append(f"eval {case.get('id', '?')} missing {key}")
        if case.get("mode") not in ("single", "conversation"):
            errors.append(f"eval {case.get('id', '?')} mode must be single or conversation")


def validate_privacy(errors: list[str]) -> None:
    gitignore = text(ROOT / ".gitignore")
    if "runners/*" not in gitignore or "!runners/_範本/" not in gitignore:
        errors.append(".gitignore must exclude runner data and retain only the template")
    runners = ROOT / "runners"
    if runners.is_dir():
        for path in runners.rglob("*"):
            if path.is_file() and "_範本" not in path.parts:
                errors.append(f"non-template runner data in public tree: {path.relative_to(ROOT)}")
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or path.suffix.lower() not in {".md", ".txt", ".html", ".json", ".py", ".yml", ".yaml"}:
            continue
        content = text(path)
        for label, pattern in SECRET_PATTERNS.items():
            match = pattern.search(content)
            if match:
                line = content.count("\n", 0, match.start()) + 1
                errors.append(f"possible {label}: {path.relative_to(ROOT)}:{line}")


def main() -> int:
    errors: list[str] = []
    for rel in REQUIRED:
        if not (ROOT / rel).is_file():
            errors.append(f"missing required file: {rel}")
    if not errors:
        validate_frontmatter(errors)
        validate_links(errors)
        validate_assets(errors)
        validate_method(errors)
        validate_claims(errors)
        validate_evals(errors)
        validate_privacy(errors)
        validate_candidate_fields(errors)
        validate_report_and_income(errors)
        validate_reverse_gates(errors)
    if errors:
        print("VALIDATION FAILED")
        for item in errors:
            print(f"- {item}")
        return 1
    print("VALIDATION PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
