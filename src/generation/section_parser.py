"""
Section Parser Module

섹션 파싱 및 조작 (헤딩 보존 핵심 모듈)

공개 API:
- split_paragraphs(content: str) -> List[str]
- split_into_sections(text: str, section_titles: List[str]) -> Dict[str, Any]
- join_sections(structure: Dict, section_titles: List[str], allow_empty: bool = True) -> str
- normalize_headings(md: str, section_titles: List[str]) -> str
- ensure_headings_exist(text: str, section_titles: List[str]) -> str
- count_paragraphs(text: str) -> int  # 단일 소스

불변식:
- join_sections()는 항상 allow_empty=True 기본값 사용
- 빈 섹션이어도 헤딩 라인은 반드시 출력
- 헤딩 순서는 section_titles 순서와 일치
"""
import re
from typing import List, Dict, Any, Optional
from collections import OrderedDict


def split_paragraphs(content: str) -> List[str]:
    """문단 분리 (단일 소스)
    
    "첫째/둘째/셋째" 패턴을 문단 구분으로 인식
    """
    # "첫째/둘째/셋째" 패턴 앞에 강제 개행 추가
    content = re.sub(r'\n(첫째|둘째|셋째|넷째|다섯째,?)', r'\n\n\1', content)
    return [p.strip() for p in re.split(r"\n\s*\n", content.strip()) if p.strip()]


def count_paragraphs(text: str) -> int:
    """
    문단 수 카운트 (단일 소스)
    
    모든 모듈에서 이 함수를 사용하여 중복 계산/불일치 방지
    """
    paragraphs = split_paragraphs(text)
    return len(paragraphs)


def lift_inline_section_headings(text: str) -> str:
    """
    인라인 헤딩 승격: 문단 중간의 "## L1/L2/L3/상시:" 헤딩을 라인 시작으로 승격
    
    요구사항:
    - 문단 중간에 "... ## L2: 제목"처럼 등장하면, "\\n\\n## L2: 제목"으로 바꿔서 헤딩이 라인 시작이 되게 한다.
    - 승격 시 헤딩 앞 공백은 제거해서 line.startswith("##")로 바로 인식되게 한다.
    - 코드펜스( ``` ... ``` ) 내부는 치환하지 않는다.
    
    Args:
        text: 원본 텍스트
        
    Returns:
        인라인 헤딩이 승격된 텍스트
    """
    # 코드펜스 블록 찾기 (간단 버전)
    fenced_pattern = re.compile(r"```.*?```", re.DOTALL)
    
    # 코드펜스 블록과 일반 텍스트 분리
    parts = []
    last_end = 0
    
    for match in fenced_pattern.finditer(text):
        # 코드펜스 이전 텍스트
        before = text[last_end:match.start()]
        parts.append(("text", before))
        # 코드펜스 블록
        parts.append(("fence", match.group(0)))
        last_end = match.end()
    
    # 마지막 코드펜스 이후 텍스트
    if last_end < len(text):
        parts.append(("text", text[last_end:]))
    
    # 일반 텍스트 부분에만 인라인 헤딩 승격 적용
    result_parts = []
    for part_type, part_content in parts:
        if part_type == "fence":
            # 코드펜스는 그대로 유지
            result_parts.append(part_content)
        else:
            # 인라인 헤딩 패턴: 문단 중간의 "## L1/L2/L3/상시:" 찾기
            # 패턴: 앞에 문자가 있고, 공백 후 "## L1/L2/L3/상시:" 형태
            inline_pattern = re.compile(
                r'(?m)([^\n])(\s*)##\s*((?:L1|L2|L3|상시)\s*:\s*[^\n]*)',
                re.IGNORECASE
            )
            
            # 승격: 앞 문자 유지, 개행 2개 추가, 헤딩 앞 공백 제거
            lifted = inline_pattern.sub(r'\1\n\n## \3', part_content)
            
            # "## L2:" 형태에서 이중 공백 정리 (## 뒤 공백 하나로 통일)
            lifted = re.sub(r'##\s+', '## ', lifted)
            
            result_parts.append(lifted)
    
    return ''.join(result_parts)


