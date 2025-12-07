"""
Generation Settings (Pydantic BaseSettings)

공개 API:
- GenerationSettings: 설정 클래스 (환경변수 지원)
"""
from typing import ClassVar, Dict, List, Literal, Set, Tuple
from pydantic_settings import BaseSettings

from ..section_templates import ENFORCEMENT_OUTLINE


class GenerationSettings(BaseSettings):
    """블로그 생성 설정 (환경변수 지원)"""
    
    # 생성 모드: "fast" = 빠른 초안용, "quality" = 완전 검증 파이프라인
    speed_mode: Literal["fast", "quality"] = "quality"
    
    # 광고 용어 목록
    ad_terms: List[str] = [
        "보장",
        "100%",
        "절대",
        "무조건",
        "확실하게",
        "최저가",
        "전액 환불",
        "강력히",
        "원칙적으로 반드시",
    ]
    
    # 연결어 시퀀스
    connective_sequence: List[str] = [
        "먼저",
        "다음으로",
        "그래서",
        "따라서",
        "다만",
        "특히",
        "결국",
        "한편",
        "그 때문에",
    ]
    
    # 예외 전화번호 (제거하지 않을 번호)
    exempt_hotlines: Set[str] = {"1800-9263"}
    
    # 길이 타겟
    min_length: int = 1900
    max_length: int = 2300
    min_paragraphs_per_section: int = 3
    max_paragraphs_per_section: int = 5
    
    # L2 분기 규칙 문구
    l2_branching_phrase: str = (
        "무응답이나 분쟁이 작다면 지급명령을 신청하세요. "
        "그러나 쟁점이 뚜렷하거나 반발이 예상된다면 소송 절차를 시작하는 것이 좋습니다."
    )
    
    # 중복 제거 설정
    dedupe_ngram_size: int = 3
    dedupe_sim_threshold: float = 0.8
    
    # 정규식 패턴 (성능 최적화용)
    heading_line_pattern: str = r'^(?:##\s+|L[123]:|상시:)'
    section_label_pattern: str = r'(?m)^(?:##\s*)?(L[123]|상시)\s*:\s*(.*)$'
    
    # 정규 헤딩 (파서용 앵커 - 동적 제목과 무관하게 고정)
    # 주의: 프롬프트에는 동적 제목을 사용하되, 파서는 이 정규 헤딩으로 매칭
    canon_headings: List[str] = ENFORCEMENT_OUTLINE.copy()
    
    SLOT_ORDER: ClassVar[Tuple[str, ...]] = ("L1", "L2", "L3", "ALWAYS")
    
    # 키워드 라우팅 (오탐 정리용) - 하위호환 유지
    l3_keywords: List[str] = ["급여", "예금", "압류", "집행", "부동산", "배당", "집행명령", "확정"]
    
    # 섹션별 키워드 정의 (양방향 라우팅/정규화 공용)
    # P1 패치: 복합어·동의어 확장으로 민감도 강화
    l1_keywords: List[str] = [
        "증거 고정", "증거보전", "증거 확보", "증거 수집", "증거 정리",
        "자료 준비", "자료 정리", "증빙 자료", "계약서", "송금 내역", "거래 내역",
        "내용증명", "내용증명 발송", "녹취", "통화 기록", "메신저 기록",
        "가압류", "가압류 신청", "가압류 준비",
        "가처분", "가처분 신청",
        "보전", "보전 준비", "보전 조치",
        "시효 중단", "소멸시효", "시효 관리",
        "초기 점검", "초기 대응", "사전 조치",
        "재산 조사", "재산 점검", "재산 확인", "재산 현황", "자산 조사",
        "재산 명시", "재산조회 신청", "현장 확인", "사해행위 단서"
    ]
    l2_keywords: List[str] = [
        "지급명령", "지급명령 신청", "지급명령서",
        "이의신청", "이의",
        "소송", "본안소송", "소장", "소송 절차",
        "청구취지", "분쟁", "쟁점", "반발", "무응답"
    ]
    always_keywords: List[str] = [
        "송달", "송달 보완", "재송달",
        "반송", "반송 통지",
        "주소보정", "보정명령", "보정",
        "특별송달", "야간송달", "공시송달", "공시",
        "리스크", "송달 리스크"
    ]
    
    _slot_negative_keywords: ClassVar[Dict[str, List[str]]] = {
        "L1": ["송달", "반송", "공시", "야간", "특별", "배당", "압류", "집행", "집행명령", "강제집행"],
        "L2": ["송달 반송", "공시송달", "배당"],
        "L3": ["송달", "반송", "공시"],
        "ALWAYS": ["급여", "예금", "압류", "배당", "집행", "집행명령", "강제집행"],
    }

    # 라우팅 우선 토큰 (동점 해소용)
    l1_priority_tokens: List[str] = ["증거", "내용증명", "보전", "가압류", "가처분", "시효 중단", "초기 대응"]
    always_priority_tokens: List[str] = ["송달", "반송", "특별송달", "야간송달", "공시송달", "주소보정"]

    _slot_fallback_paragraphs: ClassVar[Dict[str, List[str]]] = {
        "L1": [
            "채권자는 계약서, 송금 내역, 대화 기록 등 증빙 자료를 먼저 정리해 두어야 이후 절차에서 주장에 힘을 실을 수 있습니다.",
            "채무자의 재산 현황을 파악하기 위해 등기부등본, 차량등록원부, 사업자 등록정보를 확인해 두면 강제집행 단계의 시간을 줄일 수 있습니다.",
            "내용증명 발송과 같은 사전 조치는 분쟁 사실을 공식적으로 남기는 역할을 하므로 초기에 준비해 두는 것이 안전합니다.",
            "시효 중단이 필요한지 여부를 판단하기 위해 채권 발생일과 중단 사유를 정리한 연표를 만들어 두면 대응 전략을 조정하기 쉽습니다."
        ],
        "L2": [
            "무응답이 지속되고 채권액이 명확하다면 지급명령이 신속한 대응이지만, 쟁점이 복잡하면 소송을 염두에 두고 이의 가능성을 검토해야 합니다.",
            "분쟁이 예상되는 사건이라면 소장을 준비하면서 주장과 증거를 체계적으로 정리하고, 필요 시 변호사의 자문을 받아 전략을 세워야 합니다.",
            "지급명령 선택 시에는 상대방의 이의 기간과 송달 상황을 체크하고, 소송을 선택한다면 증거개시 계획과 증인 전략을 함께 세워야 합니다."
        ],
        "L3": [
            "강제집행 신청 전에는 채무자의 급여 및 예금 계좌를 우선 조회하고, 압류 가능 범위를 확인해 실익 있는 집행 순서를 정해야 합니다.",
            "급여·예금 집행 후에도 회수가 부족하다면 부동산, 차량, 임대보증금 등 다른 자산으로 집행 대상을 확대할 계획을 세워야 합니다.",
            "압류 결정이 내려지면 채무자 재산의 이동을 차단하기 위해 금융기관 통지를 병행하고, 필요한 경우 부동산 가압류 연계도 검토해야 합니다."
        ],
        "ALWAYS": [
            "송달이 반송되면 즉시 주소보정을 신청하거나 새로운 연락처를 확보해 절차 지연을 최소화해야 합니다.",
            "특별송달·야간송달을 활용하면 부재중인 채무자에게도 송달 성공률을 높일 수 있으며, 모든 방법이 실패하면 공시송달을 검토해야 합니다.",
            "주소보정 신청 시에는 주민등록 초본, 사업자등록증, 등기부 등 보조 자료를 함께 제출해 보정명령 재발을 예방해야 합니다."
        ],
    }
    _slot_outline_templates: ClassVar[Dict[str, List[str]]] = {
        "L1": [
            "채권 회수의 첫 단계는 증거와 자료를 빠짐없이 정리하는 일입니다. 계약서, 송금 내역, 카카오톡 및 통화 기록을 한 폴더로 묶어 두면 이후 지급명령이나 소송에서 주장과 입증을 한 번에 정리할 수 있습니다.",
            "시효가 임박했는지, 중단 조치가 필요한지 캘린더형 타임라인을 만들어 두세요. 채권 발생일·지연이자 계산표·재산 단서 메모를 같이 붙여 두면 실제로 절차를 착수할 때 시간을 줄일 수 있습니다.",
            "내용증명 발송, 재산조회 신청, 가압류 보전 같은 사전 조치를 미리 체크리스트로 적어 두면 ‘언제 어떤 순서로 움직일지’가 명확해집니다. 준비된 자료는 변호사 상담이나 집행팀과의 협업 속도를 결정짓습니다.",
        ],
        "L2": [
            "지급명령과 소송 중 어느 절차를 먼저 밟을지는 ‘분쟁 예상 여부’와 ‘증거 정리 상태’로 나뉩니다. 무응답이고 채권액이 명확하면 지급명령으로 집행권원을 확보하고, 반박이 예상되면 처음부터 소장을 준비해 본안 소송으로 가야 합니다.",
            "지급명령을 선택했다면 이의신청 기간(14일) 내 송달 성공이 핵심입니다. 주소보정 자료, 반송 대비 플랜, 이의 발생 시 소송 전환 계획을 같은 문단에서 정리해 두세요.",
            "소송이 유리한 사건이라면 청구취지·청구원인·증거목록을 미리 설계하고 변제계획을 반박할 자료를 모아야 합니다. 가압류나 가처분을 병행할지 여부도 이 단계에서 결정합니다.",
        ],
        "L3": [
            "강제집행 단계에서는 ‘어떤 재산부터 묶을지’가 핵심입니다. 급여·예금·국세환급금 등 반복성이 높은 자산부터 압류하고, 부족하면 부동산·차량·임대보증금 순서로 확대하는 전략을 설명해 주세요.",
            "압류·추심명령은 결정문을 받은 즉시 금융기관 통지, 배당요구, 채무자 통지 순으로 연결해야 효과가 높습니다. 집행관 일정, 송달증명 확보, 제3채무자 답변 기한까지 함께 안내하면 실무성이 살아납니다.",
            "회수 후에도 이행이 중단될 수 있으므로, 재압류 가능 기간과 시효 관리, 이탈 자산 추적 팁을 넣어 ‘효과와 리스크’를 균형 있게 설명해야 합니다.",
        ],
        "ALWAYS": [
            "상시 점검 섹션에서는 송달·주소보정·공시송달 절차를 한눈에 정리해야 합니다. 반송 사유별 대응서류(등기우편 영수증, 주민등록초본, 사업자등록증 등)를 표처럼 설명하면 독자가 바로 적용할 수 있습니다.",
            "특별송달·야간송달·공시송달을 언제 신청할 수 있고, 각 절차마다 필요한 자료가 무엇인지 안내해 주세요. 반송이 반복될 때는 송달료 추가 납부와 보정명령 대비 팁도 함께 언급합니다.",
            "집행 이후에는 주소·연락처·재산 변동을 상시로 모니터링해야 합니다. 내부 실무진이나 법무법인과 어떤 방식으로 커뮤니케이션하면 지연·기각 리스크를 줄일 수 있는지 제안해 주세요.",
        ],
    }
    _slot_keyword_thresholds: ClassVar[Dict[str, int]] = {
        "L1": 2,
        "L2": 2,
        "L3": 2,
        "ALWAYS": 2,
    }
    _slot_role_hints: ClassVar[Dict[str, str]] = {
        "L1": "초기 대응 단계입니다. 증거·자료 정리, 내용증명 발송, 재산 조사, 시효 관리 등 ‘지금 당장 준비해야 할 것’을 구체적으로 안내하세요.",
        "L2": "집행권원을 확보하는 분기점입니다. 지급명령 vs 소송 선택 기준을 첫 문장에서 제시하고, 각각 언제/어떻게 준비할지 절차와 주의점을 비교해 주세요.",
        "L3": "강제집행의 실제 진행과 효과를 설명합니다. 급여·예금·부동산 등 집행 수단별로 순서, 소요 기간, 회수 가능성, 실무 팁을 나눠 주세요.",
        "ALWAYS": "송달/주소보정/상시 대응 섹션입니다. 반송 시 대응, 특별·야간·공시송달, 보정명령 예방, 상시 점검 체크리스트 등을 안내하세요."
    }
    
    # 연결어로 시작하는 문단 감점용 - P0: 사용자 선호 반영 (또한/더불어 금지)
    connective_starters: List[str] = ["다음으로", "그리고", "또한", "더불어", "한편", "그래서", "즉", "결론적으로", "따라서"]
    
    # 금지 접속부사 (모든 문단에서 제거)
    forbidden_connectives: List[str] = ["또한", "더불어"]

    # 인트로 처리 정책: suppress | keep | append_to_outro
    intro_policy: str = "suppress"
    
    # 디버그 플래그: local_dedupe의 top_pairs 출력 활성화
    debug_dedupe: bool = False
    
    # 디버그 플래그: split_into_sections 결과 구조 덤프 활성화
    debug_structure: bool = False
    
    model_config = {
        "env_prefix": "GENERATION_",
        "case_sensitive": False
    }

    def _heading_slot_mapping(self) -> Dict[str, str]:
        mapping: Dict[str, str] = {}
        for idx, heading in enumerate(self.canon_headings):
            slot = self.SLOT_ORDER[idx] if idx < len(self.SLOT_ORDER) else self.SLOT_ORDER[-1]
            mapping[heading] = slot
        return mapping

    @property
    def section_keywords(self) -> Dict[str, List[str]]:
        """섹션별 키워드 매핑 (라우팅/정규화 공용)"""
        base = {
            "L1": self.l1_keywords,
            "L2": self.l2_keywords,
            "L3": self.l3_keywords,
            "ALWAYS": self.always_keywords,
        }
        mapping = self._heading_slot_mapping()
        return {heading: base.get(slot, []) for heading, slot in mapping.items()}

    @property
    def section_negative_keywords(self) -> Dict[str, List[str]]:
        mapping = self._heading_slot_mapping()
        return {heading: self._slot_negative_keywords.get(slot, []) for heading, slot in mapping.items()}

    @property
    def section_fallback_paragraphs(self) -> Dict[str, List[str]]:
        mapping = self._heading_slot_mapping()
        return {heading: self._slot_fallback_paragraphs.get(slot, []) for heading, slot in mapping.items()}

    @property
    def section_role_hints(self) -> Dict[str, str]:
        mapping = self._heading_slot_mapping()
        return {heading: self._slot_role_hints.get(slot, "") for heading, slot in mapping.items()}

    @property
    def section_outline_templates(self) -> Dict[str, List[str]]:
        mapping = self._heading_slot_mapping()
        return {heading: self._slot_outline_templates.get(slot, []) for heading, slot in mapping.items()}

    @property
    def section_keyword_thresholds(self) -> Dict[str, int]:
        mapping = self._heading_slot_mapping()
        return {heading: self._slot_keyword_thresholds.get(slot, 1) for heading, slot in mapping.items()}

