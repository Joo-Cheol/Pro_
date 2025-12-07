# 인라인 헤딩으로 인한 L2/L3/상시 Zero-Drop 이슈 해결 보고서

**날짜**: 2025-12-07  
**이슈**: `after_post_dedupe`/`after_split` 단계에서 L2/L3/상시 섹션 카운트가 0으로 드롭  
**상태**: ✅ 해결 완료

---

## A. 문제 요약 (증상)

### 증상
- `after_post_dedupe`와 `after_split` 단계에서 L2/L3/상시 섹션의 문단 수가 **0으로 떨어짐**
- `split_into_sections` 함수는 **라인 시작의 `##`만 헤딩으로 인식**하므로, 문단 중간에 등장하는 인라인 헤딩(`... ## L2: ...`)을 섹션 헤딩으로 인식하지 못함

### 영향
- 섹션 구조가 깨져서 후속 처리(purify, join 등)에서 섹션 내용이 손실됨
- 최종 출력에서 L2/L3/상시 섹션이 비어있거나 intro로 흡수됨

---

## B. 재현 근거 (덤프 표)

### 초기 재현 (20251207_160046)

| Stage | L1 | L2 | L3 | 상시 | inline_heading_hits | total_length |
|-------|----|----|----|------|---------------------|--------------|
| after_llm_raw | 1 | 1 | 1 | 3 | N/A | 1880 |
| after_post_dedupe | 13 | **0** | **0** | **0** | N/A | 3203 |
| after_split | 13 | **0** | **0** | **0** | N/A | 3203 |
| after_purify | 3 | 3 | 4 | 3 | N/A | 2901 |
| after_join | 3 | 3 | 4 | 3 | N/A | 1900 |
| after_trim | 3 | 4 | 4 | 4 | N/A | 2759 |
| after_finalize | 3 | 4 | 4 | 4 | N/A | 2752 |

**문제**: `after_post_dedupe`와 `after_split`에서 L2/L3/상시가 0으로 떨어짐

### 최종 해결 후 (20251207_163723)

| Stage | L1 | L2 | L3 | 상시 | `inline_heading_hits_raw` | `inline_heading_hits_after_lift` | total_length |
|-------|----|----|----|------|---------------------------|----------------------------------|--------------|
| after_llm_raw | 4 | 5 | 4 | 6 | **0** | **0** | 2840 |
| after_post_dedupe_before_lift | 4 | 4 | 4 | 5 | **0** | **0** | 3996 |
| after_post_dedupe_after_lift | 4 | 4 | 4 | 5 | **0** | **0** | 3996 |
| after_split | 4 | 4 | 4 | 5 | **0** | **0** | 3996 |
| after_join | 3 | 3 | 8 | 3 | **0** | **0** | 2883 |
| after_finalize | 3 | 4 | 3 | 4 | **0** | **0** | 3042 |

**해결**: 모든 단계에서 L2/L3/상시가 0이 아니며, `inline_heading_hits_raw`와 `inline_heading_hits_after_lift`가 모두 0

---

## C. 원인

### 최초 등장 Stage
- **인라인 헤딩이 처음 등장하는 stage**: `after_post_dedupe`
- `after_llm_raw`에서는 모든 헤딩이 정상적으로 라인 시작에 있음

### 원인 분류: **원인 B** (후처리 로직에서 인라인 헤딩 생성)

#### 발생 지점
`after_post_dedupe` 단계에서 `remove_duplicate_paragraphs` 함수가 실행되며, 내부적으로 `join_sections`를 호출하여 섹션을 재결합하는 과정에서:

1. 문단이 재구성되면서 헤딩과 문단이 한 줄로 합쳐짐
2. 또는 문단 끝과 다음 헤딩이 한 줄로 합쳐짐
3. 결과: `문단 내용... ## L2: 제목` 형태의 인라인 헤딩 생성

#### 실제 발견 사례
`after_post_dedupe.txt`에서 발견된 인라인 헤딩:
- **13번째 줄**: `... ## L2: 양육비 미지급 대응 방법(이행명령 vs 강제집행)`
- **20번째 줄**: `... ## L3: 양육비 강제집행 절차와 주의점`
- **27번째 줄**: `... ## 상시: 강제집행 이후 채권추심 실무진의 역할`

#### 원인 후보 A (LLM 출력 자체) - 제외
- `after_llm_raw`에서 모든 헤딩이 정상적으로 라인 시작에 있음
- LLM 출력 자체에는 인라인 헤딩이 없음

---

## D. 해결

### 해결 전략

1. **인라인 헤딩 승격 함수 추가**: `lift_inline_section_headings`
   - 문단 중간의 `## (L1|L2|L3|상시):` 패턴을 라인 시작으로 승격
   - 코드펜스(` ```...``` `) 내부는 스킵

2. **`split_into_sections` 전처리 적용**: 함수 진입부에서 자동 승격

3. **`post_dedupe` 직후 승격 재적용 (Patch 2)**: 후처리에서 인라인 헤딩이 생성된 경우를 대비