def _paragraphize_preserve_blank(lines: List[str]) -> List[str]:
    """
    P1-1b: 빈 줄 기준 문단화 (문단 경계 보존)
    
    규칙:
    - 빈 줄은 문단 delimiter로 취급
    - 연속 빈 줄이 와도 buf가 비어 있으면 flush하지 않음
    - 문단 최소 길이 필터 없음 (짧은 문단도 유지)
    - 반환은 strip된 문자열 리스트 (빈 문자열 제외)
    """
    paras = []
    buf = []
    
    for ln in lines:
        # 공백 라인도 delimiter로 취급
        if ln.strip() == "":
            if buf:
                paras.append("\n".join(buf).strip())
                buf = []
            continue
        
        buf.append(ln.rstrip())  # 줄 끝 공백만 제거 (문단 경계는 유지)
    
    if buf:
        paras.append("\n".join(buf).strip())
    
    # 빈 문단 제거
    return [p for p in paras if p]


def _score_heading(raw_heading: str, canon: str) -> int:
    """
    raw_heading이 canon에 얼마나 잘 맞는지 가벼운 점수(키워드 매칭 수)
    
    점수화 기반으로 헤딩 정규화의 정확도 향상
    """
    from .config.settings import GenerationSettings
    settings = GenerationSettings()
    
    h = raw_heading.lower()
    keys = settings.section_keywords.get(canon, [])
    score = 0
    
    # 🔧 패치: 라벨(L1/L2/L3/상시) 힌트 가점을 최우선으로 (가중치 10)
    # 라벨이 일치하면 다른 키워드보다 훨씬 높은 점수 부여
    label_hint = {"L1": "l1", "L2": "l2", "L3": "l3", "상시": "상시"}
    for lab, token in label_hint.items():
        if lab in canon:
            # 라벨이 정확히 일치하면 매우 높은 점수
            if lab.lower() in h or token in h:
                score += 10
                # 라벨이 일치하면 다른 키워드 점수는 무시하고 바로 반환
                return score
    
    # 섹션별 키워드 매칭 (가중치 3)
    for kw in keys:
        if kw.lower() in h:
            score += 3
    
    # 제목 상의 핵심 단어 단순 가점 (가중치 1) - 라벨이 일치하지 않을 때만
    for token in ["지급명령", "소송", "집행", "급여", "예금", "송달", "보전", "가압류", "가처분"]:
        if token in h:
            score += 1
    
    return score


def normalize_heading_to_canon(raw_heading: str, canon_headings: List[str]) -> Optional[str]:
    """
    원시 헤딩을 정규 헤딩으로 정규화 (레벨 기반 매핑 강화)
    
    P1-1b: 레벨(L1/L2/L3/ALWAYS) 기반 매핑을 최우선으로 처리
    - ## L1:로 시작하는 헤딩이면 section_titles 중 ## L1:인 canonical로 무조건 매핑
    - L2/L3/ALWAYS도 동일
    - 콜론 변형(:/：), 공백 변형, 괄호 부가문구는 무시
    
    Returns:
        정규 헤딩 문자열 (매칭 실패 시 None)
    """
    raw_stripped = raw_heading.strip()
    raw_lower = raw_stripped.lower()
    
    # P1-1b: 레벨 추출 (regex 기반, 더 강력한 패턴)
    # ## L1, ##L1, ## L1:, ##L1: 등 모든 변형 처리
    level_match = re.search(r'##\s*l([123])', raw_lower)
    if level_match:
        level = f"L{level_match.group(1)}"
        # 동일 레벨 canonical 찾기
        for canon in canon_headings:
            if canon.startswith(f"## {level}") or canon.startswith(f"##{level}"):
                return canon
    
    # 상시/ALWAYS 처리
    if re.search(r'##\s*(상시|always|공통)', raw_lower):
        for canon in canon_headings:
            if "상시" in canon or "ALWAYS" in canon or "상시" in canon:
                return canon
    
    # 폴백: 점수화 기반 매칭
    best = None
    best_score = -1
    
    for canon in canon_headings:
        s = _score_heading(raw_heading, canon)
        if s > best_score:
            best, best_score = canon, s
    
    # 최소 점수 임계값
    if best_score < 2:
        return None
    
    return best


