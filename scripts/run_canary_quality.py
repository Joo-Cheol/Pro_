#!/usr/bin/env python3
"""
캐나리 품질 테스트 스크립트

사용법:
    python scripts/run_canary_quality.py --n 20 --style S2
"""

import json
import sys
from datetime import datetime
from pathlib import Path
import argparse

# 프로젝트 루트를 Python 경로에 추가
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.generation.blog_generator import generate_blog_post
from src.generation.config.settings import GenerationSettings
from src.postprocessing.validator import validate_full
from src.quality.ml_evaluator import evaluate_from_validator_result
from src.generation.section_templates import resolve_sections


def generate_post_with_ml_evaluation(
    topic: str,
    title: str = None,
    style: str = "S2",
    seed: int = 42,
    debug_structure: bool = False
) -> dict:
    """
    블로그 글 생성 + Validator + ML 평가기 통합
    
    Args:
        topic: 주제
        title: 제목 (None이면 topic 사용)
        style: 스타일 (S1/S2)
        seed: 랜덤 시드
        debug_structure: split_into_sections 결과 구조 덤프 활성화 여부
        
    Returns:
        {
            "topic": str,
            "title": str,
            "style": str,
            "text": str,
            "validator": dict,
            "ml": dict,
        }
    """
    if title is None:
        title = topic
    
    # GenerationSettings 생성
    settings = GenerationSettings(
        speed_mode="quality",  # 캐나리는 실전과 동일한 QUALITY 모드 사용
        debug_structure=debug_structure,
    )
    
    # 1) 블로그 글 생성
    print(f"\n[생성] {topic}")
    result = generate_blog_post(
        topic=topic,
        title=title,
        settings=settings,
        persist_dir="data/chroma",
        collection_name="preprocessed_chunks",
    )
    
    # 생성된 텍스트 추출
    if isinstance(result, dict):
        # generate_blog_post는 "generated_text" 키를 사용
        text = result.get("generated_text", result.get("content", result.get("text", "")))
    else:
        text = str(result)
    
    if not text:
        print(f"  ⚠️  텍스트 생성 실패")
        return {
            "topic": topic,
            "title": title,
            "style": style,
            "text": "",
            "validator": {"error": "생성 실패"},
            "ml": {"error": "생성 실패"},
        }
    
    # 2) Validator 적용 (새로운 validate_full 사용)
    print(f"  [검증] Validator 적용 중...")
    section_titles = resolve_sections(f"{topic} {title}")
    
    # Evidence 추출 (result에서)
    evidence = []
    if isinstance(result, dict):
        # result에서 evidence 정보 추출 시도
        evidence_list = result.get("evidence", result.get("reranked", []))
        for item in evidence_list:
            if isinstance(item, dict):
                evidence.append({
                    "article_id": item.get("metadata", {}).get("article_id", ""),
                    "text": item.get("text", item.get("chunk", {}).get("page_content", ""))[:900]
                })
    
    validator_result = validate_full(
        text=text,
        evidence=evidence,
        section_titles=section_titles,
        topic=topic
    )
    
    # 3) ML 평가기 적용
    print(f"  [ML 평가] ML 평가기 적용 중...")
    try:
        ml_result = evaluate_from_validator_result(
            validator_result=validator_result,
            text=text,
            topic=topic,
            threshold_auto=0.75,  # quality_score 자동 배포 기준
            threshold_manual=0.65,  # quality_score 수동 검토 기준
        )
    except Exception as e:
        print(f"  ⚠️  ML 평가 실패: {e}")
        ml_result = {
            "error": str(e),
            "prob_deploy": 0.0,
            "recommendation": "error"
        }
    
    return {
        "topic": topic,
        "title": title,
        "style": style,
        "text": text,
        "validator": validator_result,
        "ml": ml_result,
    }