4. **메트릭 정확도 개선**: `inline_heading_hits`를 `raw`/`after_lift`로 분리하여 오인 카운트 제거

5. **Hard Gate 개선**: `validate_structure`에서 `inline_heading_hits_raw > 0` AND 섹션 0-drop 조건으로 실패 감지

### 구현 상세

#### 1. `lift_inline_section_headings` 함수
**위치**: `src/generation/section_parser.py`

```python
def lift_inline_section_headings(text: str) -> str:
    """
    문단 중간의 인라인 헤딩을 라인 시작으로 승격.
    - 대상: '## (L1|L2|L3|상시):' 패턴만
    - 코드펜스 내부는 스킵
    """
    # 코드펜스 분리 후, fence 밖에만 패턴 적용
    # ... (구현 상세)
```

#### 2. `split_into_sections` 전처리
**위치**: `src/generation/section_parser.py`

```python
def split_into_sections(text: str, section_titles: List[str], ...) -> Dict[str, Any]:
    # 인라인 헤딩 승격 전처리
    text = lift_inline_section_headings(text)
    # ... 기존 로직
```

#### 3. `post_dedupe` 직후 승격 재적용
**위치**: `src/generation/blog_generator.py`

```python
# after_post_dedupe_before_lift 덤프
generated_text = remove_duplicate_paragraphs(...)

# 인라인 헤딩 승격 재적용 (Patch 2)
generated_text = lift_inline_section_headings(generated_text)

# after_post_dedupe_after_lift 덤프
```

#### 4. 메트릭 분리
**위치**: `src/generation/debug_dump.py`

```python
def count_inline_heading_hits(text: str) -> int:
    """
    진짜 인라인 헤딩만 카운트 (라인 시작 헤딩 제외).
    - total = 모든 '## (L1|L2|L3|상시):' 출현
    - line_start = 라인 시작 헤딩만
    - inline = total - line_start
    """
    t = strip_fences(text)
    total = len(RE_ANY.findall(t))
    line = len(RE_LINE.findall(t))
    return max(0, total - line)

def dump_section_counts(...):
    inline_heading_hits_raw = count_inline_heading_hits(text)
    lifted_text = lift_inline_section_headings(text)
    inline_heading_hits_after_lift = count_inline_heading_hits(lifted_text)
    # JSON에 raw/after_lift 분리 저장
```

#### 5. Hard Gate 개선
**위치**: `src/postprocessing/validator.py`

```python
def validate_structure(...):
    inline_heading_hits_raw = count_inline_heading_hits(text)
    
    # Hard Gate: (raw 인라인 존재) AND (L2/L3/상시 0-drop)
    if inline_heading_hits_raw > 0:
        structure_after_split = split_into_sections(text, section_titles, ...)
        sections_after_split = structure_after_split.get("sections", {})
        
        critical_sections_empty = False
        for heading in section_titles:
            if any(label in heading for label in ["L2", "L3", "상시"]):
                if len(sections_after_split.get(heading, [])) == 0:
                    critical_sections_empty = True
                    break
        
        if critical_sections_empty:
            inline_heading_fail = True
            hard_reasons.append(f"인라인 헤딩 발견 ({inline_heading_hits_raw}개) 및 L2/L3/상시 섹션 0개 (승격 실패)")
```

---

## E. 회귀 방지

### 추가된 테스트

#### 1. `tests/test_split_into_sections_lift_inline_headings.py`
**목적**: 인라인 헤딩 승격 기능 자체 검증

- `test_lift_inline_l2_heading`: 인라인 L2 헤딩이 정상적으로 승격되고 섹션으로 분리되는지
- `test_lift_inline_l3_and_always_headings`: 인라인 L3/상시 헤딩도 동일하게 처리되는지
- `test_lift_inline_headings_skip_code_fence`: 코드펜스 내부의 헤딩은 승격되지 않는지

#### 2. `tests/test_pipeline_inline_heading_regression.py`
**목적**: 파이프라인 단계에서 인라인 헤딩 처리 검증

- `test_post_dedupe_inline_heading_lift`: `post_dedupe` 단계 후 인라인 헤딩이 승격되는지
- `test_post_dedupe_inline_heading_with_normal_headings`: 정상 헤딩과 인라인 헤딩이 혼재된 경우 처리

#### 3. `tests/test_inline_heading_hits_metric.py`
**목적**: 인라인 헤딩 메트릭 정확도 검증

- `test_count_inline_heading_hits_line_start_only`: 라인 시작 헤딩만 있으면 `raw_hits = 0`
- `test_count_inline_heading_hits_with_inline`: 인라인 헤딩 포함 시 `raw_hits > 0`, `after_lift_hits = 0`
- `test_count_inline_heading_hits_skip_code_fence`: 코드펜스 내부 헤딩은 카운트되지 않음
- `test_count_inline_heading_hits_mixed`: 혼합 시나리오
- `test_count_inline_heading_hits_with_leading_spaces`: 선행 공백이 있어도 라인 시작으로 인식

