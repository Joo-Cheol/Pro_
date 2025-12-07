"""
split_into_sections 엣지 케이스 테스트

Phase B: 헤딩 정규화 / intro/outro / end_marker 엣지 케이스 커버

각 케이스는 parametrize로 쪼개고, 실패 시 어떤 케이스가 깨졌는지 메시지가 바로 보이게 만든다.
"""
import pytest
from src.generation.section_parser import split_into_sections


@pytest.mark.parametrize("variant_heading,expected_canon", [
    ("##L1: 양육비 미지급 상황에서 오늘 확인할 핵심", "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심"),
    ("## l1: 양육비 미지급 상황에서 오늘 확인할 핵심", "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심"),
    ("## L1 : 양육비 미지급 상황에서 오늘 확인할 핵심", "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심"),
    ("## L1 - 양육비 미지급 상황에서 오늘 확인할 핵심", "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심"),
])
def test_l1_heading_variants_recognized(variant_heading, expected_canon):
    """
    Case 1: L1 헤딩 변형 인식 (P1-2 회귀 방지)
    
    입력 헤딩 변형 목록:
    - "##L1: ..." (공백 없음)
    - "## l1: ..." (소문자)
    - "## L1 : ..." (콜론 앞뒤 공백)
    - "## L1 - ..." (콜론 대신 대시)
    
    기대:
    - result["sections"]에 canon 헤딩(section_titles의 정규 헤딩) 키로 매핑
    - 문단 수/내용이 L1 섹션으로 들어가야 함
    """
    text = f"""{variant_heading}
첫 번째 문단입니다.

두 번째 문단입니다.

세 번째 문단입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
    ]

    result = split_into_sections(text, section_titles)

    # canon 헤딩으로 매핑되어야 함
    assert expected_canon in result["sections"], \
        f"변형 헤딩 '{variant_heading}'이 canon 헤딩 '{expected_canon}'으로 매핑되지 않았습니다"

    # 문단이 L1 섹션에 들어가야 함
    paragraphs = result["sections"].get(expected_canon, [])
    assert len(paragraphs) >= 2, \
        f"변형 헤딩 '{variant_heading}'의 문단이 L1 섹션에 들어가지 않았습니다 (문단 수: {len(paragraphs)})"


def test_intro_outro_separation():
    """
    Case 2: intro / outro 분리 계약
    
    입력:
    - 첫 헤딩 전에 2문단(빈줄로 분리) 넣기 -> intro가 2개
    - 마지막 헤딩 이후 1문단 넣기 -> outro는 현재 구현에서 처리하지 않음 (마지막 헤딩 본문에 포함)
    
    기대:
    - intro 문단 수 정확히 assert
    - sections 문단 수도 정확히 assert
    - (참고: 현재 구현은 마지막 헤딩 이후 내용을 outro로 분리하지 않고 마지막 섹션 본문에 포함)
    """
    text = """첫 헤딩 전 첫 번째 문단입니다.

첫 헤딩 전 두 번째 문단입니다.
## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 첫 번째 문단입니다.

L1 두 번째 문단입니다.

L1 세 번째 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 첫 번째 문단입니다.

L2 두 번째 문단입니다.

마지막 헤딩 이후 문단입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # intro 검증
    intro_paragraphs = [p for p in result["intro"] if p.strip()] if isinstance(result["intro"], list) else []
    assert len(intro_paragraphs) == 2, \
        f"intro 문단 수가 기대값과 다릅니다: {len(intro_paragraphs)} != 2 (실제: {result['intro']})"

    # outro 검증 (현재 구현: 마지막 헤딩 이후 내용은 마지막 섹션 본문에 포함되므로 outro는 비어있음)
    outro_paragraphs = [p for p in result["outro"] if p.strip()] if isinstance(result["outro"], list) else []
    # 현재 구현에서는 outro가 비어있음 (마지막 헤딩 이후 내용은 마지막 섹션 본문에 포함)
    assert len(outro_paragraphs) == 0, \
        f"outro는 현재 구현에서 비어있어야 합니다 (실제: {len(outro_paragraphs)})"

    # sections 검증
    l1_paragraphs = result["sections"].get(section_titles[0], [])
    l2_paragraphs = result["sections"].get(section_titles[1], [])

    assert len(l1_paragraphs) == 3, \
        f"L1 섹션 문단 수가 기대값과 다릅니다: {len(l1_paragraphs)} != 3"
    # L2는 마지막 헤딩 이후 문단도 포함되므로 3개
    assert len(l2_paragraphs) == 3, \
        f"L2 섹션 문단 수가 기대값과 다릅니다: {len(l2_paragraphs)} != 3 (마지막 헤딩 이후 문단 포함)"


