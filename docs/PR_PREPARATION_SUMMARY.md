# PR 준비 요약: 인라인 헤딩 Zero-Drop 이슈 해결

## [1단계] 변경 사항 핵심 요약

### 코드 측면

- **인라인 헤딩 승격 로직** (`src/generation/section_parser.py:44-100`)
  - `lift_inline_section_headings` 함수: 문단 중간의 `## (L1|L2|L3|상시):` 패턴을 라인 시작으로 승격
  - 코드펜스(` ```...``` `) 내부는 스킵하여 안전성 보장
  - 정규식 패턴: `(?m)([^\n])(\s*)##\s*((?:L1|L2|L3|상시)\s*:\s*[^\n]*)` → `\1\n\n## \3`로 치환

- **`split_into_sections` 전처리 적용** (`src/generation/section_parser.py:231`)
  - 함수 진입부에서 `text = lift_inline_section_headings(text)` 자동 호출
  - 라인 시작 `##`만 인식하는 `is_heading()` 로직과 호환되도록 전처리

- **`post_dedupe` 직후 승격 재적용** (`src/generation/blog_generator.py:745-746`)
  - `remove_duplicate_paragraphs` → `join_sections` 과정에서 생성된 인라인 헤딩을 정리
  - `after_post_dedupe_before_lift` / `after_post_dedupe_after_lift` 덤프로 효과 관측 가능

- **인라인 헤딩 메트릭 분리** (`src/generation/debug_dump.py:36-59, 137-141`)
  - `count_inline_heading_hits`: 전체 헤딩 수 - 라인 시작 헤딩 수 = 인라인 헤딩 수
  - `inline_heading_hits_raw`: 원본 텍스트 기준 인라인 헤딩 수
  - `inline_heading_hits_after_lift`: 승격 적용 후 인라인 헤딩 수
  - 오인 카운트 제거 및 단계별 추적 가능

- **Hard Gate 조건 개선** (`src/postprocessing/validator.py:156-176`)
  - 조건: `inline_heading_hits_raw > 0` AND L2/L3/상시 섹션 0-drop **동시일 때만** FAIL
  - 인라인 헤딩이 있어도 승격이 성공하여 섹션이 정상 분리되면 PASS

### 테스트 측면

- **`tests/test_split_into_sections_lift_inline_headings.py`** (3개 케이스)
  - `test_lift_inline_l2_heading`: 인라인 L2 헤딩이 정상적으로 승격되고 섹션으로 분리되는지 검증
  - `test_lift_inline_l3_and_always_headings`: 인라인 L3/상시 헤딩도 동일하게 처리되는지 검증
  - `test_lift_inline_headings_skip_code_fence`: 코드펜스 내부의 헤딩은 승격되지 않는지 검증

- **`tests/test_pipeline_inline_heading_regression.py`** (2개 케이스)
  - `test_post_dedupe_inline_heading_lift`: `post_dedupe` 단계 후 인라인 헤딩이 승격되는지 검증
  - `test_post_dedupe_inline_heading_with_normal_headings`: 정상 헤딩과 인라인 헤딩이 혼재된 경우 처리 검증

- **`tests/test_inline_heading_hits_metric.py`** (5개 케이스)
  - `test_count_inline_heading_hits_line_start_only`: 라인 시작 헤딩만 있으면 `raw_hits = 0`
  - `test_count_inline_heading_hits_with_inline`: 인라인 헤딩 포함 시 `raw_hits > 0`, `after_lift_hits = 0`
  - `test_count_inline_heading_hits_skip_code_fence`: 코드펜스 내부 헤딩은 카운트되지 않음
  - `test_count_inline_heading_hits_mixed`: 혼합 시나리오
  - `test_count_inline_heading_hits_with_leading_spaces`: 선행 공백이 있어도 라인 시작으로 인식

### 문서 측면

- **`docs/POSTMORTEM_INLINE_HEADING_ZERO_DROP_20251207.md`** (최종 요약)
  - 핵심 메시지: 문제 요약, 재현 근거(초기/최종 테이블), 원인(원인 B 확정), 해결(5가지 전략), 회귀 방지(테스트 목록, Hard Gate 조건), 운영 팁(debug_structure 사용법, 문제 재발 시 체크리스트)

- **`docs/DEBUG_FINDING_INLINE_HEADING_FIX_20251207.md`** (검증 보고서)
  - 역할: Before/After 비교, Patch 2 적용 후 최종 해결 테이블, 메트릭 개선 사항 설명

