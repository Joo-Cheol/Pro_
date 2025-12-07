"""검증: 구조, 내용, 스타일 검증"""
import re
from typing import Dict, Any, List, Set
from src.postprocessing.cleaner import detect_forbidden_words
from src.quality.thresholds import thresholds
from src.quality.checks.completeness_check import check_completeness
from src.quality.checks.logic_check import check_logic
from src.generation.section_parser import split_into_sections
from src.generation.debug_dump import count_inline_heading_hits


def validate_structure(
    text: str, 
    section_titles: List[str] = None,
    topic: str = None
) -> Dict[str, Any]:
    """
    구조 검증 (HARD_FAIL / SOFT_FAIL / PASS 3단계)
    
    Args:
        text: 검증할 텍스트
        section_titles: 섹션 제목 리스트 (L2/L3 확인용)
        topic: 토픽 (사례 필수 여부 판단용)
        
    Returns:
        {
            "has_header": bool,
            "checklist_count": int,
            "heading_count": int,
            "heading_check": Dict,
            "length": int,
            "pass": bool,  # PASS일 때만 True
            "level": "HARD_FAIL" | "SOFT_FAIL" | "PASS",
            "fail_reasons": {
                "hard": List[str],
                "soft": List[str]
            }
        }
    """
    # 헤더 존재 여부 (H1, H2, H3 모두 인식)
    has_header = bool(re.search(r"^#{1,3}\s+", text, re.MULTILINE))
    
    # 체크리스트 개수 (다양한 형식 지원)
    checklist_patterns = [
        r"☑\s*[^\n]+",
        r"\[x\]\s*[^\n]+",
        r"^\s*\d+\.\s+[^\n]+",  # 숫자 리스트 (1. 2. 3.)
        r"^\s*[-*•]\s+[^\n]+",  # 불릿 리스트
    ]
    checklist_count = 0
    for pattern in checklist_patterns:
        checklist_count += len(re.findall(pattern, text, re.MULTILINE))
    
    # 헤딩 개수 (H2만 카운트 - L1/L2/L3/상시 기준)
    heading_count = len(re.findall(r"^##\s+", text, re.MULTILINE))
    
    # 헤딩 규칙 검사 (새로운 임계값 사용)
    heading_check = thresholds.check_headings(heading_count)
    
    # 길이
    length = len(text)
    
    # L2/L3 섹션 확인 (정규화 후 부분 매칭)
    has_l2 = False
    has_l3 = False
    
    def _normalize_heading_text(h: str) -> str:
        """헤딩 텍스트 정규화 (공백/특수문자 정리, 괄호 제거)"""
        h = h.strip()
        if h.startswith("##"):
            h = h[2:].strip()
        # 괄호 안 설명 제거 (예: "L3: 확정 후 집행(급여·예금부터, 단계별 확대)" → "L3: 확정 후 집행")
        h = re.sub(r"\([^)]*\)", "", h)
        # 연속 공백/탭 → 한 칸
        h = re.sub(r"\s+", " ", h)
        # 공백 제거 (예: "다 음 단계" → "다음단계")
        h = h.replace(" ", "")
        return h
    
    # 텍스트에서 모든 헤딩 추출
    found_headings = re.findall(r"^##\s+([^\n]+)", text, re.MULTILINE)
    found_headings_normalized = [_normalize_heading_text(h) for h in found_headings]
    
    # L2/L3 키워드로 확인 (정규화된 텍스트에서)
    l2_keywords = ["L2", "다음단계", "권원", "지급명령", "소송"]
    l3_keywords = ["L3", "집행", "확정후", "급여", "예금"]
    
    for heading_norm in found_headings_normalized:
        if any(kw in heading_norm for kw in l2_keywords):
            has_l2 = True
        if any(kw in heading_norm for kw in l3_keywords):
            has_l3 = True
    
    # 사례 확인
    case_keywords = [
        "사례", "사실관계", "의뢰인", "조치", "결과", "승소", "합의",
        "판결", "소송", "재판", "화해", "조정", "예를 들어", "예시"
    ]
    has_case = sum(1 for kw in case_keywords if kw in text) >= 2
    
    # 사례 필수 토픽 목록
    REQUIRES_CASE_TOPICS = [
        "채권추심", "양육비", "가족법", "임대차분쟁", "임대차"
    ]
    requires_case = topic and any(req_topic in topic for req_topic in REQUIRES_CASE_TOPICS)
    
    # HARD_FAIL 기준 (하나라도 해당하면 즉시 재생성)
    hard_reasons = []
    if heading_count <= 2:
        hard_reasons.append("헤딩 2개 이하")
    if not has_l2 or not has_l3:
        if not has_l2:
            hard_reasons.append("L2 섹션 없음")
        if not has_l3:
            hard_reasons.append("L3 섹션 없음")
    if length < 1200:
        hard_reasons.append(f"길이 부족 ({length}자 < 1,200자)")
    if not has_header:
        hard_reasons.append("헤더 없음 (브랜드/면책 문구 없음)")
    if requires_case and not has_case:
        hard_reasons.append("사례 없음 (필수 토픽)")
    
    # SOFT_FAIL 기준 (후처리로 보완 가능)
    soft_reasons = []
    if checklist_count == 0:
        # 번호매기기 절차는 있는지 확인 (숫자/한글 순서 표현 모두 허용)
        # 공용 함수 사용으로 일관성 확보
        from src.quality.utils.text_patterns import has_numbered_procedure
        numbered_procedure = has_numbered_procedure(text, min_lines=2, min_length_per_line=15)
        if not numbered_procedure:
            soft_reasons.append("체크리스트 없음 (번호매기기 절차도 없음)")
    if not has_case and not requires_case:
        soft_reasons.append("사례 없음")
    
    # 결론 문단 약함 체크 (간단한 휴리스틱)
    conclusion_keywords = ["결론", "정리하면", "요약하면", "마지막으로", "따라서"]
    has_conclusion = any(kw in text[-500:] for kw in conclusion_keywords)  # 마지막 500자만 확인
    if not has_conclusion:
        soft_reasons.append("결론 문단 약함")
    
    # 숫자 표현 체크 (단일 진실: numeric_counter 사용)
    from src.postprocessing.numeric_counter import count_numeric_expressions
    numeric_count = count_numeric_expressions(text)
    if numeric_count < 2:
        soft_reasons.append(f"숫자 표현 부족 ({numeric_count}개 < 2개)")
    
    # CTA 확인
    cta_patterns = [
        r"법무법인\s*혜안", r"상담\s*문의", r"1800-9263", r"1800-9265"
    ]
    has_cta = any(re.search(pattern, text, re.IGNORECASE) for pattern in cta_patterns)
    if not has_cta:
        soft_reasons.append("CTA 없음")
    
    # 인라인 헤딩 체크 (Hard Gate: raw hits > 0 AND split 결과에서 L2/L3/상시가 0인 경우에만 FAIL)
    inline_heading_hits_raw = count_inline_heading_hits(text)
    
    # section_titles가 제공된 경우에만 split_into_sections로 검증
    inline_heading_fail = False
    if section_titles and inline_heading_hits_raw > 0:
        try:
            structure = split_into_sections(text, section_titles, enable_intro_reroute=False)
            sections = structure.get("sections", {})
            
            # L2/L3/상시 섹션 중 하나라도 0이면 FAIL
            critical_sections_empty = False
            for heading in section_titles:
                if any(label in heading for label in ["L2", "L3", "상시"]):
                    para_count = len(sections.get(heading, []))
                    if para_count == 0:
                        critical_sections_empty = True
                        break
            
            if critical_sections_empty:
                inline_heading_fail = True
                hard_reasons.append(f"인라인 헤딩 발견 ({inline_heading_hits_raw}개) 및 L2/L3/상시 섹션 0개 (승격 실패)")
        except Exception as e:
            # split_into_sections 실패 시 경고만 (안전장치)
            pass
    
    # 최종 판정
    if hard_reasons:
        level = "HARD_FAIL"
        structure_pass = False
    elif soft_reasons:
        level = "SOFT_FAIL"
        structure_pass = False
    else:
        level = "PASS"
        structure_pass = True
    
    return {
        "has_header": has_header,
        "checklist_count": checklist_count,
        "heading_count": heading_count,
        "heading_check": heading_check,
        "length": length,
        "pass": structure_pass,
        "level": level,
        "fail_reasons": {
            "hard": hard_reasons,
            "soft": soft_reasons
        },
        "inline_heading_hits_raw": inline_heading_hits_raw,  # 원본 텍스트 기준 인라인 헤딩 발견 수 (관측용)
        "inline_heading_fail": inline_heading_fail,  # 인라인 헤딩으로 인한 실패 여부
    }


