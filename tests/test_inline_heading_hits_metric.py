"""
인라인 헤딩 히트 수 메트릭 테스트

count_inline_heading_hits 함수가 정확하게 인라인 헤딩만 카운트하는지 검증
"""
import pytest
from src.generation.debug_dump import count_inline_heading_hits


def test_count_inline_heading_hits_line_start_only():
    """
    케이스 A: 라인 시작 헤딩만 있는 텍스트 => raw hits = 0
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다.

## L3: 양육비 강제집행 절차와 주의점
L3 문단입니다.

## 상시: 강제집행 이후 채권추심 실무진의 역할
상시 문단입니다.
"""
    
    hits = count_inline_heading_hits(text)
    assert hits == 0, f"라인 시작 헤딩만 있는 경우 hits는 0이어야 합니다. 실제: {hits}"


def test_count_inline_heading_hits_with_inline():
    """
    케이스 B: "문장... ## L2: ..." 인라인 포함 => raw hits > 0, after_lift hits = 0
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

L1 문단 끝입니다. ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다. ## L3: 양육비 강제집행 절차와 주의점
L3 문단입니다.

## 상시: 강제집행 이후 채권추심 실무진의 역할
상시 문단입니다.
"""
    
    hits = count_inline_heading_hits(text)
    assert hits > 0, f"인라인 헤딩이 있는 경우 hits는 0보다 커야 합니다. 실제: {hits}"
    assert hits == 2, f"인라인 헤딩이 2개 있으므로 hits는 2여야 합니다. 실제: {hits}"


def test_count_inline_heading_hits_skip_code_fence():
    """
    케이스 C: 코드펜스 안의 ## L2: => hits에 포함되지 않음
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

```
코드 블록 안에 ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행) 이렇게 있어도
이것은 카운트되지 않아야 합니다.
```

## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다. ## L3: 양육비 강제집행 절차와 주의점
L3 문단입니다.
"""
    
    hits = count_inline_heading_hits(text)
    # 코드펜스 안의 ## L2:는 카운트되지 않아야 함
    # 인라인 헤딩은 1개만 (## L3:)
    assert hits == 1, f"코드펜스 안의 헤딩은 제외하고, 인라인 헤딩 1개만 카운트되어야 합니다. 실제: {hits}"


def test_count_inline_heading_hits_mixed():
    """
    케이스 D: 라인 시작 헤딩과 인라인 헤딩이 혼재
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다. ## L3: 양육비 강제집행 절차와 주의점
L3 문단입니다.

## 상시: 강제집행 이후 채권추심 실무진의 역할
상시 문단입니다.
"""
    
    hits = count_inline_heading_hits(text)
    # 라인 시작: L1, L2, 상시 (3개)
    # 인라인: L3 (1개)
    # 전체: 4개
    # 라인 시작: 3개
    # 인라인 = 4 - 3 = 1개
    assert hits == 1, f"인라인 헤딩 1개만 카운트되어야 합니다. 실제: {hits}"


def test_count_inline_heading_hits_with_leading_spaces():
    """
    케이스 E: 선행 공백이 있는 라인 시작 헤딩도 정상 헤딩으로 인식
    """
    text = """## L1: 양육비 미지급 상황에서 오늘 확인할 핵심
L1 문단입니다.

    ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
L2 문단1입니다.

L2 문단2입니다. ## L3: 양육비 강제집행 절차와 주의점
L3 문단입니다.
"""
    
    hits = count_inline_heading_hits(text)
    # 라인 시작 (선행 공백 포함): L1, L2 (2개)
    # 인라인: L3 (1개)
    # 전체: 3개
    # 라인 시작: 2개
    # 인라인 = 3 - 2 = 1개
    assert hits == 1, f"선행 공백이 있어도 라인 시작 헤딩으로 인식되어야 합니다. 실제: {hits}"