- **`docs/INLINE_HEADING_ROOT_CAUSE_20251207.md`** (원인 추적)
  - 역할: 최초 등장 stage 확인, 원인 후보 A/B 분석, 원인 B 확정, Patch 2/3 상태 업데이트

- **`docs/PR_TEMPLATE_INLINE_HEADING_FIX.md`** (PR 템플릿)
  - What/Why/Proof/Risk/Follow-ups 포인트 정리, 캐나리 결과 테이블, 테스트 통과 로그

---

## [2단계] PR 본문 초안

**파일**: `docs/PR_DRAFT_INLINE_HEADING_FIX.md` 참조

**한 줄 요약**: "인라인 헤딩으로 인한 L2/L3/상시 0-drop 문제를 제거하고, 관련 메트릭과 게이트를 안정화합니다."

---

## [3단계] 커밋 메시지 / CHANGELOG 제안

### 커밋 메시지 후보 (Conventional Commits)

1. **fix: prevent L2/L3/상시 zero-drop by lifting inline headings**
   - Add `lift_inline_section_headings` to convert inline headings to line-start
   - Apply lifting in `split_into_sections` and after `post_dedupe`
   - Improve inline heading metrics (raw/after_lift split)
   - Enhance Hard Gate condition in `validate_structure`
   - Add regression tests (10 cases)

2. **fix(section-parser): lift inline headings to prevent zero-drop in L2/L3/상시 sections**
   - Implement `lift_inline_section_headings` with code fence protection
   - Auto-apply in `split_into_sections` and after `remove_duplicate_paragraphs`
   - Split inline heading metrics into raw/after_lift for accurate tracking
   - Update Hard Gate to fail only when raw hits > 0 AND section 0-drop
   - Add comprehensive regression tests

3. **fix: resolve inline heading zero-drop issue with lifting and improved metrics**
   - Add inline heading lifting function with code fence skip
   - Integrate lifting into `split_into_sections` and post-dedupe pipeline
   - Separate inline heading metrics (raw vs after_lift) for observability
   - Refine Hard Gate condition to require both raw hits and 0-drop
   - Add 10 regression test cases covering lifting, pipeline, and metrics

### CHANGELOG 한 줄 요약 후보

1. **구조 안정성 개선**: 후처리 과정에서 생성된 인라인 헤딩을 자동으로 라인 시작으로 승격하여 L2/L3/상시 섹션 0-drop 문제 해결, 인라인 헤딩 메트릭(raw/after_lift) 및 Hard Gate 조건 개선

2. **섹션 파싱 안정화**: 문단 중간 헤딩을 라인 시작으로 승격하는 전처리 추가, 인라인 헤딩 메트릭 분리 및 구조 검증 Hard Gate 개선으로 L2/L3/상시 섹션 손실 방지

---

## [4단계] Sanity Check 명령어 패키지

### PowerShell 실행 순서

```powershell
# 1. 가상환경 활성화
cd C:\Users\Joo\Pro_Ollama
.\venv\Scripts\Activate.ps1

# 2. 테스트 전체 실행 (추가된 테스트만)
python -m pytest tests/test_split_into_sections_result_structure.py tests/test_split_into_sections_edge_cases.py tests/test_split_into_sections_lift_inline_headings.py tests/test_pipeline_inline_heading_regression.py tests/test_inline_heading_hits_metric.py -q

# 3. 품질 확인용 캐나리 1회 실행
python scripts\run_canary_quality.py --n 1 --seed 20251207 --debug-structure

# 4. 문제 발생 시 참고 문서
# - docs/POSTMORTEM_INLINE_HEADING_ZERO_DROP_20251207.md (최종 요약)
# - docs/DEBUG_FINDING_INLINE_HEADING_FIX_20251207.md (검증 보고서)
# - docs/INLINE_HEADING_ROOT_CAUSE_20251207.md (원인 추적)
```

### 검증 체크리스트

- [ ] 테스트 22개 모두 통과 (추가된 테스트 파일 기준)
- [ ] 캐나리 실행 완료, `reports/debug/{run_id}/` 디렉토리 생성 확인
- [ ] `after_post_dedupe_before_lift.json` / `after_post_dedupe_after_lift.json`에서 `inline_heading_hits_raw` / `inline_heading_hits_after_lift` 필드 존재 확인
- [ ] 모든 단계에서 L2/L3/상시 섹션 카운트가 0이 아님 확인
- [ ] `inline_heading_hits_raw`와 `inline_heading_hits_after_lift`가 모두 0 또는 정상 범위 확인


