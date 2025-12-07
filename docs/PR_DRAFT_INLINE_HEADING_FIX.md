# Fix: prevent L2/L3/상시 zero-drop by lifting inline headings + improve inline heading metrics

인라인 헤딩으로 인한 L2/L3/상시 0-drop 문제를 제거하고, 관련 메트릭과 게이트를 안정화합니다.

---

## What

- **인라인 헤딩 승격 함수 추가** (`src/generation/section_parser.py`): `lift_inline_section_headings` 함수로 문단 중간의 `## (L1|L2|L3|상시):` 패턴을 라인 시작으로 승격 (코드펜스 내부는 스킵)
- **`split_into_sections` 전처리 적용**: 함수 진입부(231줄)에서 자동 승격하여 라인 시작 헤딩만 인식하는 `is_heading()` 로직과 호환
- **`post_dedupe` 직후 승격 재적용** (`src/generation/blog_generator.py:745-746`): `remove_duplicate_paragraphs` → `join_sections` 과정에서 생성된 인라인 헤딩을 정리
- **메트릭 분리** (`src/generation/debug_dump.py`): `inline_heading_hits`를 `inline_heading_hits_raw`(원본 기준)와 `inline_heading_hits_after_lift`(승격 후)로 분리하여 오인 카운트 제거 및 단계별 추적 가능
- **Hard Gate 개선** (`src/postprocessing/validator.py:156-176`): `inline_heading_hits_raw > 0` AND L2/L3/상시 섹션 0-drop **동시 조건**에서만 FAIL (승격 성공 시 PASS)
- **회귀 테스트 추가**: 10개 테스트 케이스 (인라인 헤딩 승격 3개, 파이프라인 회귀 2개, 메트릭 정확도 5개)

## Why

`split_into_sections`는 라인 시작의 `##`만 헤딩으로 인식합니다. 후처리 과정(특히 `remove_duplicate_paragraphs` → `join_sections`)에서 문단이 재결합되면서 `문단 내용... ## L2: 제목` 형태의 인라인 헤딩이 생성되면, `split_into_sections`가 이를 섹션 헤딩으로 인식하지 못해 L2/L3/상시 섹션이 0으로 드롭됩니다.

## Proof

### Canary Debug Dump (20251207_163723)

| Stage | L1 | L2 | L3 | 상시 | `inline_heading_hits_raw` | `inline_heading_hits_after_lift` |
|-------|----|----|----|------|---------------------------|----------------------------------|
| after_llm_raw | 4 | 5 | 4 | 6 | **0** | **0** |
| after_post_dedupe_before_lift | 4 | 4 | 4 | 5 | **0** | **0** |
| after_post_dedupe_after_lift | 4 | 4 | 4 | 5 | **0** | **0** |
| after_split | 4 | 4 | 4 | 5 | **0** | **0** |
| after_join | 3 | 3 | 8 | 3 | **0** | **0** |
| after_finalize | 3 | 4 | 3 | 4 | **0** | **0** |

**결과**: 모든 단계에서 L2/L3/상시가 0이 아니며, 인라인 헤딩 메트릭이 정확하게 0

### Tests 통과

```bash
$ pytest -q tests/test_split_into_sections_lift_inline_headings.py tests/test_pipeline_inline_heading_regression.py tests/test_inline_heading_hits_metric.py
============================= 10 passed in 0.05s ==============================
```

**테스트 파일**:
- `tests/test_split_into_sections_lift_inline_headings.py` (3개): 인라인 헤딩 승격 기능 검증
- `tests/test_pipeline_inline_heading_regression.py` (2개): 파이프라인 단계 회귀 방지
- `tests/test_inline_heading_hits_metric.py` (5개): 메트릭 정확도 검증

## Risk

- **텍스트 의미 변경 없음**: 개행만 보정하여 헤딩을 라인 시작으로 이동 (내용 변경 없음)
- **코드펜스 보호**: ` ```...``` ` 내부의 헤딩은 승격하지 않음 (안전장치)
- **Hard Gate 조건부**: `inline_heading_hits_raw > 0` AND 섹션 0-drop **동시일 때만** FAIL (인라인 헤딩이 있어도 승격 성공 시 PASS)

## Follow-ups (선택)

### Patch 3: Join 단계에서 헤딩 앞 개행 보호

**목표**: 근본 원인 제거 (후처리에서 인라인 헤딩이 생기지 않도록)

**방법**: `join_sections` 함수에서 헤딩 라인 보호, 문단 끝과 헤딩 사이 빈 줄 보장

**우선순위**: 낮음 (Patch 2로 증상 제거 완료)

## 관련 문서

- [최종 요약 문서](./POSTMORTEM_INLINE_HEADING_ZERO_DROP_20251207.md)
- [인라인 헤딩 승격 기능 검증 보고서](./DEBUG_FINDING_INLINE_HEADING_FIX_20251207.md)
- [인라인 헤딩 발생원 추적 보고서](./INLINE_HEADING_ROOT_CAUSE_20251207.md)