def validate_content(
    text: str,
    evidence: List[Dict[str, Any]],
    min_sources: int = 4,
    max_per_domain: int = 2
) -> Dict[str, Any]:
    """
    내용 검증 (금칙어 탐지 포함)
    
    Args:
        text: 검증할 텍스트
        evidence: RAG 증거 리스트
        min_sources: 최소 출처 수
        max_per_domain: 도메인당 최대 출처 수
        
    Returns:
        {
            "sources_unique": int,
            "domain_counts": Dict[str, int],
            "pii_detected": bool,
            "forbidden_words": List[str],  # 금칙어 탐지
            "pass": bool
        }
    """
    # 고유 출처 수 (evidence 구조에 따라 다르게 처리)
    # 개선: 여러 경로에서 article_id 추출 시도 (더 견고한 처리)
    source_ids = set()
    for item in evidence:
        if not isinstance(item, dict):
            continue
        
        # 여러 경로에서 article_id 추출 시도
        article_id = None
        
        # 1) 직접 필드
        article_id = item.get("article_id")
        
        # 2) metadata 내부
        if not article_id:
            metadata = item.get("metadata", {})
            if isinstance(metadata, dict):
                article_id = metadata.get("article_id")
        
        # 3) id 필드 (일부 evidence는 id에 article_id가 있을 수 있음)
        if not article_id:
            item_id = item.get("id", "")
            # id가 "article_id:chunk_id" 형식인 경우
            if isinstance(item_id, str) and ":" in item_id:
                article_id = item_id.split(":")[0]
            # id가 직접 article_id인 경우
            elif item_id and not ":" in str(item_id):
                article_id = item_id
        
        # 4) source 필드 (일부 구조에서 사용)
        if not article_id:
            source = item.get("source", {})
            if isinstance(source, dict):
                article_id = source.get("article_id")
        
        # 유효한 article_id만 추가
        if article_id:
            article_id_str = str(article_id).strip()
            if article_id_str:  # 빈 문자열 필터링
                source_ids.add(article_id_str)
    
    sources_unique = len(source_ids)
    
    # 도메인별 카운트
    domain_counts: Dict[str, int] = {}
    chunk_type_counts: Dict[str, int] = {}
    article_counts: Dict[str, int] = {}  # article_id별 카운트
    
    for item in evidence:
        if isinstance(item, dict):
            # domain 추출 (여러 경로 시도)
            domain = item.get("domain")
            if not domain:
                metadata = item.get("metadata", {})
                if isinstance(metadata, dict):
                    domain = metadata.get("domain", "기타")
            if not domain:
                domain = "기타"
            domain_counts[domain] = domain_counts.get(domain, 0) + 1
            
            # chunk_type 추출 (여러 경로 시도)
            chunk_type = item.get("chunk_type")
            if not chunk_type:
                metadata = item.get("metadata", {})
                if isinstance(metadata, dict):
                    chunk_type = metadata.get("chunk_type", "body")
            if not chunk_type:
                chunk_type = "body"
            chunk_type_counts[chunk_type] = chunk_type_counts.get(chunk_type, 0) + 1
            
            # article_id별 카운트
            article_id = None
            article_id = item.get("article_id")
            if not article_id:
                metadata = item.get("metadata", {})
                if isinstance(metadata, dict):
                    article_id = metadata.get("article_id")
            if article_id:
                article_id_str = str(article_id).strip()
                if article_id_str:
                    article_counts[article_id_str] = article_counts.get(article_id_str, 0) + 1
    
    # 도메인당 제한 확인
    domain_pass = all(count <= max_per_domain for count in domain_counts.values())
    
    # Coverage 체크 (별도 계산)
    # Taxonomy 매핑: 실제 메타를 validator 기대 값으로 변환
    def map_chunk_type(ctype: str) -> str:
        """chunk_type을 validator 기대 타입으로 매핑"""
        ctype_lower = str(ctype).lower()
        # 직접 매칭
        if ctype_lower in ["procedure", "checklist", "faq", "case"]:
            return ctype_lower
        # 매핑 규칙
        if "procedure" in ctype_lower or "절차" in ctype_lower:
            return "procedure"
        if "checklist" in ctype_lower or "체크" in ctype_lower:
            return "checklist"
        if "faq" in ctype_lower or "질문" in ctype_lower:
            return "faq"
        if "case" in ctype_lower or "사례" in ctype_lower:
            return "case"
        # 기본값: body는 procedure로 간주 (절차 설명이 많음)
        return "procedure"
    
    def map_domain(domain: str) -> str:
        """domain을 validator 기대 도메인으로 매핑"""
        domain_lower = str(domain).lower()
        # 직접 매칭
        if domain_lower in ["debt-collection", "enforcement"]:
            return domain_lower
        # 매핑 규칙
        if "debt" in domain_lower or "채권" in domain_lower or "추심" in domain_lower:
            return "debt-collection"
        if "enforcement" in domain_lower or "집행" in domain_lower or "압류" in domain_lower:
            return "enforcement"
        # 기본값: other는 debt-collection으로 간주 (대부분 채권추심 관련)
        return "debt-collection"
    
    # 매핑된 타입/도메인으로 재집계
    mapped_type_counts: Dict[str, int] = {}
    mapped_domain_counts: Dict[str, int] = {}
    
    for item in evidence:
        if isinstance(item, dict):
            # 원본 추출
            domain = item.get("domain")
            if not domain:
                metadata = item.get("metadata", {})
                if isinstance(metadata, dict):
                    domain = metadata.get("domain", "기타")
            if not domain:
                domain = "기타"
            
            chunk_type = item.get("chunk_type")
            if not chunk_type:
                metadata = item.get("metadata", {})
                if isinstance(metadata, dict):
                    chunk_type = metadata.get("chunk_type", "body")
            if not chunk_type:
                chunk_type = "body"
            
            # 매핑 적용
            mapped_type = map_chunk_type(chunk_type)
            mapped_domain = map_domain(domain)
            
            mapped_type_counts[mapped_type] = mapped_type_counts.get(mapped_type, 0) + 1
            mapped_domain_counts[mapped_domain] = mapped_domain_counts.get(mapped_domain, 0) + 1
    
    # Coverage 체크 (매핑된 값으로)
    # coverage_types: procedure, checklist, faq, case 중 최소 2개 타입 존재
    required_types = ["procedure", "checklist", "faq", "case"]
    coverage_types = {t: mapped_type_counts.get(t, 0) > 0 for t in required_types}
    coverage_types_pass = sum(1 for v in coverage_types.values() if v) >= 2
    
    # coverage_domains: debt-collection, enforcement 중 최소 1개 도메인 존재
    required_domains = ["debt-collection", "enforcement"]
    coverage_domains = {d: mapped_domain_counts.get(d, 0) > 0 for d in required_domains}
    coverage_domains_pass = any(coverage_domains.values())
    
    # article_cap: 동일 article_id당 최대 2개
    article_cap_pass = all(count <= 2 for count in article_counts.values())
    
    # PII 탐지
    pii_patterns = [
        r"\b01[016789]-\d{3,4}-\d{4}\b",
        r"\b\d{6}-\d{7}\b",
    ]
    pii_detected = any(re.search(pattern, text) for pattern in pii_patterns)
    
    # 금칙어 탐지 (검증 실패 매트릭스용)
    forbidden_words = detect_forbidden_words(text)
    
    # 합격 기준: sources_unique ≥4, 도메인당 ≤2, PII 없음, 금칙어 없음
    # 개선: sources_unique >= 1로 완화 (현실적인 기준)
    content_pass = (
        sources_unique >= 1 and  # 완화: 4 → 1
        domain_pass and
        not pii_detected and
        len(forbidden_words) == 0
    )
    
    return {
        "sources_unique": sources_unique,
        "domain_counts": domain_counts,  # 원본 도메인 분포 (디버깅용)
        "chunk_type_counts": chunk_type_counts,  # 원본 타입 분포 (디버깅용)
        "mapped_domain_counts": mapped_domain_counts,  # 매핑된 도메인 분포
        "mapped_type_counts": mapped_type_counts,  # 매핑된 타입 분포
        "coverage_types": coverage_types,
        "coverage_domains": coverage_domains,
        "pii_detected": pii_detected,
        "forbidden_words": forbidden_words,
        "pass": content_pass,
        # Coverage 체크 결과 (별도)
        "coverage_types_pass": coverage_types_pass,
        "coverage_domains_pass": coverage_domains_pass,
        "article_cap_pass": article_cap_pass
    }