def main():
    parser = argparse.ArgumentParser(description="캐나리 품질 테스트")
    parser.add_argument("--n", type=int, default=10, help="생성할 포스트 개수")
    parser.add_argument("--style", type=str, default="S2", help="스타일 (S1/S2)")
    parser.add_argument("--seed", type=int, default=20251117, help="랜덤 시드 시작값")
    parser.add_argument("--topics-file", type=str, help="토픽 파일 경로 (CSV 형식: title,topic,style)")
    parser.add_argument("--debug-structure", action="store_true", help="split_into_sections 결과 구조 덤프 활성화")
    args = parser.parse_args()
    
    # 토픽 파일이 제공되면 파일에서 읽기
    topics = []
    if args.topics_file:
        topics_file = Path(args.topics_file)
        if topics_file.exists():
            print(f"토픽 파일 읽기: {topics_file}")
            with open(topics_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        parts = [p.strip() for p in line.split(",")]
                        if len(parts) >= 2:
                            title = parts[0]
                            topic = parts[1]
                            style = parts[2] if len(parts) > 2 else args.style
                            topics.append((topic, title, style))
            print(f"  {len(topics)}개 토픽 로드됨")
        else:
            print(f"⚠️  토픽 파일을 찾을 수 없습니다: {topics_file}")
            return
    
    # 토픽 파일이 없으면 기본 토픽 리스트 사용
    if not topics:
        # 테스트용 토픽 리스트
        topics = [
        "양육비 미지급, 어떻게 진행할까",
        "보정명령, 무엇을 어떻게 내야 하나",
        "감치 신청, 언제 가능한가",
        "전부명령 절차 핵심",
        "추심명령 신청 전 준비",
        "임대차 보증금 반환, 소송 전 체크할 것들",
        "채권추심, 어떤 기준으로 검토하면 좋을까",
        "행정심판 제기 전 준비사항",
        "과태료 이의제기, 언제·어떻게 해야 할까",
        "개인회생 신청 전 점검 리스트",
        "가압류 신청 절차와 주의사항",
        "가처분 신청, 언제 필요한가",
        "지급명령 신청 전 확인사항",
        "소송 전 증거 수집 방법",
        "강제집행 절차 개요",
        "채권자 회생 절차 이해하기",
        "파산 신청 절차와 효과",
        "조정 신청 전 알아야 할 것",
        "중재 신청 절차",
        "조정 전화 상담 활용법",
    ]
    
    topics = topics[:args.n]
    
    # 출력 디렉토리 생성
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = Path("reports") / "canary"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"canary_quality_{ts}.jsonl"
    
    print(f"📝 캐나리 테스트 시작")
    print(f"토픽 개수: {len(topics)}개")
    print(f"스타일: {args.style}")
    print(f"출력: {out_path}")
    print("=" * 60)
    
    results = []
    with out_path.open("w", encoding="utf-8") as f:
        for i, topic_item in enumerate(topics, start=1):
            # topic_item이 튜플이면 (topic, title, style), 아니면 문자열
            if isinstance(topic_item, tuple):
                topic, title, style = topic_item
            else:
                topic = topic_item
                title = None
                style = args.style
            
            print(f"\n[{i}/{len(topics)}] {topic}" + (f" / {title}" if title else ""))
            try:
                result = generate_post_with_ml_evaluation(
                    topic=topic,
                    title=title,
                    style=style,
                    seed=args.seed + i,
                    debug_structure=args.debug_structure
                )
                results.append(result)
                
                # JSONL 저장
                record = {
                    "topic": result["topic"],
                    "title": result.get("title", result["topic"]),
                    "style": result["style"],
                    "text": result["text"],
                    "validator": result["validator"],
                    "ml": result["ml"],
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                f.flush()
                
                # 간단 요약 출력
                validator = result["validator"]
                ml = result["ml"]
                print(f"  ✅ 생성 완료")
                print(f"     Validator: {'PASS' if validator.get('pass', False) else 'FAIL'} "
                      f"(카테고리: {validator.get('fail_category', 'N/A')})")
                if "ml" in result and "error" not in ml:
                    print(f"     ML: {ml.get('prob_deploy', 0.0):.3f} → {ml.get('recommendation', 'N/A')}")
                
            except Exception as e:
                print(f"  ❌ 오류 발생: {e}")
                import traceback
                traceback.print_exc()
                # 오류도 기록
                error_record = {
                    "topic": topic,
                    "error": str(e),
                }
                f.write(json.dumps(error_record, ensure_ascii=False) + "\n")
                f.flush()
    
    # 최종 요약
    print("\n" + "=" * 60)
    print("📊 캐나리 테스트 요약")
    print("=" * 60)
    
    if results:
        # SEMANTIC FAIL 비율
        semantic_fails = sum(1 for r in results if r.get("validator", {}).get("fail_category") == "SEMANTIC")
        print(f"\n✅ SEMANTIC FAIL: {semantic_fails}/{len(results)}개 ({semantic_fails/len(results)*100:.1f}%)")
        
        # ML 추천 분포
        recommendations = {}
        for r in results:
            if "ml" in r and "error" not in r["ml"]:
                rec = r["ml"].get("recommendation", "unknown")
                recommendations[rec] = recommendations.get(rec, 0) + 1
        
        print(f"\n📈 ML 추천 분포:")
        for rec, count in recommendations.items():
            print(f"   {rec}: {count}개")
        
        # Validator 통과율
        validator_passes = sum(1 for r in results if r.get("validator", {}).get("pass", False))
        print(f"\n✅ Validator 통과: {validator_passes}/{len(results)}개 ({validator_passes/len(results)*100:.1f}%)")
    
    print(f"\n✅ 캐나리 테스트 완료: {out_path}")


if __name__ == "__main__":
    main()

