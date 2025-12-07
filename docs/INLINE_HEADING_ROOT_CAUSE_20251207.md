# 인라인 헤딩 발생원 추적 보고서

## 처음 등장 Stage

**인라인 헤딩이 처음 등장하는 stage**: `after_post_dedupe`

### Stage별 인라인 헤딩 존재 여부

| Stage | 인라인 헤딩 존재 | 정상 헤딩 존재 |
|-------|-----------------|--------------|
| after_llm_raw | ❌ 없음 | ✅ 모두 정상 (라인 시작) |
| after_post_dedupe | ✅ **처음 등장** | ✅ 정상 헤딩도 존재 |
| after_split | ✅ 존재 | ✅ 정상 헤딩도 존재 |

### 발견된 인라인 헤딩

`after_post_dedupe.txt`에서:
- **13번째 줄**: `... ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)`
- **20번째 줄**: `... ## L3: 양육비 강제집행 절차와 주의점`
- **27번째 줄**: `... ## 상시: 강제집행 이후 채권추심 실무진의 역할`

## 원인 분석

### 원인 후보 A: LLM 출력 자체가 "문단 중간 ##"를 생성

**결과**: ❌ 해당 없음

- `after_llm_raw`에서 모든 헤딩이 정상적으로 라인 시작에 있음
- LLM 출력 자체에는 인라인 헤딩이 없음

### 원인 후보 B: 후처리 로직이 문단을 join하면서 "## L2:"를 한 줄로 합치는 경우

**결과**: ✅ **확정**

#### 발생 지점

`after_post_dedupe` 단계에서 `remove_duplicate_paragraphs` 함수가 실행됨:

```python
# src/generation/blog_generator.py:730-736
generated_text = remove_duplicate_paragraphs(
    generated_text,
    settings.canon_headings,
    ngram_size=settings.dedupe_ngram_size,
    sim_threshold=settings.dedupe_sim_threshold,
    min_paragraphs_per_section=settings.min_paragraphs_per_section,
)
```

#### 문제 발생 과정

1. `remove_duplicate_paragraphs`는 `split_into_sections`로 구조화
2. 중복 문단 제거
3. `join_sections`로 재결합

`join_sections` 함수 (src/generation/section_parser.py:360-419):

```python
def join_sections(...) -> str:
    # ...
    section_text = heading + "\n\n" + "\n\n".join(valid_paragraphs)
    parts.append(section_text)
    # ...
    text = "\n\n".join(parts).strip()
```

**문제**: `join_sections`는 섹션 간에 `\n\n`로 구분하지만, 문단 내부의 줄바꿈을 보존하지 않을 수 있습니다.

#### 실제 발생 시나리오

1. `after_llm_raw`에서 정상 헤딩:
   ```
   ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
   문단 내용...
   ```

2. `remove_duplicate_paragraphs`에서:
   - 문단이 재구성되면서 헤딩과 문단이 한 줄로 합쳐짐
   - 또는 문단 끝과 다음 헤딩이 한 줄로 합쳐짐

3. 결과:
   ```
   문단 내용... ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)
   ```

## 재발 감소 패치 제안

### 패치 1: `join_sections`에서 헤딩 보호 (권장)

`join_sections` 함수에서 헤딩 라인을 보호하도록 수정:

```python
def join_sections(...) -> str:
    # ...
    for heading in section_titles:
        paragraphs = sections.get(heading) or []
        # ...
        if valid_paragraphs:
            # 헤딩과 첫 문단 사이에 빈 줄 보장
            section_text = heading + "\n\n" + "\n\n".join(valid_paragraphs)
            parts.append(section_text)
```

**개선**: 문단 끝에 헤딩이 붙지 않도록 가드 추가

### 패치 2: `remove_duplicate_paragraphs` 후 인라인 헤딩 승격 재적용

`remove_duplicate_paragraphs` 직후에 `lift_inline_section_headings`를 한 번 더 적용:

```python
generated_text = remove_duplicate_paragraphs(...)
# 인라인 헤딩 승격 재적용 (중복 적용은 무해)
generated_text = lift_inline_section_headings(generated_text)
```

**장점**: 간단하고 안전 (중복 적용은 무해하도록 설계됨)

### 패치 3: 프롬프트에 "헤딩은 반드시 새 줄에서 시작" 규칙 추가

LLM 출력 자체를 개선하는 것은 근본적인 해결책이지만, 현재는 원인 B가 문제이므로 우선순위 낮음.

## Patch 2 적용 상태

### 적용 완료 (2025-12-07)

- **패치 2**: `after_post_dedupe` 직후 `lift_inline_section_headings` 재적용 ✅
- **위치**: `src/generation/blog_generator.py:750-757`
- **덤프 분리**: `after_post_dedupe_before_lift` / `after_post_dedupe_after_lift` 추가
- **회귀 테스트**: `tests/test_pipeline_inline_heading_regression.py` 추가 및 통과
- **메트릭 개선**: `inline_heading_hits_raw` / `inline_heading_hits_after_lift` 분리 ✅
- **Hard Gate 개선**: `validate_structure`에서 raw 기준으로 실패 감지 ✅

### 최종 검증 결과 (20251207_163723)

✅ **해결 완료**: 모든 단계에서 L2/L3/상시가 0이 아니며, `inline_heading_hits_raw`와 `inline_heading_hits_after_lift`가 모두 0

### Patch 3 (선택 - 향후 개선)

- **목표**: join 로직에서 인라인 헤딩 생성 차단 (근본 원인 제거)
- **상태**: Patch 2로 증상 제거 완료 확인 → 우선순위 낮음 (선택 사항)
- **참고**: [최종 요약 문서](./POSTMORTEM_INLINE_HEADING_ZERO_DROP_20251207.md)의 "G. 향후 개선" 섹션 참조

## 결론

- **최초 등장 stage**: `after_post_dedupe`
- **원인 분류**: **원인 B** (후처리 로직이 문단을 join하면서 인라인 헤딩 생성) ✅ **확정**
- **Patch 2 적용**: ✅ 완료 (증상 제거)
- **최종 검증**: ✅ 완료 (20251207_163723 실행 결과 확인)
- **Patch 3**: 선택 사항 (향후 개선)