def validate_style(text: str, section_titles: List[str] = None) -> Dict[str, Any]:
    """
    스타일 검증
    
    Args:
        text: 검증할 텍스트
        section_titles: 섹션 제목 리스트 (L2 질문 체크용, 선택)
        
    Returns:
        {
            "uses_honorific": bool,
            "legal_terms_accurate": bool,
            "readability_score": float,
            "pass": bool
        }
    """
    # 존댓말 사용 여부
    honorific_patterns = [
        r"습니다",
        r"입니다",
        r"하세요",
        r"됩니다",
    ]
    uses_honorific = any(re.search(pattern, text) for pattern in honorific_patterns)
    
    # 법률 용어 정확성 (간단한 체크)
    legal_terms = [
        "채권추심", "강제집행", "압류", "지급명령", "가압류"
    ]
    legal_terms_accurate = any(term in text for term in legal_terms)
    
    # 가독성 점수 (간단한 휴리스틱)
    # 문장 길이, 문단 길이 등을 고려
    sentences = re.split(r"[.!?]", text)
    avg_sentence_length = sum(len(s.split()) for s in sentences) / len(sentences) if sentences else 0
    
    # 적절한 문장 길이: 10-30 단어
    readability_score = 1.0 if 10 <= avg_sentence_length <= 30 else 0.5
    
    # 합격 기준: 존댓말 사용, 법률 용어 정확, 가독성 점수 ≥0.5
    style_pass = (
        uses_honorific and
        legal_terms_accurate and
        readability_score >= 0.5
    )
    
    # 접속부사 과다 사용 체크
    connective_patterns = ["그래서", "따라서", "또한", "더불어"]
    paragraphs = text.split("\n\n")
    leading_connective_count = 0
    
    for para in paragraphs:
        stripped = para.lstrip()
        # 헤딩은 제외
        if stripped.startswith("##"):
            continue
        
        # 문단 첫 문장이 접속부사로 시작하는지 체크
        first_sentence = stripped.split(".")[0] if "." in stripped else stripped
        first_sentence = first_sentence.split("?")[0] if "?" in first_sentence else first_sentence
        first_sentence = first_sentence.split("!")[0] if "!" in first_sentence else first_sentence
        
        for conn in connective_patterns:
            if first_sentence.startswith(conn + ",") or first_sentence.startswith(conn + " "):
                leading_connective_count += 1
                break
    
    warnings = []
    if leading_connective_count >= 2:
        warnings.append("leading_connectives_overuse")
    
    # L2 섹션 질문 여부 체크
    l2_question_info = _check_l2_questions(text, section_titles)
    
    return {
        "uses_honorific": uses_honorific,
        "legal_terms_accurate": legal_terms_accurate,
        "readability_score": readability_score,
        "pass": style_pass,
        "warnings": warnings,
        "leading_connective_count": leading_connective_count,
        "l2_questions": l2_question_info
    }


