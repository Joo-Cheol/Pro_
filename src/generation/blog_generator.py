"""
Blog Generator Module

조립자(orchestrator) - 로직 위임

✅ 신규 파이프라인 엔트리 포인트:
이 모듈은 개선된 가드 로직을 모두 포함합니다:
- 체크리스트 감지 개선 (첫째/둘째 패턴, 줄바꿈 강제) ✅
- sources_unique 계산 개선 (다양한 evidence 구조 지원) ✅
- 길이 트리밍 후 구조 재검증 ✅

공개 API:
- generate_blog_post(
    topic: str,
    title: str,
    settings: GenerationSettings,
    persist_dir: str = "data/chroma",
    collection_name: str = "preprocessed_chunks",
    k: int = 60,
    max_results: int = 10,
    step: int = 0
) -> Dict[str, Any]

역할:
- 조립자(orchestrator)만 담당
- 생성 호출 → 정제 → 섹션화 → 보강 → 길이 조정 → 결합 → 검증
- 내부 로직은 모두 하위 모듈로 위임

⚠️ 레거시 경로와의 차이:
- scripts/generate_blog.py::generate_blog_post() (레거시)는 이 개선 사항을 사용하지 않음
- scripts/generate_with_retry.py도 레거시 경로 사용 (마이그레이션 예정)
"""
import os
import re
from typing import Dict, Any, Set, List
from datetime import datetime

try:
    # LangChain 0.2.9+ recommends langchain-chroma package
    from langchain_chroma import Chroma  # type: ignore
except ImportError:  # pragma: no cover - fallback for older environments
    from langchain_community.vectorstores import Chroma  # type: ignore
from langchain_core.documents import Document

from src.rag.embedding_wrapper import create_e5_embeddings
from src.rag.retriever import (
    retrieve_with_coverage,
    rerank_with_novelty,
    enforce_coverage
)
from src.generation.prompt_builder import build_professional_guide_prompt
from src.core.factory import create_llm
from src.core.router import select_model
from src.generation.validator_professional import (
    validate_professional_guide,
    find_short_sections,
)
from src.generation.section_templates import resolve_sections
from src.generation.section_repair import regenerate_section
from src.utils.versioning import get_version_info, generate_run_id, get_model_version
from src.generation.utils.log_capture import capture_generation_logs

from .config.settings import GenerationSettings
from .section_parser import (
    split_into_sections,
    join_sections,
    ensure_headings_exist,
    normalize_headings,
    debug_section_stats,
    _remove_plain_headings,
    _strip_inline_headings,
)
from .debug_dump import dump_text, dump_section_counts, _generate_run_id
from .text_cleaner import (
    extract_numbers,
    scrub_ads,
    move_hotline_to_end,
    dedupe_hotline,
    fix_incomplete_sentences,
)
from .deduplicator import remove_duplicate_paragraphs
from .postprocessor import (
    add_connectives,
    ensure_l2_guard,
    ensure_min_section_paragraphs,
    validate_and_purify_sections,
    ensure_min_section_paragraphs_struct,
    enforce_l2_nodup_sentence_level,
    diversify_sentence_types,
    apply_intro_policy,
    clean_section_leads,
    normalize_korean_spacing,
    enhance_greeting_with_topic,
    ensure_l1_section_exists,
    expand_content_if_short,
    split_long_paragraphs,
    remove_near_duplicate_sentences,
    add_marketing_strength_block,
    add_cta_block,
    ensure_single_cta_block,
    split_text_by_cta_marker,
    check_section_keyword_coverage,
    optimize_l2_section,
    enhance_conversational_tone_minimal,
    ensure_case_section_exists,
    ensure_structural_checklist,
    trim_text_to_length,
    ensure_numbered_procedure,
    ensure_numeric_expressions,
    ensure_numeric_case_details,
    ensure_conclusion_paragraph,
    ensure_l1_section_simple,
    ensure_logic_connectives,
    ensure_question_sentences,
    apply_numeric_policy,
    extract_numbers_from_evidence,
    extract_new_numbers_from_errors,
    remove_duplicate_brand_intro,
    dedupe_l2_sentences_globally,
)
from .postprocess.normalization import normalize_paragraph_separators, strip_numbered_list_markers


def _trim_sections_with_lock(text: str, settings: GenerationSettings, target_chars: int) -> str:
    struct = split_into_sections(text, settings.canon_headings)
    sections = struct.get("sections", {})
    order = list(reversed(settings.canon_headings))

    def current_length() -> int:
        return len(join_sections(struct, settings.canon_headings, allow_empty=True))

    while current_length() > target_chars:
        trimmed = False
        for heading in order:
            paras = sections.get(heading, [])
            min_keep = settings.min_paragraphs_per_section if _is_guarded_heading(heading) else 1
            if len(paras) <= min_keep:
                continue
            paras.pop()
            sections[heading] = paras
            trimmed = True
            break
        if not trimmed:
            break

    return join_sections(struct, settings.canon_headings, allow_empty=True)
from .postprocess.structure import (
    ensure_min_paragraphs_on_text,
    ensure_l2_guard_on_text,
    enforce_outline_templates,
)
from .routing import reroute_misplaced_paragraphs, rebalance_if_empty
from .blog_generator_fast import generate_blog_post_fast


def _is_guarded_heading(heading: str) -> bool:
    guard_tokens = ("L1", "L2", "L3", "상시", "ALWAYS")
    return any(token in heading for token in guard_tokens)


def _log_guarded_struct(label: str, struct: Dict[str, Any], section_titles: List[str]) -> None:
    sections = struct.get("sections", {}) if isinstance(struct, dict) else {}
    entries: List[str] = []
    for heading in section_titles:
        if _is_guarded_heading(heading):
            entries.append(f"{heading}={len(sections.get(heading) or [])}")
    if entries:
        print(f"[STRUCT] {label}: " + ", ".join(entries))


def _log_section_breakdown(label: str, struct: Dict[str, Any], section_titles: List[str]) -> None:
    """
    섹션별 문단 수를 구조적으로 로깅 (실전 검증용)
    
    모든 섹션(L1/L2/L3/상시)과 intro의 문단 수를 한 줄로 출력
    """
    sections = struct.get("sections", {}) if isinstance(struct, dict) else {}
    counts = {}
    for heading in section_titles:
        counts[heading] = len(sections.get(heading, []))
    
    intro = struct.get("intro", [])
    intro_count = len(intro) if isinstance(intro, list) else (1 if intro else 0)
    
    log_msg = f"[STRUCT] {label}: "
    log_msg += ", ".join([f"{h}={counts[h]}" for h in section_titles])
    log_msg += f", intro={intro_count}"
    print(log_msg)


def _log_guarded_text(label: str, text: str, section_titles: List[str]) -> None:
    struct = split_into_sections(text, section_titles, enable_intro_reroute=False)
    _log_guarded_struct(label, struct, section_titles)



