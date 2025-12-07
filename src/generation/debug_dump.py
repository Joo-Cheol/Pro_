"""
디버깅용 덤프 유틸리티

Phase C: "L1/L2가 0으로 떨어지는 지점"을 단계별 덤프로 특정

기능:
- dump_text: 텍스트 스냅샷 저장
- dump_section_counts: split_into_sections로 계산한 섹션별 문단 카운트 저장
"""
import json
import re
from pathlib import Path
from typing import List, Dict, Any
from datetime import datetime
from .section_parser import split_into_sections, lift_inline_section_headings

# 인라인 헤딩 카운트용 정규식 패턴
RE_ANY_HEADING = re.compile(r'##\s*(?:L1|L2|L3|상시)\s*:', re.MULTILINE | re.IGNORECASE)
RE_LINE_START_HEADING = re.compile(r'(?m)^\s*##\s*(?:L1|L2|L3|상시)\s*:', re.IGNORECASE)


def _strip_fences(text: str) -> str:
    """
    코드펜스 블록 제거 (``` ... ```)
    
    Args:
        text: 원본 텍스트
        
    Returns:
        코드펜스가 제거된 텍스트
    """
    fenced_pattern = re.compile(r"```.*?```", re.DOTALL)
    return fenced_pattern.sub("", text)


def count_inline_heading_hits(text: str) -> int:
    """
    인라인 헤딩(문단 중간의 ## Lx/상시:) 카운트
    
    방법:
    - 전체 헤딩 수 - 라인 시작 헤딩 수 = 인라인 헤딩 수
    
    Args:
        text: 분석할 텍스트
        
    Returns:
        인라인 헤딩 개수 (0 이상)
    """
    # 코드펜스 제거
    t = _strip_fences(text)
    
    # 전체 헤딩 수
    total = len(RE_ANY_HEADING.findall(t))
    
    # 라인 시작 헤딩 수
    line_start = len(RE_LINE_START_HEADING.findall(t))
    
    # 인라인 헤딩 = 전체 - 라인 시작
    return max(0, total - line_start)


def _generate_run_id(seed: int = None, topic: str = None) -> str:
    """
    run_id 생성: 날짜+seed+topic에서 만들기 (충돌 방지)
    
    Args:
        seed: 랜덤 시드
        topic: 주제
        
    Returns:
        run_id 문자열
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    parts = [timestamp]
    
    if seed is not None:
        parts.append(f"seed{seed}")
    
    if topic:
        # topic에서 파일명으로 사용할 수 없는 문자 제거
        safe_topic = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in topic[:30])
        parts.append(safe_topic)
    
    return "_".join(parts)


def dump_text(stage: str, text: str, run_id: str) -> Path:
    """
    텍스트 스냅샷 저장
    
    Args:
        stage: 스테이지 이름 (예: "after_llm_raw", "after_purify")
        text: 저장할 텍스트
        run_id: 실행 ID
        
    Returns:
        저장된 파일 경로
    """
    debug_dir = Path("reports") / "debug" / run_id
    debug_dir.mkdir(parents=True, exist_ok=True)
    
    # 파일명: {idx}_{stage}.txt
    # idx는 파일 개수로 자동 계산
    existing_files = list(debug_dir.glob(f"*_{stage}.txt"))
    idx = len(existing_files)
    
    file_path = debug_dir / f"{idx:02d}_{stage}.txt"
    
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(text)
    
    return file_path


def dump_section_counts(
    stage: str,
    text: str,
    section_titles: List[str],
    run_id: str
) -> Path:
    """
    split_into_sections로 계산한 섹션별 문단 카운트 저장
    
    Args:
        stage: 스테이지 이름
        text: 분석할 텍스트
        section_titles: 섹션 제목 리스트
        run_id: 실행 ID
        
    Returns:
        저장된 파일 경로
    """
    debug_dir = Path("reports") / "debug" / run_id
    debug_dir.mkdir(parents=True, exist_ok=True)
    
    # 인라인 헤딩 히트 수 계산 (원본 텍스트 기준)
    inline_heading_hits_raw = count_inline_heading_hits(text)
    
    # 승격 적용 후 인라인 헤딩 히트 수 계산
    lifted_text = lift_inline_section_headings(text)
    inline_heading_hits_after_lift = count_inline_heading_hits(lifted_text)
    
    # split_into_sections 호출 (원본 텍스트 기준)
    structure = split_into_sections(text, section_titles, enable_intro_reroute=False)
    
    # 섹션별 문단 수 계산
    section_counts = {}
    for heading in section_titles:
        paragraphs = structure["sections"].get(heading, [])
        section_counts[heading] = len(paragraphs)
    
    # JSON 형태로 저장
    data = {
        "stage": stage,
        "intro": len(structure["intro"]) if isinstance(structure["intro"], list) else 0,
        "outro": len(structure["outro"]) if isinstance(structure["outro"], list) else 0,
        "sections": section_counts,
        "end_marker": structure.get("end_marker", ""),
        "total_text_length": len(text),
        "inline_heading_hits_raw": inline_heading_hits_raw,  # 원본 텍스트 기준 인라인 헤딩 수
        "inline_heading_hits_after_lift": inline_heading_hits_after_lift,  # 승격 적용 후 인라인 헤딩 수
    }
    
    # 파일명: {idx}_{stage}.json
    existing_files = list(debug_dir.glob(f"*_{stage}.json"))
    idx = len(existing_files)
    
    file_path = debug_dir / f"{idx:02d}_{stage}.json"
    
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    return file_path