def split_into_sections(text: str, section_titles: List[str], enable_intro_reroute: bool = False) -> Dict[str, Any]:
    """
    섹션으로 분할 (라인 스캔 방식 - 경계 처리 안정화)
    
    ⚠️ 핵심: 헤딩 ~ 다음 헤딩 전까지를 절단하므로 섹션 간 내용이 섞이지 않음
    
    Args:
        text: 분할할 텍스트
        section_titles: 섹션 헤딩 리스트
        enable_intro_reroute: intro 문단 재배치 활성화 여부 (기본: False)
                             - True: 1차 구조 파이프라인에서만 사용
                             - False: 텍스트 후처리 단계에서 사용 (재배치 비활성화)
    """
    # 인라인 헤딩 승격 전처리 (라인 시작 ##만 인식하는 is_heading()을 위해)
    text = lift_inline_section_headings(text)
    
    stripped = text.rstrip()
    end_marker = ""
    if stripped.endswith("[END]"):
        stripped = stripped[:-5].rstrip()
        end_marker = "[END]"

    structure = {
        "intro": [],
        "sections": OrderedDict((heading, []) for heading in section_titles),
        "outro": [],
        "end_marker": end_marker,
    }

    # 1) 라인 단위로 스캔 (인덱스 보존)
    lines = stripped.splitlines()
    n = len(lines)
    
    # 2) 헤딩 위치 탐색
    # P1-2: ## L1:, ##L1: 등 모든 변형 인식
    def is_heading(line: str) -> bool:
        stripped = line.strip()
        # ## 로 시작하거나 ##L1: 같은 형태도 인식
        return stripped.startswith("##") and (stripped.startswith("## ") or re.match(r'^##[Ll][123]', stripped))
    
    indices = [i for i, l in enumerate(lines) if is_heading(l)]
    
    if not indices:
        # 헤딩이 없으면 intro로 밀어두고 빈 섹션 뼈대 유지
        structure["intro"] = [l for l in lines if l.strip()]
        return structure
    
    # 3) intro: 첫 헤딩 전까지
    structure["intro"] = [l for l in lines[:indices[0]] if l.strip()]
    
    # 4) 구간 자르기: 각 헤딩 ~ 다음 헤딩 전까지
    blocks = []
    for k, idx in enumerate(indices):
        start = idx
        end = indices[k + 1] if k + 1 < len(indices) else n
        blocks.append((start, end))
    
    # 5) 블록을 (헤딩, 본문)으로 매핑
    for start, end in blocks:
        heading_line = lines[start].strip()
        body_lines = lines[start + 1:end]
        
        # P1-2: 정규 헤딩으로 정규화 (레벨 기반 매핑 강화)
        canon = normalize_heading_to_canon(heading_line, section_titles)
        
        # P1-2: 헤딩 정규화 실패 시 레벨 기반 안전장치 강화
        if canon is None:
            heading_lower = heading_line.lower()
            
            # P1-2: L1 강제 인식 (## L1:로 시작하면 무조건 L1로 분류)
            # 공백/괄호/부제목이 달라도 L1로 분류
            if re.search(r'^\s*##\s*l1\s*:', heading_lower):
                canon = next((h for h in section_titles if "L1" in h), None)
                if canon:
                    print(f"[INFO] split_into_sections: L1 강제 인식 - 원본='{heading_line}' → {canon}")
            
            # 레벨 추출 시도 (L1이 아닌 경우)
            if canon is None:
                level_match = re.search(r'##\s*l([123])', heading_lower)
                if level_match:
                    level = f"L{level_match.group(1)}"
                    canon = next((h for h in section_titles if h.startswith(f"## {level}") or h.startswith(f"##{level}")), None)
            
            # 상시 처리
            if canon is None and (re.search(r'상시|always|공통', heading_lower)):
                canon = next((h for h in section_titles if "상시" in h or "ALWAYS" in h), None)
            
            # 최종 실패 시 경고 (하지만 레벨 추출이 되면 해당 레벨 섹션으로 넣기)
            if canon is None:
                print(f"[WARN] split_into_sections: 헤딩 정규화 실패 - 원본='{heading_line}', 문단은 intro로 유지")
        
        # P1-1b: 빈 줄 기준 문단화 (문단 경계 보존)
        paragraphs = _paragraphize_preserve_blank(body_lines)
        
        # 헤딩 라인에 본문이 포함된 경우 처리 (안전장치)
        # "## L1: ... 첫째, ..." 형태에서 ":" 뒤의 본문 추출
        if not paragraphs and ":" in heading_line:
            colon_pos = heading_line.find(":")
            if colon_pos > 0:
                content_after_heading = heading_line[colon_pos + 1:].strip()
                # 본문 시작 토큰 확인
                body_start_pattern = re.compile(r'(첫째|둘째|셋째|[0-9]+[.)])', re.IGNORECASE)
                if body_start_pattern.search(content_after_heading):
                    # 본문 시작 토큰 이후의 내용만 추출
                    body_match = body_start_pattern.search(content_after_heading)
                    if body_match:
                        body_content = content_after_heading[body_match.start():].strip()
                        if len(body_content) > 20:
                            paragraphs.append(body_content)
        
        # 정규 헤딩에 문단 추가
        if canon and canon in structure["sections"]:
            structure["sections"][canon].extend(paragraphs)
        elif canon is None:
            # 헤딩 정규화 실패 시 문단은 intro로 유지
            structure["intro"].extend(paragraphs)
    
    # 🔧 최소 패치: intro 재배치는 플래그로 제어 (1차 구조 파이프라인에서만 활성화)
    if enable_intro_reroute:
        try:
            from .config.settings import GenerationSettings
            from .routing import _score_paragraph_for_heading
            settings = GenerationSettings()
            intro_text = "\n\n".join([l for l in structure.get("intro", []) if l.strip()]) if structure.get("intro") else ""
            intro_paras = split_paragraphs(intro_text) if intro_text else []
            if intro_paras:
                kept_intro = []
                for p in intro_paras:
                    scores = [(h, _score_paragraph_for_heading(p, h, settings)) for h in section_titles]
                    best_h, best_s = max(scores, key=lambda x: x[1])
                    if best_s > 0:
                        structure["sections"].setdefault(best_h, []).append(p)
                    else:
                        kept_intro.append(p)
                structure["intro"] = "\n\n".join(kept_intro) if kept_intro else []
        except Exception as e:
            # 에러 발생 시 무시 (선택적 기능)
            pass
    
    return structure


