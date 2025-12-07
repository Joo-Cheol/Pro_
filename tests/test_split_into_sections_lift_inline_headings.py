"""
인라인 헤딩 승격 회귀 테스트

split_into_sections가 문단 중간의 인라인 헤딩(## L1/L2/L3/상시:)을 
라인 시작 헤딩으로 승격하여 정확하게 섹션을 분리하는지 검증
"""
import pytest
from src.generation.section_parser import split_into_sections


def test_lift_inline_l2_heading():
    """
    케이스 1: 인라인 L2가 있는 텍스트
    
    입력:
    - L1 섹션에 정상 헤딩
    - L2 섹션이 문단 중간에 인라인 헤딩으로 등장
    
    기대:
    - result["sections"][L1] != []
    - result["sections"][L2] 문단 수가 2로 잡힘
    - L2가 intro로 빠지지 않는다
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 첫 번째 문단입니다.

L1 두 번째 문단입니다. ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # L1 섹션 검증
    l1_heading = section_titles[0]
    l1_paragraphs = result["sections"].get(l1_heading, [])
    assert len(l1_paragraphs) > 0, "L1 섹션이 비어있습니다"
    assert len(l1_paragraphs) == 2, f"L1 섹션 문단 수가 기대값과 다릅니다: {len(l1_paragraphs)} != 2"

    # L2 섹션 검증 (인라인 헤딩이 승격되어 인식되어야 함)
    l2_heading = section_titles[1]
    l2_paragraphs = result["sections"].get(l2_heading, [])
    assert len(l2_paragraphs) == 2, \
        f"L2 섹션 문단 수가 기대값과 다릅니다: {len(l2_paragraphs)} != 2 (인라인 헤딩이 승격되지 않았을 수 있음)"
    
    # L2가 intro로 빠지지 않았는지 확인
    intro_text = " ".join(result["intro"]) if isinstance(result["intro"], list) else str(result["intro"])
    assert l2_heading not in intro_text, "L2 헤딩이 intro로 빠졌습니다"


def test_lift_inline_l3_and_always_headings():
    """
    케이스 2: 인라인 L3/상시도 동일하게 분리되는지
    
    입력:
    - L1, L2는 정상 헤딩
    - L3, 상시가 인라인 헤딩으로 등장
    
    기대:
    - 모든 섹션이 정확하게 분리됨
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단입니다. ## L3: 양육비 강제집행 절차와 주의점
L3 문단1입니다.

L3 문단2입니다. ## 상시: 강제집행 이후 채권추심 실무진의 역할
상시 문단1입니다.

상시 문단2입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
        "## L3: 양육비 강제집행 절차와 주의점",
        "## 상시: 강제집행 이후 채권추심 실무진의 역할",
    ]

    result = split_into_sections(text, section_titles)

    # 모든 섹션 검증
    l1_paragraphs = result["sections"].get(section_titles[0], [])
    l2_paragraphs = result["sections"].get(section_titles[1], [])
    l3_paragraphs = result["sections"].get(section_titles[2], [])
    always_paragraphs = result["sections"].get(section_titles[3], [])

    assert len(l1_paragraphs) == 1, f"L1 섹션 문단 수: {len(l1_paragraphs)}"
    assert len(l2_paragraphs) == 1, f"L2 섹션 문단 수: {len(l2_paragraphs)}"
    assert len(l3_paragraphs) == 2, \
        f"L3 섹션 문단 수가 기대값과 다릅니다: {len(l3_paragraphs)} != 2 (인라인 헤딩이 승격되지 않았을 수 있음)"
    assert len(always_paragraphs) == 2, \
        f"상시 섹션 문단 수가 기대값과 다릅니다: {len(always_paragraphs)} != 2 (인라인 헤딩이 승격되지 않았을 수 있음)"


def test_lift_inline_headings_skip_code_fence():
    """
    케이스 3: 코드펜스 내부의 "## L2:"는 승격되지 않는지
    
    입력:
    - 코드블록 안에 "## L2:" 포함
    - 코드블록 밖에 정상 헤딩 "## L2:"
    
    기대:
    - 코드블록 안의 인라인 헤딩은 승격되지 않음 (원본 그대로 유지)
    - 정상 헤딩만 섹션으로 잡힘
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

```
코드 블록 안에 ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행) 이렇게 있어도
이것은 승격되지 않아야 합니다.
```

## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # L2 섹션 검증 (정상 헤딩만 인식되어야 함)
    l2_paragraphs = result["sections"].get(section_titles[1], [])
    assert len(l2_paragraphs) == 2, \
        f"L2 섹션 문단 수가 기대값과 다릅니다: {len(l2_paragraphs)} != 2"
    
    # 코드블록 안의 "## L2:"는 섹션으로 잡히지 않아야 함
    # L2 섹션의 문단 내용을 확인하여 코드블록 안의 인라인 헤딩이 섹션으로 잡히지 않았는지 확인
    l2_text = "\n".join(l2_paragraphs)
    # 코드블록 안의 인라인 헤딩이 승격되어 섹션으로 잡혔다면, L2 섹션에 코드블록 내용이 포함될 수 있음
    # 하지만 정상 헤딩만 인식되므로 L2 문단1, L2 문단2만 있어야 함
    assert "코드 블록" not in l2_text or "```" not in l2_text, \
        "코드블록 안의 인라인 헤딩이 섹션으로 잡혔을 수 있습니다"