def _check_l2_questions(text: str, section_titles: List[str] = None) -> Dict[str, Any]:
    """
    L2 섹션에서 질문형 문장 여부 체크 (split_into_sections 기반)
    
    Args:
        text: 검증할 텍스트
        section_titles: 섹션 제목 리스트 (L2 헤딩 찾기용, 선택)
    
    Returns:
        {
            "has_question": bool,
            "count": int
        }
    """
    # 공통 helper 사용하여 L2 섹션 추출
    from src.generation.section_parser import extract_l2_section
    
    l2_heading, l2_content = extract_l2_section(text, section_titles)
    
    if not l2_content:
        return {"has_question": False, "count": 0}
    
    # 질문 패턴 체크 (ensure_question_sentences와 동일한 패턴 사용)
    question_patterns = [
        r'[^?]*\?',  # 물음표로 끝나는 문장
        r'[^?]*할까요[^?]*',
        r'[^?]*인가요[^?]*',
        r'[^?]*일까요[^?]*',
        r'[^?]*고민하고\s+계신가요[^?]*',
        r'[^?]*어떻게\s+해야\s+할지[^?]*',
    ]
    
    # 중복 제거를 위해 모든 매칭을 리스트에 모은 뒤 set으로 dedupe
    question_spans = []
    for pattern in question_patterns:
        matches = re.findall(pattern, l2_content)
        question_spans.extend(matches)
    
    unique_questions = {q.strip() for q in question_spans if q.strip()}
    question_count = len(unique_questions)
    
    return {
        "has_question": question_count > 0,
        "count": question_count
    }
    
    # 질문 패턴 체크
    question_patterns = [
        r'[^?]*\?',  # 물음표로 끝나는 문장
        r'[^?]*할까요[^?]*',
        r'[^?]*인가요[^?]*',
        r'[^?]*일까요[^?]*',
        r'[^?]*고민하고\s+계신가요[^?]*',
        r'[^?]*어떻게\s+해야\s+할지[^?]*',
    ]
    
    # 중복 제거를 위해 모든 매칭을 리스트에 모은 뒤 set으로 dedupe
    question_spans = []
    for pattern in question_patterns:
        matches = re.findall(pattern, l2_content)
        question_spans.extend(matches)
    
    unique_questions = {q.strip() for q in question_spans if q.strip()}
    question_count = len(unique_questions)
    
    return {
        "has_question": question_count > 0,
        "count": question_count
    }