def extract_l2_section(text: str, section_titles: List[str] = None) -> tuple[Optional[str], str]:
    """
    텍스트에서 L2 헤딩과 섹션 본문을 추출 (공통 helper)
    
    Args:
        text: 검색할 텍스트
        section_titles: 섹션 제목 리스트 (None이면 패턴 기반 탐색)
    
    Returns:
        (l2_heading, l2_content) - 찾으면 (헤딩 문자열, 섹션 본문)
        (None, "") - 찾지 못하면
    """
    import re
    
    # L2 헤딩 패턴 찾기 (ensure_question_sentences와 동일한 패턴 사용)
    l2_patterns = [
        r'##\s*L2[^\n]*',  # ## L2로 시작하는 모든 헤딩
        r'##\s*L2[:\s][^\n]+',
        r'##\s*[^#]*강제집행[^#]*종류[^\n]+',
        r'##\s*[^#]*선택[^#]*기준[^\n]+',
    ]
    
    l2_heading = None
    for pattern in l2_patterns:
        match = re.search(pattern, text, re.MULTILINE)
        if match:
            l2_heading = match.group(0).strip()
            break
    
    if not l2_heading:
        return (None, "")
    
    # split_into_sections를 사용하여 섹션 추출
    if section_titles is None:
        # section_titles가 없으면 찾은 헤딩만 사용
        section_titles = [l2_heading]
    else:
        # section_titles가 있으면, l2_heading과 매칭되는 canonical 헤딩 찾기
        # l2_heading이 "## L2: 강제집행의 종류와 선택 기준" 같은 형태일 때
        # section_titles에 "## L2: 지급명령에 대한 이의신청 후 선택지(유지 vs 소송)" 같은 canonical 헤딩이 있을 수 있음
        # 라벨(L2)만 매칭하여 canonical 헤딩 사용
        l2_label_match = re.search(r'(L2)', l2_heading)
        if l2_label_match:
            for canon_heading in section_titles:
                if "L2" in canon_heading:
                    l2_heading = canon_heading  # canonical 헤딩으로 교체
                    break
    
    struct = split_into_sections(text, section_titles, enable_intro_reroute=False)
    l2_paragraphs = struct.get("sections", {}).get(l2_heading, [])
    
    # [DEBUG] extract_l2_section 결과
    print(f"[DEBUG extract_l2_section] l2_heading={l2_heading}, l2_paragraphs 개수={len(l2_paragraphs) if isinstance(l2_paragraphs, list) else 0}")
    
    # 문단 리스트를 문자열로 변환
    if isinstance(l2_paragraphs, list):
        l2_content = "\n\n".join(l2_paragraphs)
    else:
        l2_content = str(l2_paragraphs) if l2_paragraphs else ""
    
    return (l2_heading, l2_content)