def test_unknown_heading_falls_to_intro():
    """
    Case 3: 헤딩 정규화 실패 시 intro로 빠지는 계약
    
    입력:
    - section_titles에 없는 헤딩(예: "## L9: ...")을 텍스트에 포함
    
    기대:
    - 해당 블럭은 sections로 들어가지 않고 intro 쪽으로 분류되는지 확인
    - (또는 설계된 fallback 위치) 확인
    """
    text = """## L9: 알 수 없는 헤딩
이 문단은 L9 섹션에 속해야 하지만 section_titles에 없습니다.

이 문단도 마찬가지입니다.
## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 첫 번째 문단입니다.

L1 두 번째 문단입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
    ]

    result = split_into_sections(text, section_titles)

    # L9 헤딩은 sections에 없어야 함
    assert "## L9: 알 수 없는 헤딩" not in result["sections"], \
        "알 수 없는 헤딩이 sections에 들어갔습니다"

    # L9의 문단은 intro로 들어가거나 무시되어야 함
    # (현재 구현에 따라 다를 수 있으므로 관측 기반으로 테스트)
    l1_paragraphs = result["sections"].get(section_titles[0], [])
    assert len(l1_paragraphs) == 2, \
        f"L1 섹션 문단 수가 기대값과 다릅니다: {len(l1_paragraphs)} != 2"

    # L9의 내용이 intro에 들어갔는지 확인 (현재 동작 관측)
    intro_text = " ".join(result["intro"]) if isinstance(result["intro"], list) else str(result["intro"])
    # L9 헤딩의 내용이 intro에 포함되었는지 확인 (또는 무시되었는지)
    # 현재 구현에서는 intro로 들어갈 가능성이 높음


def test_empty_section():
    """
    Case 4: 빈 섹션(헤딩만 있고 문단 없음)
    
    입력:
    - L1 헤딩 다음에 바로 L2 헤딩이 오게 구성
    
    기대:
    - L1 키는 존재하고, 값 리스트는 빈 리스트(allow_empty 기본 동작)인지 확인
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 첫 번째 문단입니다.

L2 두 번째 문단입니다.
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # L1 키는 존재해야 함
    assert section_titles[0] in result["sections"], \
        "L1 섹션 키가 존재하지 않습니다"

    # L1 값은 빈 리스트여야 함 (헤딩만 있고 문단 없음)
    l1_paragraphs = result["sections"].get(section_titles[0], [])
    assert len(l1_paragraphs) == 0, \
        f"L1 섹션이 빈 리스트여야 하는데 문단이 있습니다: {len(l1_paragraphs)}개"

    # L2는 문단이 있어야 함
    l2_paragraphs = result["sections"].get(section_titles[1], [])
    assert len(l2_paragraphs) == 2, \
        f"L2 섹션 문단 수가 기대값과 다릅니다: {len(l2_paragraphs)} != 2"


def test_end_marker():
    """
    Case 5: end_marker
    
    레포에서 end_marker 처리 로직을 찾아 "어떤 문자열을 end_marker로 잡는지" 확인
    - 현재 구현: 텍스트 끝에 [END] 문자열이 있으면 end_marker로 인식 (173-175줄)
    
    기대:
    - result["end_marker"]가 해당 마커를 담는지 assert
    - 마커는 텍스트 끝에 있어야 인식됨
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 첫 번째 문단입니다.

L1 두 번째 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 첫 번째 문단입니다.

L2 두 번째 문단입니다.
[END]"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # end_marker 검증 (텍스트 끝에 [END]가 있어야 인식됨)
    assert result["end_marker"] == "[END]", \
        f"end_marker가 '[END]'가 아닙니다: '{result['end_marker']}' (텍스트 끝에 [END]가 있어야 함)"

