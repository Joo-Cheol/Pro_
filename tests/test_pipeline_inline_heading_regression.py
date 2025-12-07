"""
파이프라인 단계 인라인 헤딩 회귀 테스트

post_dedupe를 거친 텍스트에서 인라인 헤딩이 승격되어
split_into_sections가 L2/L3/상시를 정상적으로 잡는지 검증
"""
import pytest
from src.generation.section_parser import split_into_sections, lift_inline_section_headings
import re


def test_post_dedupe_inline_heading_lift():
    """
    post_dedupe 단계 후 인라인 헤딩 승격 테스트
    
    실제 after_post_dedupe.txt에서 발견된 패턴을 재현:
    - 문단 중간에 "## L2:", "## L3:", "## 상시:" 인라인 헤딩
    - 정상 헤딩도 존재
    """
    # 실제 after_post_dedupe.txt에서 발견된 패턴 (축약 버전)
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

L1 문단 끝입니다. ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다. ## L3: 양육비 강제집행 절차와 주의점
L3 문단1입니다.

L3 문단2입니다. ## 상시: 강제집행 이후 채권추심 실무진의 역할
상시 문단1입니다.

상시 문단2입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)

## L3: 양육비 강제집행 절차와 주의점

## 상시: 강제집행 이후 채권추심 실무진의 역할
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
        "## L3: 양육비 강제집행 절차와 주의점",
        "## 상시: 강제집행 이후 채권추심 실무진의 역할",
    ]

    # 승격 적용 전: inline_heading_hits 확인 (dump_section_counts와 동일한 패턴)
    # 패턴: 앞에 문자가 있고, 공백 후 "## L1/L2/L3/상시:" 형태
    inline_heading_hits_before = len(re.findall(
        r'[^\n]\s*##\s*(?:L1|L2|L3|상시)\s*:',
        text,
        re.IGNORECASE
    ))
    assert inline_heading_hits_before > 0, "테스트 전제: 인라인 헤딩이 있어야 함"

    # split_into_sections 결과 (승격 전)
    result_before = split_into_sections(text, section_titles, enable_intro_reroute=False)
    l2_count_before = len(result_before["sections"].get(section_titles[1], []))
    l3_count_before = len(result_before["sections"].get(section_titles[2], []))
    always_count_before = len(result_before["sections"].get(section_titles[3], []))

    # 승격 적용
    lifted_text = lift_inline_section_headings(text)

    # 승격 적용 후: inline_heading_hits 확인 (dump_section_counts와 동일한 패턴)
    inline_heading_hits_after = len(re.findall(
        r'[^\n]\s*##\s*(?:L1|L2|L3|상시)\s*:',
        lifted_text,
        re.IGNORECASE
    ))
    
    # 승격 후에는 인라인 헤딩이 0이어야 함 (정상 헤딩은 라인 시작이므로 제외)
    # 하지만 정상 헤딩도 패턴에 매칭될 수 있으므로, 실제로는 승격 전보다 줄어들면 OK
    # 또는 승격 후 텍스트에서 라인 시작 헤딩만 남아있어야 함
    lines = lifted_text.split('\n')
    inline_headings_after = [line for line in lines if re.search(r'[^\n]\s*##\s*(?:L1|L2|L3|상시)\s*:', line, re.IGNORECASE)]
    normal_headings_after = [line for line in lines if re.match(r'^\s*##\s*(?:L1|L2|L3|상시)\s*:', line, re.IGNORECASE)]
    
    # 인라인 헤딩이 없어야 함 (정상 헤딩은 있어야 함)
    assert len(inline_headings_after) == 0, \
        f"승격 후에도 인라인 헤딩이 남아있습니다: {len(inline_headings_after)}개"

    # split_into_sections 결과 (승격 후)
    result_after = split_into_sections(lifted_text, section_titles, enable_intro_reroute=False)
    l2_count_after = len(result_after["sections"].get(section_titles[1], []))
    l3_count_after = len(result_after["sections"].get(section_titles[2], []))
    always_count_after = len(result_after["sections"].get(section_titles[3], []))

    # 승격 후에는 L2/L3/상시가 0이 아니어야 함
    assert l2_count_after > 0, \
        f"승격 후에도 L2 섹션이 비어있습니다 (승격 전: {l2_count_before}, 승격 후: {l2_count_after})"
    assert l3_count_after > 0, \
        f"승격 후에도 L3 섹션이 비어있습니다 (승격 전: {l3_count_before}, 승격 후: {l3_count_after})"
    assert always_count_after > 0, \
        f"승격 후에도 상시 섹션이 비어있습니다 (승격 전: {always_count_before}, 승격 후: {always_count_after})"


def test_post_dedupe_inline_heading_with_normal_headings():
    """
    인라인 헤딩과 정상 헤딩이 혼재된 경우 테스트
    
    실제 after_post_dedupe.txt 패턴:
    - 인라인 헤딩: 문단 중간에 "## L2: ..."
    - 정상 헤딩: 라인 시작에 "## L2: ..."
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

L1 문단 끝입니다. ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단3입니다.

L2 문단4입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    # 승격 적용
    lifted_text = lift_inline_section_headings(text)

    # split_into_sections 결과
    result = split_into_sections(lifted_text, section_titles, enable_intro_reroute=False)
    l2_paragraphs = result["sections"].get(section_titles[1], [])

    # L2 섹션이 정상적으로 잡혀야 함 (인라인 헤딩과 정상 헤딩 모두 포함)
    assert len(l2_paragraphs) > 0, \
        f"L2 섹션이 비어있습니다 (인라인 헤딩과 정상 헤딩이 모두 있어야 함)"
    # 최소 2개 이상의 문단이 있어야 함 (인라인 헤딩 이후 + 정상 헤딩 이후)
    assert len(l2_paragraphs) >= 2, \
        f"L2 섹션 문단 수가 부족합니다: {len(l2_paragraphs)}개 (최소 2개 기대)"