def join_sections(
    structure: Dict[str, Any], 
    section_titles: List[str], 
    allow_empty: bool = True  # ⚠️ 헤딩 보존 불변식: 기본값 True
) -> str:
    """
    섹션들을 결합 (헤딩 보존 핵심)
    
    ⚠️ 중요: allow_empty=True가 기본값 (헤딩 보존 불변식)
    빈 섹션이어도 헤딩은 항상 보존
    
    P1: 헤딩 단위 블록 + 문단 경계(\n\n) 보존 불변조건
    - 헤딩 바로 다음에 첫 문단 (빈 줄 없음)
    - 문단들 사이에는 \n\n 보존
    - 빈 문단 필터링
    """
    parts: List[str] = []
    
    # intro 처리 (리스트 또는 문자열)
    intro = structure.get("intro", [])
    if isinstance(intro, str):
        intro = [intro] if intro.strip() else []
    intro_text = "\n\n".join([l for l in intro if l.strip()]).strip()
    if intro_text:
        parts.append(intro_text)

    sections = structure.get("sections", {})
    for heading in section_titles:
        paragraphs = sections.get(heading) or []
        
        # P1: 빈 문단 필터링 및 타입 검증 (단일 기준: valid_paragraphs)
        valid_paragraphs = []
        for para in paragraphs:
            if isinstance(para, str):
                p = para.strip()
                if p:
                    valid_paragraphs.append(p)
        
        if not valid_paragraphs:
            if allow_empty:
                parts.append(heading)
            continue
        
        # P1: 헤딩 단위 블록 구조 보존 (문단 경계 \n\n 보존)
        section_text = heading + "\n\n" + "\n\n".join(valid_paragraphs)
        parts.append(section_text)

    outro_paragraphs = structure.get("outro") or []
    if outro_paragraphs:
        outro_text = "\n\n".join(outro_paragraphs) if isinstance(outro_paragraphs, list) else outro_paragraphs
        if outro_text.strip():
            parts.append(outro_text.strip())

    # 섹션들 사이는 \n\n으로 구분
    text = "\n\n".join(parts).strip()

    end_marker = structure.get("end_marker")
    if end_marker:
        text = text.rstrip() + "\n\n" + end_marker
    return text


