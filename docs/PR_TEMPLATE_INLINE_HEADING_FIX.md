# Fix: prevent L2/L3/상시 zero-drop by lifting inline headings + improve inline heading metrics

## What

- **인라인 헤딩 승격 기능 추가**: `lift_inline_section_headings` 함수로 문단 중간의 `## (L1|L2|L3|상시):` 패턴을 라인 시작으로 승격
- **`split_into_sections` 전처리 적용**: 함수 진입부에서 자동 승격
- **`post_dedupe` 직후 승격 재적용 (Patch 2)**: 후처리에서 인라인 헤딩이 생성된 경우를 대비하여 `remove_duplicate_paragraphs` 직후 재적용
- **메트릭 분리 (raw/after_lift)**: `inline_heading_hits`를 `inline_heading_hits_raw`와 `inline_heading_hits_after_lift`로 분리하여 오인 카운트 제거 및 단계별 추적 가능
- **구조 Hard Gate 개선**: `validate_structure`에서 `inline_heading_hits_raw > 0` AND 섹션 0-drop 조건으로 실패 감지
- **테스트 추가**: 
  - `tests/test_split_into_sections_lift_inline_headings.py` (3개 케이스)
  - `tests/test_pipeline_inline_heading_regression.py` (2개 케이스)
  - `tests/test_inline_heading_hits_metric.py` (5개 케이스)

## Why

`split_into_sections`는 라인 시작의 `##`만 헤딩으로 인식하므로, 후처리 과정(특히 `remove_duplicate_paragraphs` → `join_sections`)에서 인라인 헤딩(`... ## L2: ...`)이 생성되면 섹션 분리가 깨져서 L2/L3/상시 섹션이 0으로 드롭됨.

## Proof

### Canary Debug Dump Stage 표 (최종 검증 - 20251207_163723)

| Stage | L1 | L2 | L3 | 상시 | `inline_heading_hits_raw` | `inline_heading_hits_after_lift` |
|-------|----|----|----|------|---------------------------|----------------------------------|
| after_llm_raw | 4 | 5 | 4 | 6 | **0** | **0** |
| after_post_dedupe_before_lift | 4 | 4 | 4 | 5 | **0** | **0** |
| after_post_dedupe_after_lift | 4 | 4 | 4 | 5 | **0** | **0** |
| after_split | 4 | 4 | 4 | 5 | **0** | **0** |
| after_join | 3 | 3 | 8 | 3 | **0** | **0** |
| after_finalize | 3 | 4 | 3 | 4 | **0** | **0** |

**결과**: 모든 단계에서 L2/L3/상시가 0이 아니며, 인라인 헤딩 메트릭이 정확하게 0

### Tests 통과 로그

```bash
$ pytest -q tests/test_split_into_sections_lift_inline_headings.py tests/test_pipeline_inline_heading_regression.py tests/test_inline_heading_hits_metric.py
============================= test session starts =============================
collected 10 items

tests/test_inline_heading_hits_metric.py::test_count_inline_heading_hits_line_start_only PASSED [ 10%]
tests/test_inline_heading_hits_metric.py::test_count_inline_heading_hits_with_inline PASSED [ 20%]
tests/test_inline_heading_hits_metric.py::test_count_inline_heading_hits_skip_code_fence PASSED [ 30%]
tests/test_inline_heading_hits_metric.py::test_count_inline_heading_hits_mixed PASSED [ 40%]
tests/test_inline_heading_hits_metric.py::test_count_inline_heading_hits_with_leading_spaces PASSED [ 50%]
tests/test_pipeline_inline_heading_regression.py::test_post_dedupe_inline_heading_lift PASSED [ 60%]
tests/test_pipeline_inline_heading_regression.py::test_post_dedupe_inline_heading_with_normal_headings PASSED [ 70%]
tests/test_split_into_sections_lift_inline_headings.py::test_lift_inline_l2_heading PASSED [ 80%]
tests/test_split_into_sections_lift_inline_headings.py::test_lift_inline_l3_and_always_headings PASSED [ 90%]
tests/test_split_into_sections_lift_inline_headings.py::test_lift_inline_headings_skip_code_fence PASSED [100%]

============================= 10 passed in 0.05s ==============================
```

## Risk

- **텍스트 의미 변경 없음**: 개행만 보정하여 헤딩을 라인 시작으로 이동 (내용 변경 없음)
- **코드펜스 스킵**: ` ```...``` ` 내부의 헤딩은 승격하지 않음 (안전장치)
- **Hard Gate는 조건부**: `inline_heading_hits_raw > 0` AND 섹션 0-drop 동시일 때만 FAIL (인라인 헤딩이 있어도 승격 성공 시 PASS)

## Follow-ups (선택)

### Patch 3: Join 단계에서 헤딩 앞 개행을 먹지 않도록 보호

**목표**: 근본 원인 제거 (후처리에서 인라인 헤딩이 생기지 않도록)

**방법**:
- `join_sections` 함수에서 헤딩 라인 보호
- 문단 끝과 헤딩 사이에 빈 줄 보장
- 정규식에서 `## (L1|L2|L3|상시):` 앞의 공백/개행 유지

**우선순위**: 낮음 (Patch 2로 증상 제거 완료)

## 관련 문서

- [최종 요약 문서](./POSTMORTEM_INLINE_HEADING_ZERO_DROP_20251207.md)
- [인라인 헤딩 승격 기능 검증 보고서](./DEBUG_FINDING_INLINE_HEADING_FIX_20251207.md)
- [인라인 헤딩 발생원 추적 보고서](./INLINE_HEADING_ROOT_CAUSE_20251207.md)