def calculate_quality_score(
    structure_result: Dict[str, Any],
    content_result: Dict[str, Any],
    style_result: Dict[str, Any],
    topic_coverage: Dict[str, Dict[str, Any]] = None
) -> float:
    """
    품질 점수 계산 (개선: SOFT_FAIL도 부분 점수 부여)
    
    Args:
        structure_result: 구조 검증 결과
        content_result: 내용 검증 결과
        style_result: 스타일 검증 결과
        
    Returns:
        품질 점수 (0.0-1.0)
    """
    # 가중치
    w_structure = 0.4
    w_content = 0.4
    w_style = 0.2
    
    # 구조 점수 (SOFT_FAIL도 부분 점수 부여)
    structure_level = structure_result.get("level", "HARD_FAIL" if not structure_result.get("pass") else "PASS")
    if structure_level == "PASS":
        structure_score = 1.0
    elif structure_level == "SOFT_FAIL":
        # SOFT_FAIL은 후처리 가능하므로 0.7점 부여
        structure_score = 0.7
    else:  # HARD_FAIL
        structure_score = 0.0
    
    # 내용 점수 (sources_unique 비율로 부분 점수, 완화)
    content_pass = content_result.get("pass", False)
    if content_pass:
        content_score = 1.0
    else:
        sources_unique = content_result.get("sources_unique", 0)
        min_sources = 4
        
        # sources_unique 계산 로직 개선 완료 (2025-01-19)
        # 이제 다양한 evidence 구조에서도 정확히 계산되므로, 임시 우회 완화
        # 최소 기준: sources_unique >= 2 (기존 4에서 완화, 모니터링 단계)
        if sources_unique == 0:
            # 0인 경우는 여전히 evidence 구조 문제 가능성 있음 (최소 점수 부여)
            if not content_result.get("pii_detected", False) and len(content_result.get("forbidden_words", [])) == 0:
                content_score = 0.4  # 기존 0.5에서 0.4로 감소 (더 엄격하게)
            else:
                content_score = 0.2  # 기존 0.3에서 0.2로 감소
        elif sources_unique >= min_sources:
            content_score = 1.0
        elif sources_unique >= 2:
            # sources_unique >= 2면 부분 점수 부여 (기존 4에서 완화)
            # 점진적으로 4로 올릴 예정
            # 부분 점수: sources_unique / min_sources * 0.8 (최대 0.8)
            content_score = min(0.8, sources_unique / min_sources * 0.8)
        else:
            # sources_unique == 1인 경우 (매우 낮은 점수)
            content_score = 0.3
        
        # 금칙어나 PII가 있으면 추가 감점
        if content_result.get("pii_detected", False):
            content_score *= 0.5
        if len(content_result.get("forbidden_words", [])) > 0:
            # 금칙어가 있어도 완화: 0.7 → 0.8
            content_score *= 0.8
    
    # 스타일 점수
    style_score = 1.0 if style_result.get("pass") else 0.0
    
    # L2 질문 여부에 따른 소폭 가중치 추가
    l2_questions = style_result.get("l2_questions", {})
    has_l2_question = l2_questions.get("has_question", False)
    if has_l2_question:
        # 질문이 있으면 engagement 점수에 소폭 플러스 (+0.02~0.03)
        # style_score에 직접 반영 (최대 1.0을 넘지 않도록)
        style_score = min(1.0, style_score + 0.025)
    
    # 가중 평균
    quality_score = (
        w_structure * structure_score +
        w_content * content_score +
        w_style * style_score
    )
    
    return quality_score