def _collect_stage_snapshot(
    text: str, 
    stage: str, 
    section_titles: List[str],
    debug_snippets: bool = False
) -> Dict[str, Any]:
    """
    Stage metrics snapshot collection using robust section splitting.
    
    P1-2: intro/outro 문단 수, raw_has_L1_heading, L1 snippet 추가
    """
    import re
    import hashlib
    from .section_parser import split_into_sections
    
    # Use split_into_sections which uses _paragraphize_preserve_blank
    struct = split_into_sections(text, section_titles)
    
    section_counts = {}
    headings_present = {}
    
    # (A) intro/outro 문단 수 카운트
    intro_paras = struct.get("intro", [])
    outro_paras = struct.get("outro", [])
    if isinstance(intro_paras, str):
        intro_paras = [intro_paras] if intro_paras.strip() else []
    if isinstance(outro_paras, str):
        outro_paras = [outro_paras] if outro_paras.strip() else []
    
    intro_count = len([p for p in intro_paras if isinstance(p, str) and p.strip()])
    outro_count = len([p for p in outro_paras if isinstance(p, str) and p.strip()])
    section_counts["intro_paragraphs"] = intro_count
    section_counts["outro_paragraphs"] = outro_count
    
    # (B) raw_has_L1_heading: regex로 L1 헤딩 존재 확인
    raw_has_l1_heading = bool(re.search(r'^\s*##\s*L1\s*:', text, flags=re.MULTILINE))
    
    # canonical 헤딩 문자열이 실제로 존재하는지 체크
    l1_canon_heading = next((h for h in section_titles if "L1" in h), None)
    raw_has_l1_heading_canon = False
    if l1_canon_heading:
        raw_has_l1_heading_canon = l1_canon_heading in text
    
    for heading in section_titles:
        canonical_key = None
        if "L1" in heading: canonical_key = "L1"
        elif "L2" in heading: canonical_key = "L2"
        elif "L3" in heading: canonical_key = "L3"
        elif "상시" in heading: canonical_key = "ALWAYS"
        
        paras = struct.get("sections", {}).get(heading, [])
        count = len(paras)
        
        if canonical_key:
            section_counts[f"{canonical_key}_paragraphs"] = count
            headings_present[f"has_{canonical_key}"] = count > 0
    
    # total_paragraphs_all 계산
    total_paragraphs_all = (
        intro_count +
        section_counts.get("L1_paragraphs", 0) +
        section_counts.get("L2_paragraphs", 0) +
        section_counts.get("L3_paragraphs", 0) +
        section_counts.get("ALWAYS_paragraphs", 0) +
        outro_count
    )
    section_counts["total_paragraphs_all"] = total_paragraphs_all
    
    # (C) L1 snippet (디버그 전용)
    l1_snippet = None
    l1_snippet_hash = None
    if debug_snippets:
        # L1 헤딩 라인부터 다음 헤딩 직전까지 300~500자 추출
        l1_match = re.search(r'^\s*(##\s*L1\s*:.*?)(?=^\s*##|\Z)', text, flags=re.MULTILINE | re.DOTALL)
        if l1_match:
            snippet = l1_match.group(1)
            # 500자로 제한
            l1_snippet = snippet[:500] if len(snippet) > 500 else snippet
            l1_snippet_hash = hashlib.sha1(l1_snippet.encode('utf-8')).hexdigest()[:8]
    
    return {
        "stage": stage,
        "total_len": len(text),
        "section_counts": section_counts,
        "headings_present": headings_present,
        "raw_has_L1_heading": raw_has_l1_heading,
        "raw_has_L1_heading_canon": raw_has_l1_heading_canon,
        "l1_snippet": l1_snippet,
        "l1_snippet_hash": l1_snippet_hash,
        "trimmed_chars": None,
        "rollback_triggered": None
    }


def generate_blog_post(
    topic: str,
    title: str,
    settings: GenerationSettings,
    persist_dir: str = "data/chroma",
    collection_name: str = "preprocessed_chunks",
    k: int = 60,
    max_results: int = 10,
    step: int = 0,
    debug_snippets: bool = False
) -> Dict[str, Any]:
    """
    Wrapper that captures logs and dispatches to the appropriate pipeline.
    """
    def _run() -> Dict[str, Any]:
        if settings.speed_mode == "fast":
            return generate_blog_post_fast(
                topic=topic,
                title=title,
                settings=settings,
                persist_dir=persist_dir,
                collection_name=collection_name,
            )
        return _generate_blog_post_quality(
            topic=topic,
            title=title,
            settings=settings,
            persist_dir=persist_dir,
            collection_name=collection_name,
            k=k,
            max_results=max_results,
            step=step,
            debug_snippets=debug_snippets,
        )

    with capture_generation_logs() as buffer:
        result = _run()

    # ensure logs are attached even if downstream already set them
    logs = buffer.getvalue()
    if isinstance(result, dict):
        result["logs"] = logs
    return result