def normalize_headings(md: str, section_titles: Optional[List[str]] = None) -> str:
    """
    필요한 헤딩만 승격하고, 일반 ## 헤딩은 보존. 헤딩이 없으면 원본 반환
    
    개선: 헤딩 정규화 로직 강화 - 키워드 기반 느슨한 매칭 추가
    """
    import re
    import unicodedata
    from .config.settings import GenerationSettings
    
    settings = GenerationSettings()
    SECTION_LABEL_PATTERN = re.compile(settings.section_label_pattern)
    
    text = re.sub(r'\r\n?', '\n', md)

    def _promote(match: re.Match) -> str:
        label = match.group(1)
        tail = (match.group(2) or "").strip()

        if section_titles:
            for expected in section_titles:
                if expected.startswith(f"## {label}"):
                    return expected

        return f"## {label}: {tail}".rstrip()

    text = SECTION_LABEL_PATTERN.sub(_promote, text)

    if section_titles:
        # NFKC 정규화 (전각/반각 문자 통일)
        text_normalized = unicodedata.normalize("NFKC", text)
        text_normalized = re.sub(r'\s+', ' ', text_normalized)
        
        # 헤딩 존재 여부 확인 (개선: 키워드 기반 느슨한 매칭)
        found_headings = []
        for h in section_titles:
            h_normalized = unicodedata.normalize("NFKC", h)
            h_normalized = re.sub(r'\s+', ' ', h_normalized)
            
            # 1차: 정확 매칭
            if re.search(re.escape(h_normalized), text_normalized, re.IGNORECASE):
                found_headings.append(h)
                continue
            
            # 2차: 키워드 기반 느슨한 매칭 (핵심 키워드 2~3개 포함 여부)
            h_clean = h.replace("##", "").strip()
            words = [w for w in re.split(r"[#\s:·,()]+", h_clean) if len(w) >= 2]
            key_words = words[-3:] if len(words) >= 3 else words
            
            if key_words:
                all_found = all(re.search(re.escape(w), text_normalized, re.IGNORECASE) for w in key_words)
                if all_found:
                    found_headings.append(h)
                    continue
            
            # 3차: 원문 정확 매칭
            if h in text:
                found_headings.append(h)
        
        # 헤딩이 없으면 원본 반환 (다른 함수에서 처리)
        if not found_headings:
            return text
        
        # 헤딩 정규화 (발견된 헤딩을 정확한 형식으로 교체)
        lines = text.split('\n')
        normalized: List[str] = []
        heading_idx_map = {}  # 라벨(L1/L2/L3/상시) -> section_titles 인덱스 매핑
        
        # section_titles에서 라벨 추출 및 인덱스 매핑
        for i, h in enumerate(section_titles):
            h_clean = h.lstrip("#").strip()
            # L1, L2, L3, 상시 라벨 추출
            label_match = re.search(r'(L1|L2|L3|상시)', h_clean)
            if label_match:
                label = label_match.group(1)
                heading_idx_map[label] = i
        
        # [DEBUG] heading_idx_map 확인
        print(f"[DEBUG normalize_headings] heading_idx_map: {heading_idx_map}")
        print(f"[DEBUG normalize_headings] section_titles: {section_titles}")
        
        heading_found = {}  # 이미 찾은 헤딩 추적 (중복 방지)
        heading_replacements = []  # 교체 내역 추적
        
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('##'):
                # 라벨(L1/L2/L3/상시) 추출
                label_match = re.search(r'(L1|L2|L3|상시)', stripped)
                if label_match:
                    label = label_match.group(1)
                    if label in heading_idx_map and label not in heading_found:
                        # 해당 라벨의 canonical 헤딩으로 교체
                        expected = section_titles[heading_idx_map[label]]
                        normalized.append(expected)
                        heading_found[label] = True
                        heading_replacements.append(f"{stripped} -> {expected}")
                    else:
                        # 이미 찾은 헤딩이거나 매핑이 없으면 원본 유지
                        normalized.append(stripped)
                else:
                    # 라벨이 없으면 원본 유지
                    normalized.append(stripped)
            else:
                normalized.append(line)
        
        # [DEBUG] 교체 내역 출력
        if heading_replacements:
            print(f"[DEBUG normalize_headings] 헤딩 교체 내역 ({len(heading_replacements)}개):")
            for rep in heading_replacements:
                print(f"  - {rep}")
        else:
            print(f"[DEBUG normalize_headings] 헤딩 교체 없음 (heading_found: {heading_found})")

        text = '\n'.join(normalized)

    text = re.sub(r'(?<!\n)\s+(##\s+)', r'\n\1', text)
    text = re.sub(r'(?m)^(## .+)\n\1\b', r'\1', text)
    return text


