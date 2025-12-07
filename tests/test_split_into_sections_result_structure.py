"""
split_into_sections 결과 구조 검증 테스트

Phase A: 기존 test_split_result_structure.py를 pytest 테스트로 승격

목표:
- split_into_sections의 반환 구조(intro/sections/outro/end_marker) 계약을 pytest로 고정
- 헤딩 정규화/문단 경계/intro/outro/end_marker 엣지 케이스를 커버
"""
import pytest
from src.generation.section_parser import split_into_sections


def test_split_into_sections_basic_structure():
    """
    기본 구조 검증: intro/sections/outro/end_marker 키 존재 및 타입 확인
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
첫 번째 문단입니다.

두 번째 문단입니다.

세 번째 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
문단1

문단2

문단3
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # a) 반환 dict에 intro/sections/outro/end_marker 키가 존재
    assert "intro" in result, "result에 'intro' 키가 없습니다"
    assert "sections" in result, "result에 'sections' 키가 없습니다"
    assert "outro" in result, "result에 'outro' 키가 없습니다"
    assert "end_marker" in result, "result에 'end_marker' 키가 없습니다"

    # 타입 검증
    assert isinstance(result["intro"], list), "intro는 리스트여야 합니다"
    assert isinstance(result["sections"], dict), "sections는 딕셔너리여야 합니다"
    assert isinstance(result["outro"], list), "outro는 리스트여야 합니다"
    assert isinstance(result["end_marker"], str), "end_marker는 문자열이어야 합니다"


def test_split_into_sections_section_keys_match_titles():
    """
    섹션 키 검증: result["sections"]는 section_titles 순서대로 키를 가진다
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
첫 번째 문단입니다.

두 번째 문단입니다.

세 번째 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
문단1

문단2

문단3
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # b) result["sections"]는 section_titles 순서대로 키를 가진다 (키 존재/누락 없음)
    sections = result["sections"]
    section_keys = list(sections.keys())

    assert len(section_keys) == len(section_titles), \
        f"섹션 키 개수가 일치하지 않습니다: {len(section_keys)} != {len(section_titles)}"

    for expected_heading in section_titles:
        assert expected_heading in sections, \
            f"섹션 '{expected_heading}'이 sections에 없습니다"

    # 순서 검증 (OrderedDict이므로 순서가 보장됨)
    assert section_keys == section_titles, \
        f"섹션 키 순서가 일치하지 않습니다: {section_keys} != {section_titles}"


def test_split_into_sections_paragraph_counts():
    """
    문단 수 검증: 각 섹션의 문단 수가 기대값과 일치
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
첫 번째 문단입니다.

두 번째 문단입니다.

세 번째 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
문단1

문단2

문단3
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # c) 각 섹션의 문단 수가 기대값(3, 3)과 일치
    l1_heading = section_titles[0]
    l2_heading = section_titles[1]

    l1_paragraphs = result["sections"].get(l1_heading, [])
    l2_paragraphs = result["sections"].get(l2_heading, [])

    assert len(l1_paragraphs) == 3, \
        f"L1 섹션 문단 수가 기대값과 다릅니다: {len(l1_paragraphs)} != 3"
    assert len(l2_paragraphs) == 3, \
        f"L2 섹션 문단 수가 기대값과 다릅니다: {len(l2_paragraphs)} != 3"


def test_split_into_sections_intro_outro_empty():
    """
    intro/outro 검증: 해당 테스트 데이터 기준으로 intro/outro는 빈 리스트
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
첫 번째 문단입니다.

두 번째 문단입니다.

세 번째 문단입니다.
## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
문단1

문단2

문단3
"""

    section_titles = [
        "## L1: 양육비 미지급 상황에서 오늘 확인할 핵심",
        "## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)",
    ]

    result = split_into_sections(text, section_titles)

    # d) intro/outro는 빈 리스트(해당 테스트 데이터 기준)
    # 주의: 실제로는 첫 헤딩 전에 내용이 없으면 intro가 빈 리스트일 수 있음
    # 마지막 헤딩 이후에 내용이 없으면 outro가 빈 리스트일 수 있음
    assert isinstance(result["intro"], list), "intro는 리스트여야 합니다"
    assert isinstance(result["outro"], list), "outro는 리스트여야 합니다"

    # 이 테스트 데이터는 첫 헤딩이 바로 시작하므로 intro는 빈 리스트 또는 빈 문자열 리스트
    # 마지막 헤딩 이후 내용이 없으므로 outro도 빈 리스트
    intro_content = [item for item in result["intro"] if item.strip()] if result["intro"] else []
    outro_content = [item for item in result["outro"] if item.strip()] if result["outro"] else []

    # intro와 outro가 비어있거나 빈 문자열만 포함하는지 확인
    assert len(intro_content) == 0, \
        f"intro가 비어있지 않습니다: {result['intro']}"
    assert len(outro_content) == 0, \
        f"outro가 비어있지 않습니다: {result['outro']}"