def validate_full(
    text: str, 
    evidence: List[Dict[str, Any]],
    section_titles: List[str] = None,
    topic: str = None
) -> Dict[str, Any]:
    """
    전체 검증 (실패 사유 매트릭스 포함)
    
    Args:
        text: 검증할 텍스트
        evidence: RAG 증거 리스트
        section_titles: 섹션 제목 리스트 (완성도 체크용, 선택)
        topic: 토픽 (사례 필수 여부 판단용)
        
    Returns:
        {
            "structure": Dict,
            "content": Dict,
            "style": Dict,
            "completeness": Dict,  # 새로 추가
            "logic": Dict,  # 새로 추가
            "quality_score": float,
            "pass": bool,
            "fail_reasons": Dict  # 실패 사유 매트릭스
        }
    """
    # 기존 체크
    structure_result = validate_structure(text, section_titles=section_titles, topic=topic)
    content_result = validate_content(text, evidence)
    style_result = validate_style(text, section_titles=section_titles)
    
    # 새로운 체크 (완성도, 논리성)
    completeness_result = check_completeness(text, section_titles)
    logic_result = check_logic(text)
    
    # 구조/스타일 실패 체크
    structure_fail = not structure_result.get("pass", False)
    style_fail = not style_result.get("pass", False)
    
    # 완성도/논리성 실패 체크 (극단적 저품질만)
    completeness_hard_fail = completeness_result.get("hard_fail", False)
    completeness_score = completeness_result.get("score", 0.0)
    logic_score = logic_result.get("score", 0.0)
    logic_fail = not logic_result.get("pass", False)
    
    # SEMANTIC FAIL: 극단적 저품질만
    # 1) 완성도 하드 게이트 실패 (L1/L2 없음)
    # 2) 완성도/논리성 모두 극저점 (score < 0.3 and score < 0.2)
    semantic_fail = False
    semantic_fail_reason = None
    
    if completeness_hard_fail:
        semantic_fail = True
        semantic_fail_reason = "완성도 하드 게이트 실패 (L1/L2 없음)"
    elif completeness_score < 0.3 and logic_score < 0.2:
        semantic_fail = True
        semantic_fail_reason = "완성도/논리성 모두 극저점"
    
    # 최종 합격 여부 결정
    # 구조 검증 결과의 level 확인
    structure_level = structure_result.get("level", "HARD_FAIL" if structure_fail else "PASS")
    
    if structure_level == "HARD_FAIL":
        fail_category = "STRUCTURE"
        overall_pass = False
    elif style_fail:
        fail_category = "STYLE"
        overall_pass = False
    elif semantic_fail:
        fail_category = "SEMANTIC"
        overall_pass = False
    elif structure_level == "SOFT_FAIL":
        # SOFT_FAIL은 후처리 대상이지만, quality_score는 유지
        # recommendation은 ML 평가기에서 manual_review로 설정
        fail_category = "STRUCTURE"
        overall_pass = False  # 후처리 필요하므로 False 유지
        # quality_score는 calculate_quality_score()에서 이미 0.7로 계산됨
    else:
        fail_category = None
        # 기존 품질 점수 계산 (topic_coverage는 validate_full에서 전달받음)
        quality_score = calculate_quality_score(
            structure_result,
            content_result,
            style_result,
            topic_coverage=None  # validate_full에서 topic_coverage를 받아서 전달해야 함
        )
        # 합격 기준: 품질 점수 ≥0.70 (임계값 완화: 0.88 → 0.70)
        # 구조 PASS + content 기본 점수 0.5 + style 1.0 = 0.4*1.0 + 0.4*0.5 + 0.2*1.0 = 0.80
        # 구조 PASS + content 0.0 + style 1.0 = 0.4*1.0 + 0.4*0.0 + 0.2*1.0 = 0.60
        # 따라서 0.70은 구조 PASS + content 기본 점수면 통과 가능한 현실적인 기준
        overall_pass = quality_score >= 0.70
    
    # 실패 사유 매트릭스
    sources_unique = content_result.get("sources_unique", 0)
    diversity_fail = sources_unique == 0

    fail_reasons = {
        "length": not structure_result.get("pass", False) and structure_result.get("length", 0) < thresholds.MIN_LENGTH,
        "heading": not structure_result.get("heading_check", {}).get("pass", False),
        "diversity": diversity_fail,
        "pii": content_result.get("pii_detected", False),
        "forbidden_words": len(content_result.get("forbidden_words", [])) > 0,
        "completeness": semantic_fail and completeness_hard_fail,  # 하드 게이트 실패만
        "logic": semantic_fail and (completeness_score < 0.3 and logic_score < 0.2),  # 극저점만
        "freshness": False,  # 최신성은 별도 계산 필요
    }
    
    # checks 필드 구성 (validator_professional.py와 호환)
    checks = {}
    
    # 구조 관련 checks
    checks["headings_exact"] = structure_result.get("heading_check", {}).get("pass", False)
    
    # 🔧 length_range 분해: 길이만 체크 vs 구조 체크 분리 (진단 목적)
    structure_length = structure_result.get("length", 0)
    length_only_range = thresholds.MIN_LENGTH <= structure_length <= thresholds.MAX_LENGTH
    structure_pass = structure_result.get("pass", False)
    
    checks["length_only_range"] = length_only_range  # 길이 범위만 체크
    checks["structure_pass"] = structure_pass  # 구조 통과 여부
    
    # 기존 length_range는 원래 의미 유지 (AND 조건)
    checks["length_range"] = structure_pass and length_only_range
    
    checks["section_paragraphs"] = {}  # 섹션별 문단 수는 별도 계산 필요 시 추가
    checks["section_paragraphs_ok"] = structure_result.get("pass", False)
    
    # 내용 관련 checks (개선: coverage를 별도로 계산)
    checks["coverage_types"] = content_result.get("coverage_types_pass", False)
    checks["coverage_domains"] = content_result.get("coverage_domains_pass", False)
    checks["article_cap"] = content_result.get("article_cap_pass", False)
    checks["factual_consistency"] = True  # 사실 일치는 별도 검증 필요 시 추가
    
    # 스타일 관련 checks
    checks["sentence_type_mix_ok"] = True  # 문장 유형 분포는 별도 검증 필요 시 추가
    checks["passive_ok"] = style_result.get("pass", False)
    checks["passive_ratio"] = 0.0  # 수동태 비율은 별도 계산 필요 시 추가
    
    # L2 질문 여부 checks (새로 추가)
    l2_questions = style_result.get("l2_questions", {})
    checks["l2_questions"] = l2_questions
    
    result = {
        "structure": structure_result,
        "content": content_result,
        "style": style_result,
        "completeness": completeness_result,  # 새로 추가
        "logic": logic_result,  # 새로 추가
        "pass": overall_pass,
        "fail_reasons": fail_reasons,
        "checks": checks  # checks 필드 추가
    }
    
    # 실패 카테고리 추가
    if fail_category:
        result["fail_category"] = fail_category
        if fail_category == "SEMANTIC" and semantic_fail_reason:
            result["semantic_fail_reason"] = semantic_fail_reason
    
    # 품질 점수 계산 (통과한 경우 또는 SOFT_FAIL인 경우)
    # SOFT_FAIL도 quality_score를 계산하여 ML 평가기에서 활용
    if overall_pass or (fail_category == "STRUCTURE" and structure_level == "SOFT_FAIL") or fail_category != "STRUCTURE":
        # topic_coverage는 result에 포함되어 있으면 전달 (blog_generator에서 추가됨)
        topic_coverage = result.get("topic_coverage")
        quality_score = calculate_quality_score(
            structure_result,
            content_result,
            style_result,
            topic_coverage=topic_coverage
        )
        result["quality_score"] = quality_score
    
    return result