def _generate_blog_post_quality(
    topic: str,
    title: str,
    settings: GenerationSettings,
    persist_dir: str = "data/chroma",
    collection_name: str = "preprocessed_chunks",
    k: int = 60,
    max_results: int = 10,
    step: int = 0,
    debug_snippets: bool = False
) -> Dict[str, Any]:
    """
    블로그 글 생성 (QUALITY 모드)
    """
    print(f"[블로그 생성]")
    print(f"주제: {topic}")
    print(f"제목: {title}")
    print("=" * 60)
    
    # 0. 동적 섹션 결정
    section_titles = resolve_sections(f"{topic} {title}")
    
    # [DEBUG] resolve_sections 결과 확인
    print(f"[DEBUG resolve_sections] topic={topic}, title={title}")
    print(f"[DEBUG resolve_sections] 반환된 section_titles ({len(section_titles)}개):")
    for i, sec in enumerate(section_titles):
        print(f"  [{i}] {sec}")
    
    if hasattr(settings, "model_copy"):
        settings = settings.model_copy()
    settings.canon_headings = section_titles
    print(f"섹션: {len(section_titles)}개")
    for sec in section_titles:
        print(f"  - {sec}")
    
    # 연결어 상태 초기화
    connective_state = {"index": 0}
    pipeline_state = {"repair_mode": False}
    stage_metrics = []  # Initialize stage metrics
    
    # 디버그 구조 덤프용 run_id 생성
    run_id = None
    if settings.debug_structure:
        run_id = _generate_run_id(seed=step, topic=topic)
        print(f"[DEBUG] 구조 덤프 활성화: run_id={run_id}")
    
    # 1. 임베딩 및 벡터 스토어 로드
    embed_model = os.getenv("EMBED_MODEL", "intfloat/multilingual-e5-large")
    embed_device = os.getenv("EMBED_DEVICE", "cuda")
    
    embeddings = create_e5_embeddings(model_name=embed_model, device=embed_device)
    
    vectorstore = Chroma(
        persist_directory=persist_dir,
        collection_name=collection_name,
        embedding_function=embeddings
    )
    
    print(f"ChromaDB 로드 완료")
    
    # 2. 2-스테이지 RAG 검색 (Coverage 보장)
    print(f"\n[RAG 검색]")
    print(f"검색 쿼리: {title}")
    print(f"초기 검색 개수: {k}개 (넓게)")
    
    # 재시도 단계에 따라 min_by_type 조정
    if step == 0:
        min_by_type = {"procedure": 3, "body": 3, "case": 1}
    elif step == 1:
        min_by_type = {"procedure": 3, "body": 4, "case": 1}
    elif step == 2:
        min_by_type = {"procedure": 4, "body": 3, "case": 1}
    else:
        min_by_type = {"procedure": 3, "body": 3, "case": 1}
    
    merged_results = retrieve_with_coverage(
        vectorstore,
        title,
        k_base=k,
        min_by_type=min_by_type,
        min_domains=2
    )
    
    print(f"2-스테이지 검색 결과: {len(merged_results)}개")
    
    # 후보를 Dict 형태로 변환
    candidates = []
    for doc, distance in merged_results:
        metadata = doc.metadata
        semantic_score = 1.0 - distance
        
        candidates.append({
            "chunk": doc,
            "score": semantic_score,
            "metadata": metadata,
            "domain": metadata.get("domain", "other"),
            "chunk_type": metadata.get("chunk_type", "body")
        })
    
    # 개선: 도메인 필터 강화 - debt-collection과 enforcement 우선, construction-supply-service 제외
    preferred_domains = {"debt-collection", "enforcement"}
    excluded_domains = {"construction-supply-service"}  # 혼입 방지
    
    # 1차: 선호 도메인 우선 선택
    preferred_candidates = [
        item for item in candidates 
        if item.get("domain") in preferred_domains 
        and item.get("domain") not in excluded_domains
    ]
    preferred_domain_count = {item.get("domain") for item in preferred_candidates}
    
    # 2차: 제외 도메인 필터링
    filtered_candidates = [
        item for item in candidates 
        if item.get("domain") not in excluded_domains
    ]
    
    # 선호 도메인이 충분하면 선호 도메인 우선, 아니면 필터링된 전체 풀 사용
    if len(preferred_candidates) >= 4 or len(preferred_domain_count) >= 2:
        candidate_pool = preferred_candidates + [
            item for item in filtered_candidates 
            if item.get("domain") not in preferred_domains
        ][:max_results]
    else:
        # 선호 도메인이 부족하면 필터링된 전체 풀 사용
        candidate_pool = filtered_candidates[:max_results * 2]  # 여유있게 선택
    
    # 3. 재랭킹
    print(f"\n[재랭킹]")
    print(f"최종 증거 개수: {max_results}개")
    
    reranked = rerank_with_novelty(
        candidate_pool,
        max_results=max_results,
        max_per_article=2,
        min_domains=2
    )
    
    # 4. Coverage 하드 제약 강제
    print(f"\n[Coverage 하드 제약 강제]")
    
    final_picked = enforce_coverage(
        reranked,
        pool=candidate_pool,
        min_by_type=min_by_type,
        article_cap=2,
        min_domains=2,
        max_results=max_results,
        type_caps={"case": 2, "faq": 2}
    )
    
    reranked = final_picked
    print(f"최종 결과: {len(reranked)}개")
    
    # 재랭킹 결과 요약
    article_ids = set()
    domains = set()
    chunk_types = {}
    
    for item in reranked:
        metadata = item.get("metadata", {})
        article_id = metadata.get("article_id", "")
        domain = metadata.get("domain", "")
        chunk_type = metadata.get("chunk_type", "unknown")
        
        article_ids.add(article_id)
        domains.add(domain)
        chunk_types[chunk_type] = chunk_types.get(chunk_type, 0) + 1
    
    print(f"\n[결과 요약]")
    print(f"  고유 article_id: {len(article_ids)}개")
    print(f"  고유 도메인: {len(domains)}개 ({', '.join(sorted(domains))})")
    print(f"  chunk_type 분포: {dict(chunk_types)}")
    
    # 5. 증거 구성
    print(f"\n[증거 구성]")
    evidence = []
    for i, item in enumerate(reranked[:max_results], 1):
        doc = item.get("chunk")
        metadata = item.get("metadata", {})
        
        if doc:
            text = doc.page_content[:900]
        else:
            text = item.get("text", "")[:900]
        
        evidence.append({
            "chunk_id": f"evidence_{i}",
            "article_id": metadata.get("article_id", ""),
            "chunk_type": metadata.get("chunk_type", "body"),
            "domain": metadata.get("domain", "other"),
            "date": metadata.get("date", "N/A"),
            "source_url": metadata.get("source_url", "N/A"),
            "text": text
        })
    
    print(f"  증거 구성 완료: {len(evidence)}개")
    
    evidence_numbers = extract_numbers_from_evidence(evidence)

    # 증거 스냅샷 저장
    evidence_snapshot = {
        "run_id": generate_run_id(),
        "topic": topic,
        "title": title,
        "evidence_count": len(evidence),
        "evidence": evidence,
        "timestamp": datetime.now().isoformat()
    }
    
    # 6. 프롬프트 빌드
    print(f"\n[프롬프트 빌드]")
    
    # 허용 숫자 추출
    allowed_numbers: Set[str] = set()
    for ev in evidence:
        allowed_numbers |= extract_numbers(ev.get("text", ""))
    allowed_numbers.update({"1800", "9263", "1900", "2300"})

    # 증거를 Dict 형태로 변환
    evidence_for_prompt = []
    for item in reranked:
        doc = item.get("chunk")
        metadata = item.get("metadata", {})
        
        if doc:
            evidence_for_prompt.append({
                "chunk": doc,
                "metadata": metadata,
                "text": doc.page_content[:900] if hasattr(doc, "page_content") else "",
                "article_id": metadata.get("article_id", ""),
                "chunk_type": metadata.get("chunk_type", "body"),
                "domain": metadata.get("domain", "other")
            })
        else:
            text = item.get("text", "")[:900]
            doc = Document(
                page_content=text,
                metadata=metadata
            )
            evidence_for_prompt.append({
                "chunk": doc,
                "metadata": metadata,
                "text": text,
                "article_id": metadata.get("article_id", ""),
                "chunk_type": metadata.get("chunk_type", "body"),
                "domain": metadata.get("domain", "other")
            })
    
    # 섹션 스캐폴드 생성
    scaffold = "\n\n".join([f"{h}\n\n(초안 문단을 여기에 작성하세요)" for h in section_titles])
    
    prompt_data = build_professional_guide_prompt(
        topic,
        title,
        evidence_for_prompt,
        allowed_numbers=allowed_numbers,
        section_titles=section_titles,
        section_role_hints=settings.section_role_hints,
        scaffold_md=scaffold,
    )
    
    # 7. LLM 생성
    print(f"\n[생성]")
    
    # 모델 선택
    if step == 3:
        try:
            import ollama
            client = ollama.Client(host=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"))
            models = [m["name"] for m in client.list()["models"]]
            if "llama3.1:8b-instruct-q5_K_M" in models or any("llama3.1" in m and "8b" in m for m in models):
                model_name = "ollama:llama3.1:8b-instruct-q5_K_M"
            else:
                print(f"  [WARN] llama3.1:8b-instruct-q5_K_M 모델이 없습니다. 기본 모델을 사용합니다.")
                model_name = select_model(round_num=1, deficits=[])
        except Exception:
            print(f"  [WARN] 모델 확인 실패. 기본 모델을 사용합니다.")
            model_name = select_model(round_num=1, deficits=[])
    else:
        model_name = select_model(round_num=1, deficits=[])
    model_version = get_model_version(model_name)
    print(f"모델: {model_name}")
    print(f"모델 버전: {model_version}")
    
    llm = create_llm(model_name)
    
    # 프롬프트 구성
    messages = [
        {"role": "system", "content": prompt_data["system"].strip()},
        {"role": "user", "content": prompt_data["user"].strip()}
    ]
    response = llm.invoke(messages)
    
    # 응답 추출
    if hasattr(response, "content"):
        draft_text = response.content
    elif hasattr(response, "text"):
        draft_text = response.text
    else:
        draft_text = str(response)

    # [START] 마커 제거
    if draft_text.startswith("[START]"):
        draft_text = draft_text.replace("[START]", "", 1).strip()
    
    generated_text = draft_text.strip()
    stage_metrics.append(_collect_stage_snapshot(generated_text, "S0", settings.canon_headings, debug_snippets=debug_snippets))
    print(f"[DEBUG] S0 collected. Len: {len(stage_metrics)}")
    debug_section_stats("after_raw", generated_text, settings.canon_headings)
    
    # 디버그 구조 덤프: after_llm_raw
    if settings.debug_structure and run_id:
        dump_text("after_llm_raw", generated_text, run_id)
        dump_section_counts("after_llm_raw", generated_text, settings.canon_headings, run_id)
    
    # 중국어 제거
    korean_pattern = re.compile(r'[가-힣]')
    lines = generated_text.split('\n')
    filtered_lines = []
    for line in lines:
        if line.strip().startswith('##'):
            filtered_lines.append(line)
        elif len(korean_pattern.findall(line)) > len(line) * 0.3:
            filtered_lines.append(line)
    generated_text = '\n'.join(filtered_lines)
    
    # 헤딩이 없으면 강제로 삽입 (정규 헤딩 사용)
    generated_text = ensure_headings_exist(generated_text, settings.canon_headings)
    debug_section_stats("after_ensure_headings", generated_text, settings.canon_headings)
    
    generated_text = _remove_plain_headings(generated_text, settings.canon_headings)
    
    # [DEBUG] normalize_headings 호출 전
    print(f"[DEBUG pre] func=normalize_headings, len={len(generated_text)}, section_titles={settings.canon_headings}")
    sample_before = generated_text[:300] if len(generated_text) > 300 else generated_text
    print(f"[DEBUG pre] sample: {sample_before}")
    
    generated_text = normalize_headings(generated_text, settings.canon_headings)
    
    # [DEBUG] normalize_headings 호출 후
    print(f"[DEBUG post] func=normalize_headings, len={len(generated_text)}")
    sample_after = generated_text[:300] if len(generated_text) > 300 else generated_text
    print(f"[DEBUG post] sample: {sample_after}")
    
    # 헤딩이 여전히 없으면 다시 강제 삽입
    has_headings = any(re.search(rf'^##\s+.*{re.escape(h.lstrip("#").strip()[:10])}', generated_text, re.MULTILINE) for h in settings.canon_headings)
    if not has_headings:
        generated_text = ensure_headings_exist(generated_text, settings.canon_headings)
    
    generated_text = join_sections(
        split_into_sections(generated_text, settings.canon_headings),  # 정규 헤딩 사용
        settings.canon_headings,  # 정규 헤딩 사용
        allow_empty=True,
    )
    generated_text = _strip_inline_headings(generated_text)
    debug_section_stats("after_norm1", generated_text, settings.canon_headings)
    
    # _strip_branding_opening은 현재 사용하지 않음 (필요시 추가)
    
    pipeline_state["repair_mode"] = True
    # 구조 기반 최소 문단 보장 (LLM 재생성 방식 - 기존 유지)
    generated_text, _ = ensure_min_section_paragraphs(
        generated_text,
        settings.canon_headings,  # 정규 헤딩 사용
        topic,
        title,
        evidence_for_prompt,
        llm,
        min_paragraphs=3,
    )
    debug_section_stats("after_ensure1", generated_text, settings.canon_headings)
    generated_text = fix_incomplete_sentences(generated_text)
    pipeline_state["repair_mode"] = False
    debug_section_stats("after_expand1", generated_text, settings.canon_headings)
    generated_text = scrub_ads(generated_text, settings.ad_terms)
    debug_section_stats("after_filters", generated_text, settings.canon_headings)
    generated_text = join_sections(
        split_into_sections(generated_text, settings.canon_headings),  # 정규 헤딩 사용
        settings.canon_headings,  # 정규 헤딩 사용
        allow_empty=True,
    )
    generated_text = _strip_inline_headings(generated_text)
    stage_metrics.append(_collect_stage_snapshot(generated_text, "S1", settings.canon_headings, debug_snippets=debug_snippets))
    print(f"[DEBUG] S1 collected. Len: {len(stage_metrics)}")
    debug_section_stats("after_norm2", generated_text, settings.canon_headings)
    generated_text = fix_incomplete_sentences(generated_text)
    pipeline_state["repair_mode"] = False

    generated_text = add_connectives(generated_text, settings.connective_sequence, connective_state)
    generated_text = fix_incomplete_sentences(generated_text)
    debug_section_stats("after_ensure2", generated_text, settings.canon_headings)

    # 중복 문단 제거 (섹션 최소 문단 수 보존)
    generated_text = remove_duplicate_paragraphs(
        generated_text,
        settings.canon_headings,  # 정규 헤딩 사용
        ngram_size=settings.dedupe_ngram_size,
        sim_threshold=settings.dedupe_sim_threshold,
        min_paragraphs_per_section=settings.min_paragraphs_per_section,
    )
    debug_section_stats("after_dedup", generated_text, settings.canon_headings)
    
    # 디버그 구조 덤프: after_post_dedupe_before_lift (승격 적용 전)
    if settings.debug_structure and run_id:
        dump_text("after_post_dedupe_before_lift", generated_text, run_id)
        dump_section_counts("after_post_dedupe_before_lift", generated_text, settings.canon_headings, run_id)
    
    # Patch 2: 인라인 헤딩 승격 재적용 (join 로직에서 생긴 인라인 헤딩 정리)
    from .section_parser import lift_inline_section_headings
    generated_text = lift_inline_section_headings(generated_text)
    
    # 디버그 구조 덤프: after_post_dedupe_after_lift (승격 적용 후)
    if settings.debug_structure and run_id:
        dump_text("after_post_dedupe_after_lift", generated_text, run_id)
        dump_section_counts("after_post_dedupe_after_lift", generated_text, settings.canon_headings, run_id)
    
    # ⚠️ 구조 기반 파이프라인 시작 (텍스트 직접 수정 금지)
    # 1. 텍스트 → 구조 (intro 재배치 활성화)
    struct = split_into_sections(generated_text, settings.canon_headings, enable_intro_reroute=True)
    _log_guarded_struct("after_split", struct, settings.canon_headings)
    debug_section_stats("after_split", join_sections(struct, settings.canon_headings, allow_empty=True), settings.canon_headings)
    
    # 디버그 구조 덤프: after_split
    if settings.debug_structure and run_id:
        split_text = join_sections(struct, settings.canon_headings, allow_empty=True)
        dump_text("after_split", split_text, run_id)
        dump_section_counts("after_split", split_text, settings.canon_headings, run_id)
    
    # 2. 양방향 키워드 라우팅 (모든 섹션 간 재배치)
    struct = reroute_misplaced_paragraphs(struct, settings.canon_headings)
    _log_guarded_struct("after_reroute", struct, settings.canon_headings)
    debug_section_stats("after_routing", join_sections(struct, settings.canon_headings, allow_empty=True), settings.canon_headings)
    
    # 3. 빈 섹션 리밸런스 (L1이 비면 다른 섹션에서 L1 키워드 높은 문단 가져오기)
    struct = rebalance_if_empty(struct, settings.canon_headings, min_seed_per_section=1)
    _log_guarded_struct("after_rebalance", struct, settings.canon_headings)
    debug_section_stats("after_rebalance", join_sections(struct, settings.canon_headings, allow_empty=True), settings.canon_headings)
    
    # 3.5. 라우팅 후 혼입 검증 및 정화 (P0-3)
    struct, moved_count = validate_and_purify_sections(struct, settings.canon_headings, settings)
    if moved_count > 0:
        print(f"  [INFO] 혼입 문단 {moved_count}개 재배치 완료")
    _log_guarded_struct("after_purify", struct, settings.canon_headings)
    _log_section_breakdown("after_purify", struct, settings.canon_headings)
    debug_section_stats("after_purify", join_sections(struct, settings.canon_headings, allow_empty=True), settings.canon_headings)
    
    # 디버그 구조 덤프: after_purify
    if settings.debug_structure and run_id:
        purified_text = join_sections(struct, settings.canon_headings, allow_empty=True)
        dump_text("after_purify", purified_text, run_id)
        dump_section_counts("after_purify", purified_text, settings.canon_headings, run_id)
    
    # 4. L2 가드 삽입 (구조에서만)
    struct = ensure_l2_guard(struct, settings.canon_headings, settings.l2_branching_phrase)
    debug_section_stats("after_l2_guard", join_sections(struct, settings.canon_headings, allow_empty=True), settings.canon_headings)
    
    # 5. 최소 문단 수 보장 (구조에서만 - 시드 합성 + 청킹 기반)
    struct = ensure_min_section_paragraphs_struct(
        struct,
        settings.canon_headings,
        min_paragraphs=settings.min_paragraphs_per_section,
        target_chars=480,
        llm=llm,  # 시드 합성용 (향후 구현)
        evidence=evidence_for_prompt  # 시드 합성용 (향후 구현)
    )
    _log_guarded_struct("after_min_struct", struct, settings.canon_headings)
    struct = enforce_outline_templates(
        struct,
        settings.canon_headings,
        settings=settings,
        min_paragraphs=settings.min_paragraphs_per_section,
    )
    _log_guarded_struct("after_outline_struct", struct, settings.canon_headings)
    debug_section_stats("after_min_paragraphs", join_sections(struct, settings.canon_headings, allow_empty=True), settings.canon_headings)
    
    # 인트로 처리 정책 적용
    struct = apply_intro_policy(struct, settings.intro_policy)
    _log_guarded_struct("after_intro_policy", struct, settings.canon_headings)

    # 6. 구조 → 텍스트
    generated_text = join_sections(struct, settings.canon_headings, allow_empty=True)
    generated_text = _strip_inline_headings(generated_text)
    _log_guarded_text("after_join_struct", generated_text, settings.canon_headings)
    _log_section_breakdown("after_join_struct", split_into_sections(generated_text, settings.canon_headings, enable_intro_reroute=False), settings.canon_headings)
    debug_section_stats("after_join", generated_text, settings.canon_headings)
    
    # 디버그 구조 덤프: after_join
    if settings.debug_structure and run_id:
        dump_text("after_join", generated_text, run_id)
        dump_section_counts("after_join", generated_text, settings.canon_headings, run_id)
    
    # P0: L2 전용 중복 정리 & 문장 유형 믹스 보정
    generated_text = enforce_l2_nodup_sentence_level(generated_text, settings.canon_headings)
    generated_text = diversify_sentence_types(generated_text, settings.canon_headings, required_kinds=3)
    if settings.speed_mode == "fast":
        generated_text = clean_section_leads(
            generated_text,
            settings.canon_headings,
            settings.connective_starters,
            mode="all_with_head_protect",
        )
    generated_text = strip_numbered_list_markers(generated_text)
    generated_text = ensure_min_paragraphs_on_text(
        generated_text,
        settings.canon_headings,
        settings.min_paragraphs_per_section,
        settings=settings,
    )
    _log_guarded_text("after_text_min", generated_text, settings.canon_headings)
    _log_section_breakdown("after_text_min", split_into_sections(generated_text, settings.canon_headings, enable_intro_reroute=False), settings.canon_headings)
    generated_text = ensure_l2_guard_on_text(generated_text, settings.canon_headings)
    generated_text = normalize_korean_spacing(generated_text, preserve_paragraphs=True)

    # 길이 조정 (필요시)
    if len(generated_text) > settings.max_length:
        print(f"[WARN] 구조 우선 모드: post-structure 길이 {len(generated_text)}자 유지 (max {settings.max_length})")

    if "[END]" not in generated_text:
        generated_text = generated_text.rstrip() + "\n\n[END]"
        print(f"  [WARN] [END] 마커가 없어 자동 추가했습니다.")

    # 전화번호를 마무리로 이동
    generated_text = move_hotline_to_end(generated_text, settings.exempt_hotlines)
    generated_text = dedupe_hotline(generated_text)
    
    # L1 섹션이 없으면 자동 추가 (개선: LLM으로 내용 생성)
    generated_text = ensure_l1_section_exists(
        generated_text, 
        settings.canon_headings, 
        settings,
        topic=topic,
        title=title,
        evidence=evidence_for_prompt,
        llm=llm
    )
    
    # SEO 키워드 삽입 (개선: 메인 키워드 우선 삽입)
    try:
        from .seo_keyword_injector import SeoKeywordInjector
        seo_injector = SeoKeywordInjector(mode=settings.speed_mode)
        generated_text = seo_injector.inject_keywords(
            generated_text,
            topic,
            title,
            max_main_keywords=None,  # 자동 계산 (80% 반영률 목표)
            max_lsi_keywords=3,
            prevent_duplicates=True,
            use_fallback=True
        )
        # 키워드 커버리지 검증
        passed, coverage_rate, missing = seo_injector.validate_keyword_coverage(
            generated_text, topic, min_coverage_rate=0.8
        )
        if not passed:
            print(f"  [WARN] SEO 키워드 반영률 부족: {coverage_rate:.1%} (목표: 80%), 누락: {', '.join(missing)}")
    except Exception as err:
        print(f"  [WARN] SEO 키워드 삽입 실패: {err}")
    
    # 가독성 개선: 긴 단락 분할
    generated_text = split_long_paragraphs(generated_text, max_paragraph_length=200)
    
    # 가독성 개선: 거의 같은 문장 제거
    # 🔧 중복 문장 제거 강화 (유사도 임계값 완화: 0.85 → 0.70, 키워드 기반 추가 검사)
    generated_text = remove_near_duplicate_sentences(generated_text, similarity_threshold=0.70)
    
    # 🔧 L2 전용 문장 레벨 전역 중복 제거 (문단 경계 넘어서도 제거)
    generated_text = dedupe_l2_sentences_globally(generated_text, settings.canon_headings)
    
    # L2 섹션 최적화: 반복 제거 및 문단 수 제한
    l2_heading = None
    for heading in settings.canon_headings:
        if "L2" in heading or "지급명령 vs 소송" in heading:
            l2_heading = heading
            break
    if l2_heading:
        generated_text = optimize_l2_section(generated_text, l2_heading, max_paragraphs=4)
    
    # 사례 섹션 DoD: 항상 1개 보장 (길이 계산 전에 추가)
    current_length = len(generated_text)
    generated_text = ensure_case_section_exists(
        generated_text,
        settings.canon_headings,
        topic,
        title,
        current_length
    )
    
    # 체크리스트가 없으면 기본 블록을 삽입하여 구조 규칙을 보장
    generated_text = ensure_structural_checklist(
        generated_text,
        settings.canon_headings
    )
    
    # L1 섹션이 없으면 fallback L1 추가 (번호 매기기 삽입을 위해)
    from .postprocessor import ensure_l1_section_simple
    generated_text = ensure_l1_section_simple(generated_text, topic, section_titles)
    
    # 인사말을 주제와 연관된 마케팅 인사말로 교체 (구조/길이 조정 완료 후)
    generated_text = enhance_greeting_with_topic(generated_text, topic, title)
    
    # 마케팅 레이어: 강점 블록 추가
    generated_text = add_marketing_strength_block(generated_text, topic)
    
    # 대화형 톤 최소 보강 (CTA 이전에 수행)
    generated_text = enhance_conversational_tone_minimal(generated_text)
    
    # 마케팅 레이어: CTA 블록 추가 (완전 마지막 단계, idempotent)
    generated_text = ensure_single_cta_block(generated_text, topic, title)

    # CTA 마커 기준으로 본문과 CTA 분리
    main_text, cta_text = split_text_by_cta_marker(generated_text)
    
    # 길이가 너무 길면 섹션별로 문단을 잘라 1900~2300자 범위 내로 조정
    main_text = trim_text_to_length(
        main_text,
        settings.canon_headings,
        settings.min_length,
        settings.max_length,
        settings.min_paragraphs_per_section,
    )
    stage_metrics.append(_collect_stage_snapshot(main_text, "S2", settings.canon_headings, debug_snippets=debug_snippets))
    print(f"[DEBUG] S2 collected. Len: {len(stage_metrics)}")
    
    # 번호 매기기 절차 강제 삽입 (trim_text_to_length 이후에 삽입하여 제거 방지)
    main_text = ensure_numbered_procedure(main_text, topic)
    
    # 수치 표현 강제 삽입 (SOFT_FAIL 방지)
    main_text = ensure_numeric_expressions(main_text)
    
    # 결론 문단 보강 (SOFT_FAIL 방지)
    main_text = ensure_conclusion_paragraph(main_text)
    
    # 논리 연결어 보강 (논리성 점수 개선)
    main_text = ensure_logic_connectives(main_text)
    
    # L2 섹션에 비교 블록 삽입 (전부 vs 추심, 지급명령 vs 소송)
    from .postprocessor import ensure_comparison_block
    main_text = ensure_comparison_block(main_text, topic, title, debug_enabled=False)
    
    # 사례 섹션에 구체 수치 추가 (content_score 개선)
    # [DEBUG] ensure_numeric_case_details 호출 전
    print(f"[DEBUG pre] func=ensure_numeric_case_details, len={len(main_text)}, topic={topic}, title={title}, section_titles={settings.canon_headings}")
    main_text = ensure_numeric_case_details(main_text, topic, title, section_titles=settings.canon_headings)
    print(f"[DEBUG post] func=ensure_numeric_case_details, len={len(main_text)}")
    
    # L2 섹션에 질문형 문장 삽입 (상담형 톤 강화)
    # [DEBUG] ensure_question_sentences 호출 전
    print(f"[DEBUG pre] func=ensure_question_sentences, len={len(main_text)}, topic={topic}, title={title}")
    main_text = ensure_question_sentences(main_text, topic, title, max_questions=2, debug_enabled=True)  # 디버그 활성화
    print(f"[DEBUG post] func=ensure_question_sentences, len={len(main_text)}")
    
    # 접속부사 오프닝 패턴 제거 (맨 끝에 실행)
    from .postprocessor import strip_leading_connectives
    main_text = strip_leading_connectives(main_text)
    
    # "상당한 금액" 전역 제거 (최종 단계 - CTA 결합 전)
    from .postprocess.enrichment import remove_abstract_amount_phrases
    print(f"[DEBUG pre] func=remove_abstract_amount_phrases, len={len(main_text)}")
    main_text = remove_abstract_amount_phrases(main_text, topic, title, debug_enabled=True)
    print(f"[DEBUG post] func=remove_abstract_amount_phrases, len={len(main_text)}")
    # 최종 검증
    if "상당한 금액" in main_text or "상당한 규모" in main_text:
        print(f"[WARN] '상당한 금액' 잔여 발견, 강제 제거 재시도")
        main_text = remove_abstract_amount_phrases(main_text, topic, title, debug_enabled=True)
    
    # 접속부사 오프닝 패턴 제거 (맨 끝에 실행)
    from .postprocessor import strip_leading_connectives
    main_text = strip_leading_connectives(main_text)
    
    # 🔚 마지막에 L1 한 번 더 보장 (중간에 지워졌을 수 있으므로)
    main_text = ensure_l1_section_simple(main_text, topic, section_titles)
    
    # 🔚 문단 구분 보존 (빈 줄 정규화)
    main_text = normalize_paragraph_separators(main_text)
    

    struct = split_into_sections(main_text, settings.canon_headings)
    struct = enforce_outline_templates(
        struct,
        settings.canon_headings,
        settings=settings,
        min_paragraphs=settings.min_paragraphs_per_section,
    )
    main_text = join_sections(struct, settings.canon_headings, allow_empty=True)
    _log_guarded_text("after_outline_text", main_text, settings.canon_headings)
    _log_section_breakdown("after_outline_text", split_into_sections(main_text, settings.canon_headings, enable_intro_reroute=False), settings.canon_headings)

    # 🔚 숫자 정책 적용 (근거 없는 %/금액 완화)
    main_text = apply_numeric_policy(main_text, evidence_numbers)
    
    # 🔚 최종 길이 재조정 (내용 추가 후 길이 초과 방지)
    if len(main_text) > settings.max_length:
        trimmed = _trim_sections_with_lock(main_text, settings, settings.max_length)
        if len(trimmed) <= settings.max_length:
            main_text = trimmed
            print(f"[INFO] 섹션 단위 tail-cut으로 길이를 {len(main_text)}자로 조정했습니다.")
        else:
            print(f"[WARN] 구조 우선 모드: 최종 길이 {len(main_text)}자 (max {settings.max_length}) 그대로 유지합니다.")
    
    # 디버그 구조 덤프: after_trim
    if settings.debug_structure and run_id:
        dump_text("after_trim", main_text, run_id)
        dump_section_counts("after_trim", main_text, settings.canon_headings, run_id)
    
    # 🔚 구조 잠금: 길이·정규화 이후에도 최소 문단/분기 규칙 유지
    main_text = ensure_min_paragraphs_on_text(
        main_text,
        settings.canon_headings,
        settings.min_paragraphs_per_section,
        settings=settings,
    )
    struct = split_into_sections(main_text, settings.canon_headings)
    struct = enforce_outline_templates(
        struct,
        settings.canon_headings,
        settings=settings,
        min_paragraphs=settings.min_paragraphs_per_section,
    )
    main_text = join_sections(struct, settings.canon_headings, allow_empty=True)
    _log_guarded_text("after_outline_final", main_text, settings.canon_headings)
    _log_guarded_text("after_final_min", main_text, settings.canon_headings)
    main_text = ensure_l2_guard_on_text(main_text, settings.canon_headings)
    
    # 🔧 인트로/브랜드 문구 중복 제거 (최종 후처리)
    main_text = remove_duplicate_brand_intro(main_text)
    
    # 🔧 띄어쓰기 최종 정리 (마지막 단계에서 무조건 한 번 더)
    main_text = normalize_korean_spacing(main_text, preserve_paragraphs=True)
    
    # CTA 포함 전체 텍스트 다시 결합
    if cta_text:
        generated_text = main_text.rstrip() + "\n\n" + cta_text.lstrip()
    else:
        generated_text = main_text
    
    # 오타/띄어쓰기 정리 (정말 마지막 단계 - CTA 포함 모든 텍스트 완성 후)
    from .postprocess.normalization import normalize_korean_whitespace_and_typos
    
    # [DEBUG] normalize_korean_whitespace_and_typos 호출 전
    print(f"[DEBUG pre] func=normalize_korean_whitespace_and_typos, len={len(generated_text)}")
    check_patterns = ["채권를", "다 음", "거 나", "거 쳐"]
    found_before = [p for p in check_patterns if p in generated_text]
    if found_before:
        print(f"[DEBUG pre] 발견된 패턴: {found_before}")
        # 패턴이 포함된 문장 샘플 출력
        for pattern in found_before[:2]:  # 최대 2개만
            idx = generated_text.find(pattern)
            if idx >= 0:
                sample = generated_text[max(0, idx-50):idx+100]
                print(f"[DEBUG pre] '{pattern}' 샘플: {sample}")
    
    generated_text = normalize_korean_whitespace_and_typos(generated_text, debug_enabled=True)  # 디버그 모드 활성화
    
    # [DEBUG] normalize_korean_whitespace_and_typos 호출 후
    print(f"[DEBUG post] func=normalize_korean_whitespace_and_typos, len={len(generated_text)}")
    found_after = [p for p in check_patterns if p in generated_text]
    if found_after:
        print(f"[DEBUG post] 교정 후 남은 패턴: {found_after}")
    else:
        print(f"[DEBUG post] 모든 패턴 교정 완료")
    
    # CTA 마커 기준으로 다시 분리 (정규화 후)
    main_text, cta_text = split_text_by_cta_marker(generated_text)
    
    # 디버그 구조 덤프: after_finalize
    if settings.debug_structure and run_id:
        dump_text("after_finalize", main_text, run_id)
        dump_section_counts("after_finalize", main_text, settings.canon_headings, run_id)
    
    # 길이 계산은 본문만 (CTA 제외)
    text_length = len(main_text)
    print(f"생성 완료: {text_length}자 (본문, CTA 제외)")
    if cta_text:
        cta_length = len(cta_text)
        print(f"  CTA 블록: {cta_length}자 (검증/길이 계산에서 제외)")
    if text_length < settings.min_length:
        print(f"  [WARN] 길이 부족: {text_length}자 (최소 {settings.min_length}자 필요, {settings.min_length - text_length}자 부족)")
    elif text_length > settings.max_length:
        print(f"  [WARN] 길이 초과: {text_length}자 (최대 {settings.max_length}자, {text_length - settings.max_length}자 초과)")
    print(f"\n[자동검수]")
    
    # 검증
    if step == 0:
        validation_min_by_type = {"procedure": 3, "body": 3, "case": 1}
    elif step == 1:
        validation_min_by_type = {"procedure": 3, "body": 4, "case": 1}
    elif step == 2:
        validation_min_by_type = {"procedure": 4, "body": 3, "case": 1}
    else:
        validation_min_by_type = {"procedure": 3, "body": 3, "case": 1}
    
    evidence_for_validation = []
    for item in reranked:
        metadata = item.get("metadata", {})
        evidence_for_validation.append({
            "chunk_type": metadata.get("chunk_type", "body"),
            "domain": metadata.get("domain", "other"),
            "article_id": metadata.get("article_id", ""),
            "text": item.get("chunk").page_content[:900] if item.get("chunk") else item.get("text", "")[:900]
        })
    
    # 섹션별 키워드 커버리지 검사 (1차: 검증 + 로그만)
    topic_coverage_results = {}
    for heading in settings.canon_headings:
        if "L3" in heading or "집행" in heading:
            # L3 섹션에 대해서만 키워드 커버리지 검사
            is_valid, coverage_info = check_section_keyword_coverage(
                main_text, heading, topic, title, min_keywords=2, max_keywords=8
            )
            topic_coverage_results[heading] = {
                "is_valid": is_valid,
                "info": coverage_info
            }
            if not is_valid:
                print(f"  [WARN] {heading} 키워드 커버리지 부족: {coverage_info['count']}개 (요구: {coverage_info['min']}~{coverage_info['max']}개)")
                print(f"    매칭된 키워드: {coverage_info['matched_keywords']}")
                print(f"    전체 키워드: {coverage_info['all_topic_keywords']}")
    
    # 검증은 본문만 사용 (CTA 제외)
    def run_validation(current_text: str) -> Dict[str, Any]:
        return validate_professional_guide(
            current_text,
            evidence_for_validation,
            section_titles=settings.canon_headings,  # 정규 헤딩 사용
            min_by_type=validation_min_by_type,
            required_domains=["debt-collection", "enforcement"],
            max_per_article=2,
            section_keywords=settings.section_keywords,
        )

    validation_result = run_validation(main_text)

    # 숫자 정책 2차 적용 (신규 중요 숫자 감지 시)
    if not validation_result["facts"]["factual_consistency"]:
        new_numbers = extract_new_numbers_from_errors(validation_result.get("errors", []))
        if new_numbers:
            print(f"  [INFO] 신규 중요 숫자 완화 재적용: {new_numbers}")
            updated_text = apply_numeric_policy(main_text, evidence_numbers, target_numbers=new_numbers)
            if updated_text != main_text:
                main_text = updated_text
                if cta_text:
                    generated_text = main_text.rstrip() + "\n\n" + cta_text.lstrip()
                else:
                    generated_text = main_text
                text_length = len(main_text)
                print(f"  [INFO] 숫자 정책 재적용 후 길이: {text_length}자")
                validation_result = run_validation(main_text)
    
    # 키워드 커버리지 결과를 validation_result에 추가
    validation_result['topic_coverage'] = topic_coverage_results
    
    # 섹션 보수 루프 (정규 헤딩 사용)
    section_para_counts = validation_result.get("checks", {}).get("section_paragraphs", {})
    missing_sections = []
    for heading, para_count in section_para_counts.items():
        if para_count == 0:
            missing_sections.append(heading)
    
    branching_ok = validation_result.get("checks", {}).get("branching_ok", True)
    l2_heading = None
    for heading in settings.canon_headings:  # 정규 헤딩 사용
        if "L2" in heading or "집행권원" in heading or "지급명령 vs 소송" in heading:
            l2_heading = heading
            break
    
    if not branching_ok and l2_heading and l2_heading not in missing_sections:
        missing_sections.append(l2_heading)
        print(f"  [INFO] L2 분기 규칙 미충족 → 재생성 대상 추가")
    
    if missing_sections:
        print(f"\n[NOTE] 누락된 섹션 {len(missing_sections)}개 감지 (지금은 경고만 출력)")
    
    print(f"  구조 검증:")
    print(f"    - 헤딩 정확 일치: {'✓' if validation_result['structure']['headings_exact'] else '✗'}")
    print(f"    - 길이 범위 ({settings.min_length}~{settings.max_length}): {'✓' if validation_result['structure']['length_range'] else '✗'}")
    print(f"    - 굵게 제한 (섹션당 ≤2): {'✓' if validation_result['structure']['bold_limit'] else '✗'}")
    print(f"    - 리스트/FAQ/표 금지: {'✓' if validation_result['structure']['forbidden_elements'] else '✗'}")
    
    print(f"  내용 검증:")
    print(f"    - 타입 커버리지: {'✓' if validation_result['content']['coverage_types'] else '✗'}")
    print(f"    - 도메인 커버리지: {'✓' if validation_result['content']['coverage_domains'] else '✗'}")
    print(f"    - 문서 캡 (≤2): {'✓' if validation_result['content']['article_cap'] else '✗'}")
    
    print(f"  사실 일치: {'✓' if validation_result['facts']['factual_consistency'] else '✗'}")
    print(f"  PII/광고: {'✓' if validation_result['pii_ads'] else '✗'}")
    
    checks = validation_result.get('checks', {})
    if 'sentence_type_mix_ok' in checks:
        print(f"  문장 유형 분포: {'✓' if checks['sentence_type_mix_ok'] else '✗'} (유형: {len(checks.get('sentence_type_kinds', []))}개)")
    if 'passive_ok' in checks:
        ratio = checks.get('passive_ratio', 0.0)
        print(f"  수동태 비율: {'✓' if checks['passive_ok'] else '✗'} ({ratio:.1%}, 기준: ≤30%)")
    if 'branching_ok' in checks:
        print(f"  L2 분기 규칙: {'✓' if checks['branching_ok'] else '✗'}")
    
    print(f"  전체 합격: {'✓' if validation_result['passed'] else '✗'}")
    
    if not validation_result['passed']:
        print(f"\n  실패 사유:")
        for error in validation_result.get('errors', []):
            print(f"    - {error.get('code', 'unknown')}: {error.get('detail', {})}")
    
    # 버전 정보 및 실행 ID
    stage_metrics.append(_collect_stage_snapshot(main_text, "S3", settings.canon_headings, debug_snippets=debug_snippets))
    print(f"[DEBUG] S3 collected. Len: {len(stage_metrics)}")
    run_id = generate_run_id()
    version_info = get_version_info()
    version_info["model_version"] = model_version
    
    # 결과 반환
    result = {
        "topic": topic,
        "title": title,
        "generated_text": generated_text,
        "evidence_count": len(reranked),
        "article_ids": list(article_ids),
        "domains": list(domains),
        "chunk_types": chunk_types,
        "evidence": evidence,
        "evidence_details": [
            {
                "article_id": item.get("metadata", {}).get("article_id", ""),
                "chunk_type": item.get("metadata", {}).get("chunk_type", ""),
                "domain": item.get("metadata", {}).get("domain", ""),
                "score": item.get("score", 0.0),
                "final_score": item.get("final_score", item.get("score", 0.0)),
                "text_snippet": (item.get("chunk").page_content[:100] if item.get("chunk") else item.get("text", ""))[:100]
            }
            for item in reranked
        ],
        "validation": validation_result,
        "quality_score": 1.0 if validation_result['passed'] else 0.0,
        "passed": validation_result['passed'],
        "step": step,
        "version_info": version_info,
        "run_id": run_id,
        "evidence_snapshot": evidence_snapshot,
        "stage_metrics": stage_metrics
    }
    
    return result