def ensure_headings_exist(text: str, section_titles: List[str]) -> str:
    """
    헤딩이 없으면 강제로 삽입하고 내용을 재배치
    
    ⚠️ 헤딩 보존 핵심 함수
    """
    import re
    
    # 헤딩 존재 여부 확인 (더 유연한 검사)
    has_headings = False
    for h in section_titles:
        # ## 제거하고 핵심 키워드만 확인
        h_clean = h.lstrip("#").strip()
        # L1, L2, L3, 상시 같은 라벨이나 핵심 키워드 확인
        if "L1" in h_clean or "L2" in h_clean or "L3" in h_clean or "상시" in h_clean:
            # 라벨이 텍스트에 있는지 확인
            if re.search(rf'L1|L2|L3|상시', text, re.MULTILINE):
                # 실제 헤딩 형식 확인
                if re.search(rf'^##\s+.*{re.escape(h_clean[:10])}', text, re.MULTILINE):
                    has_headings = True
                    break
    
    if has_headings:
        return text
    
    # 헤딩이 없으면 강제로 삽입
    # 전체 텍스트를 문단으로 분리
    all_paragraphs = split_paragraphs(text)
    
    # 첫 문단은 인사말로 간주
    if not all_paragraphs:
        # 기본 인사말 (후처리 단계에서 주제 연관 인사말로 교체됨)
        intro_text = "안녕하세요. 법무법인 혜안입니다. (광고책임변호사: 신동호)."
        content_paragraphs = []
    else:
        intro_text = all_paragraphs[0]
        content_paragraphs = all_paragraphs[1:]
    
    # 중국어 문단 제거
    korean_pattern = re.compile(r'[가-힣]')
    content_paragraphs = [p for p in content_paragraphs if len(korean_pattern.findall(p)) > len(p) * 0.3]
    
    # 각 섹션에 최소 3문단씩 배정
    paras_per_section = max(3, len(content_paragraphs) // len(section_titles)) if content_paragraphs else 3
    
    # 섹션별로 문단 배정
    result_parts = [intro_text]
    
    for i, heading in enumerate(section_titles):
        start_idx = i * paras_per_section
        end_idx = min(start_idx + paras_per_section, len(content_paragraphs))
        section_paras = content_paragraphs[start_idx:end_idx]
        
        # 최소 3문단 보장
        if len(section_paras) < 3 and i < len(section_titles) - 1:
            # 다음 섹션에서 가져오기
            next_start = (i + 1) * paras_per_section
            if next_start < len(content_paragraphs):
                section_paras.extend(content_paragraphs[next_start:next_start + (3 - len(section_paras))])
        
        # 헤딩과 문단 결합
        result_parts.append(heading)
        result_parts.extend(section_paras)
        result_parts.append("")  # 빈 줄
    
    # 마무리 (남은 문단)
    remaining_start = len(section_titles) * paras_per_section
    if remaining_start < len(content_paragraphs):
        outro_paras = content_paragraphs[remaining_start:remaining_start + 2]  # 최대 2문단
        result_parts.extend(outro_paras)
    
    return "\n\n".join(result_parts)


def _remove_plain_headings(md: str, section_titles: Optional[List[str]]) -> str:
    """비공개: 플레인 헤딩(## 없는 헤딩) 제거"""
    if not section_titles:
        return md
 
    text = md
    for heading in section_titles:
        plain = heading.lstrip('#').strip()
        pattern = rf'(?m)^\s*{re.escape(plain)}\s*$'
        text = re.sub(pattern, '', text)
    return text


def _strip_inline_headings(md: str) -> str:
    """비공개: 인라인 헤딩 제거 (독립된 헤딩 라인은 보존)"""
    lines = md.split('\n')
    result_lines = []
    for line in lines:
        stripped = line.strip()
        # 독립된 헤딩 라인은 보존
        if stripped.startswith('##') and not re.search(r'[^\s]##', line):
            result_lines.append(line)
        else:
            # 문단 내부의 ## 제거
            cleaned = re.sub(r'(?<=\S)\s+##\s+[^\n]+', ' ', line)
            result_lines.append(cleaned)
    text = '\n'.join(result_lines)
    return re.sub(r'\n{3,}', '\n\n', text)


def debug_section_stats(label: str, text: str, section_titles: List[str]) -> None:
    """디버그 통계 출력 (환경변수로 제어 가능)"""
    import os
    # DEBUG_VERBOSE 환경변수가 설정되어 있지 않으면 출력하지 않음
    if not os.getenv("DEBUG_VERBOSE", "").lower() in ("1", "true", "yes"):
        return
    
    try:
        structure = split_into_sections(text, section_titles)
        parts = []
        for heading in section_titles:
            paras = structure["sections"].get(heading) or []
            snippet = paras[0][:60].replace('\n', ' ') if paras else ""
            parts.append(f"{heading}:{len(paras)}:{snippet}")
        print(f"[DEBUG] {label} -> len={len(text)}")
        for part in parts:
            print(f"        {part}")
    except Exception as debug_err:
        print(f"[DEBUG] {label} -> error: {debug_err}")