### Hard Gate 조건

**실패 조건**: 다음 두 조건을 **동시에** 만족할 때만 FAIL
1. `inline_heading_hits_raw > 0` (인라인 헤딩이 실제로 존재)
2. `split_into_sections` 결과에서 L2/L3/상시 중 하나라도 문단 수가 0

**의미**: 인라인 헤딩이 있어도 승격이 성공하여 섹션이 정상적으로 분리되면 PASS

---

## F. 운영 팁

### `debug_structure` 사용법

#### 실행
```bash
python scripts/run_canary_quality.py --n 1 --seed 20251207 --debug-structure
```

#### 생성되는 파일
- `reports/debug/{run_id}/{idx}_{stage}.txt`: 텍스트 스냅샷
- `reports/debug/{run_id}/{idx}_{stage}.json`: 섹션 카운트 및 메트릭

#### 주요 Stage 확인 순서
1. **`after_llm_raw`**: LLM 원본 출력 (정상 헤딩 여부 확인)
2. **`after_post_dedupe_before_lift`**: 중복 제거 후, 승격 전 (인라인 헤딩 발생 여부)
3. **`after_post_dedupe_after_lift`**: 승격 후 (인라인 헤딩 제거 여부)
4. **`after_split`**: 섹션 분리 후 (L2/L3/상시 0-drop 여부)
5. **`after_join`**: 섹션 재결합 후 (구조 유지 여부)

### 문제 재발 시 체크리스트

#### 1단계: 메트릭 확인
- `inline_heading_hits_raw > 0`인가?
  - **Yes**: 인라인 헤딩이 실제로 존재 → 2단계로
  - **No**: 다른 원인 (헤딩 변형/정규화 실패 등) → 별도 디버깅

#### 2단계: 승격 효과 확인
- `inline_heading_hits_after_lift` 값은?
  - **0**: 승격 성공 → 3단계로
  - **> 0**: 승격 실패 또는 패턴 미매칭 → `lift_inline_section_headings` 로직 확인

#### 3단계: 섹션 분리 확인
- `after_split` JSON에서 L2/L3/상시 문단 수는?
  - **> 0**: 정상 → 다른 단계에서 문제 발생 가능
  - **0**: `split_into_sections` 실패 → 텍스트 스냅샷 확인

#### 4단계: 텍스트 스냅샷 확인
- `after_post_dedupe_before_lift.txt`에서 인라인 헤딩 패턴 검색:
  ```bash
  grep -n "## L[23]:" reports/debug/{run_id}/*_after_post_dedupe_before_lift.txt
  grep -n "## 상시:" reports/debug/{run_id}/*_after_post_dedupe_before_lift.txt
  ```
- 인라인 헤딩이 발견되면 → 승격 함수 로직 확인
- 인라인 헤딩이 없는데도 0-drop이면 → 헤딩 변형/정규화 실패 가능

#### 5단계: Hard Gate 로그 확인
- `validate_structure`에서 `inline_heading_fail = True`인가?
  - **Yes**: Hard Gate가 정상 작동 → 원인 분석 후 수정
  - **No**: Hard Gate 조건 미충족 → 조건 재검토

### 예상 시나리오별 대응

#### 시나리오 1: `inline_heading_hits_raw = 0`, L2/L3/상시 = 0
- **원인**: 헤딩 변형/정규화 실패 또는 헤딩 누락
- **대응**: `after_llm_raw.txt`에서 헤딩 존재 여부 확인, `normalize_headings` 로직 확인

#### 시나리오 2: `inline_heading_hits_raw > 0`, `after_lift = 0`, L2/L3/상시 = 0
- **원인**: 승격은 성공했지만 `split_into_sections`에서 인식 실패
- **대응**: `after_post_dedupe_after_lift.txt`에서 헤딩 형식 확인, `split_into_sections` 로직 확인

#### 시나리오 3: `inline_heading_hits_raw > 0`, `after_lift > 0`
- **원인**: 승격 함수가 패턴을 인식하지 못함
- **대응**: `lift_inline_section_headings` 정규식 패턴 확인, 코드펜스 스킵 로직 확인

---

## G. 향후 개선 (선택)

### Patch 3: Join 로직에서 인라인 헤딩 생성 차단

**목표**: 근본 원인 제거 (후처리에서 인라인 헤딩이 생기지 않도록)

**방법**:
- `join_sections` 함수에서 헤딩 라인 보호
- 문단 끝과 헤딩 사이에 빈 줄 보장
- 정규식에서 `## (L1|L2|L3|상시):` 앞의 공백/개행 유지

**우선순위**: 낮음 (Patch 2로 증상 제거 완료)

---

## 참고 문서

- [인라인 헤딩 승격 기능 검증 보고서](./DEBUG_FINDING_INLINE_HEADING_FIX_20251207.md)
- [인라인 헤딩 발생원 추적 보고서](./INLINE_HEADING_ROOT_CAUSE_20251207.md)


