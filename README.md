# 헤이트슬롭 통합 업무 관리 MVP

행사·문서·교육 자료·재무·채용 기록을 승인 사용자가 함께 탐색하는 로컬 Django 서비스다. Django 템플릿으로 로그인·목록·검색·상세 화면을 제공하며, OpenAI API를 사용하는 출처 기반 통합 AI 서버를 추가했다. 회고·질문·명시된 후속 행동은 원문 인용으로 요약하고 재무 금액은 기존 정수 계산으로 확인한다. [AI 설정·평가·UI 계약](docs/15-AI-에이전트.md)을 참고한다.

## 로컬 실행

Conda `hs`, Python 3.13, Django 5.2 LTS, SQLite를 사용한다. 원본 파일은 저장소에 포함하지 않으며 별도로 전달받는다.

```powershell
conda activate hs
# hs가 없을 때만 conda env create -f environment.yml
conda env update -f environment.yml
if (!(Test-Path .env)) { Copy-Item .env.example .env }
$env:DJANGO_DB_PATH='docs/data/finance.sqlite3'
python manage.py migrate
python manage.py import_accounting --all --dry-run
python manage.py import_accounting --all
python manage.py import_accounting_sheets --dry-run
python manage.py import_accounting_sheets
python manage.py import_local_materials --dry-run
python manage.py import_local_materials
python manage.py prepare_mvp_users --allow-weak-password
python manage.py runserver
```

계정 준비 명령은 비밀번호를 숨김 입력으로 두 번 묻는다. **코드·명령행·문서에 실제 비밀번호를 넣지 않는다.** 이 명령은 로컬 DEBUG/SQLite에서 `noh`(CEO), `kim`(교육), `lee`(재무), `park`(운영) 네 계정만 생성·재설정한다. 다른 사용자와 자료·검토 상태는 삭제하지 않는다. 명시적인 `--allow-weak-password`는 이 네 계정의 로컬 시연용 예외이며 일반 회원가입 비밀번호 검증은 그대로다.

[로컬 서비스](http://127.0.0.1:8000/)에서 로그인 후 행사·문서·재무·허용된 채용 자료를 탐색한다. EVT-015는 전체 행사 중 대표 시연 예시다. 상세 기록에는 원본 상태·금액·지급 확인·기준일·출처를 구분해 표시한다. 문서는 Markdown을 읽기 좋게 변환하고, 의미 있는 EDU-ID/문서 ID는 표시하며 기술적 Notion ID·긴 출처는 접힌 추적 영역에 보존한다. 미확인 내부 참조와 첨부는 안전한 텍스트로 남긴다. 목록은 권한 적용 후 검색·25건씩 페이지 이동한다.

현재 PC에서는 원본을 등록한 `docs/data/finance.sqlite3`에 네 계정을 준비했고, 로컬 `.env`의 DJANGO_DB_PATH도 이 경로를 선택한다. 기존 `db.sqlite3`의 가상 자료와 기존 계정은 보존했다. 셸의 환경 변수가 `.env`보다 우선하므로 다른 터미널/DB에서 실행할 때 확인한다. Conda가 인식되지 않으면 Miniconda Prompt를 이용한다. 이 PC의 `C:/Users/samsung/miniconda3/envs/hs/python.exe`로도 실행을 확인했다.

원본 없이 구조만 실행할 때는 `DJANGO_DB_PATH`를 별도 가상 DB(예: `docs/data/demo.sqlite3`)로 지정하고 migrate 후 `seed_demo`를 사용한다. 부모 폴더는 먼저 생성한다. 실제 원본과 가상 seed는 같은 행사 ID에 섞지 않는다. 충돌 시 자동 삭제·덮어쓰지 않고 중단한다.

## 실제 확보·등록 범위

| 자료 | 현재 등록 | 한계 |
| --- | --- | --- |
| 행사 | 회계 EVT-ID 17개 중 공개 노션 9개 제목·기준일·상태 보강 | 나머지 8개는 원문 연결 미확인으로 ID 표시 유지 |
| 재무 | 정산 26 + 지급 요청 51 + 독립 거래 18 = 95건 | 예산 30개·거래 90건은 근거로 보존하며 중복 금액 행을 만들지 않음 |
| 재무 원본 시트 | 예산 상세 30 + 반기 요약 3 + 거래 90 + 정산 26 + 지급예정 51 + 권한기준 12 = 212행 | 별도 읽기 스냅샷. 통합 95건과 합산하지 않음. 권한기준·전사 요약도 승인 사용자 전체 조회 |
| 교육·지식 | 교육 문서 본문 54 + 세션 본문 49 = 103건 | 원문에 없는 행사 관계는 연결하지 않음. 예정·초안 포함 |
| 채용 | 가상 지원자 CSV 60건 | 모든 승인 사용자 조회. 결과를 자동 판단하지 않음 |
| 운영 문서 | 공개 목록 속성 36건, 그중 OPS-025~027 본문 3건 | 33건 본문 미확보. 행사 연결 36개 + 명시적 교육 연결 1개, 후속 확인 사항 2개 |

자료는 주최 측 가상 기업 원본이다. 전체 외부 노션·실습 저장소·증빙 본문을 수집한 서비스가 아니다. 반기별 재무 기준일은 원본 그대로이며 2026-11-26 이후 지급 여부는 추정하지 않는다. 교육·채용 원본에 개별 자료 기준일이 없으면 미기록으로 둔다. 데이터 연결·재실행·권한·제목 차이 등 자세한 커버리지는 [MVP 화면과 자료 범위](docs/11-MVP-화면과-자료범위.md)를 따른다.

문서의 GitHub 링크는 직접 명시와 관련 세션의 저장소를 구분한다. 직접 관계 38/103개, 관련 세션을 포함하면 89/103개 자료에서 하나 이상 확인된다. 교육 문서 54개 모두 간접 연결이 있고 17개는 복수 저장소다. 세션 14개는 미확인이며 관련 코드의 동일성·외부 저장소의 현재 접근성을 보장하지 않는다. 재무 화면의 시트별 이동 버튼과 반기별 계산 근거 토글은 제거했다. 기존 시트 URL과 필터는 유지하며 정렬은 검색과 분리해 선택 즉시 적용한다. 검색 조건과 잔액 계산은 보존한다.

## 회원가입과 권한

회원가입은 `/accounts/signup/`에서 아이디·이름·부서·비밀번호를 받는다. 신청 부서는 권한이 아니며 가입 계정은 역할 승인 전 업무 화면과 API가 403으로 차단된다. 신뢰된 로컬 운영자가 같은 DB에서 `python manage.py approve_user alice --role education`으로 실제 가입한 아이디의 역할을 명시한다. 기존 개인 계정 생성은 `create_demo_user`, 비밀번호 재설정은 `changepassword`를 사용한다.

2026-12-02 회의 확정에 따라 승인 사용자는 부서·역할과 관계없이 모든 행사·문서·재무·채용·권한기준과 전사 잔액을 조회한다. 로그인·가입 승인과 담당자 ID/역할에 따른 검토 상태 변경 권한은 서버에서 유지한다. 관리자 플래그만으로 업무 권한이 생기지 않는다. 로그아웃과 가입은 CSRF로 보호한다.

## 검증과 인계

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Python 3.13.15 / Django 5.2.19에서 전체 **141개 테스트 통과**. 인증·가입 승인·담당자 쓰기 제한, 재무 산술·누락/0·재실행/충돌, 원본 행사 보강·명시 관계·검토 상태 보존, 분리된 정렬 폼을 검증했다. 브라우저에서 검색 유지·즉시 금액 정렬, 잔액 유지·분류 버튼/토글 제거, EVT-015 제목·자료 5개·확인 사항 2개와 담당자 편집 제한, 본문 확보/미확보 표시를 확인했다. 테스트 계정 비밀번호는 저장소에 넣지 않는다.

- [재무 5개 시트·등록·권한·중복 집계 방지](docs/13-재무-시트-탐색.md)
- [문서 읽기 표시·참조·안전 처리](docs/12-문서-읽기-표시.md)
- [화면·자료 커버리지·로컬 계정 준비](docs/11-MVP-화면과-자료범위.md)
- [회원가입·로컬 승인](docs/10-회원가입과-로컬-승인.md)
- [재무 원본 등록](docs/09-재무-원본-등록.md)
- [공통 구조와 팀원 인계](docs/08-공통-기반-사용법.md), [API 계약](docs/07-API-규칙.md)
- [기획](plan.md), [협업 규칙](docs/06-팀-협업과-작업분담.md), [작업 지침](AGENTS.md)

팀원의 아카이브 디자인과 확인 사항 검토 화면을 공통 모델·권한 및 API에 연결했다. 행사 상세에서 지정된 담당자와 역할이 일치하면 상태를 저장할 수 있다. 팀원이 확인한 자료와 출처는 [운영·교육 자료 조사](docs/08-보현-업무자료-시연.md)를 참고한다. 미확보 운영 본문 33건과 행사 8개 연결, 자료 재배포 조건과 최종 통합 시연은 별도 확인이 필요하다. AI의 실제 구현·검색 방식·평가는 [통합 AI 에이전트](docs/15-AI-에이전트.md)에 분리해 기록한다.

기본 설정과 시연 계정 예외는 로컬용이며 외부 공개용이 아니다. `.env`, 키, 비밀번호, DB와 `docs/data/` 원본은 Git에 넣지 않는다. 이번 기준은 `suyoung`이며 main/bohyun 반영과 PR 검토는 별도다.

기본 재무 정렬은 지출·거래일 최신순이며 미기록은 마지막이다. 정산 사용일·실제 지급일·거래일을 구분하고 예정일을 지출일로 대입하지 않는다. 기준일 잔액과 승인 미지급 차감 잔액을 원본 요약·거래로 대조한다. 문서 목록에는 원본 유형 필터를 제공한다. [회의 정책·잔액 근거·팀원 통합](docs/14-회의-정책과-재무-기준.md)을 참고한다.

## 통합 AI 서버

로그인·승인·CSRF를 거치는 `POST /api/v1/ai/ask/`에 JSON question과 선택 document_id를 보낸다. 사용자 ID/역할은 서버의 로그인 세션에서 결정한다. UI 디자인은 팀원이 기존 화면 안에 연결한다. 기존 API는 유지한다.

로컬 `.env`에 OPENAI_API_KEY와 OPENAI_MODEL(기본 gpt-6-luna)을 설정한다. 선택 자료의 외부 전송을 허용한 경우에만 AI_EXTERNAL_DATA_APPROVED=1을 켠다. 키를 채팅·코드·커밋에 넣지 않는다. `python manage.py check_ai --check-api`로 본문 전송 없이 설정 모델 접근을 확인한다. 질문당 최대 모델 호출 1회·25초이며 실패하면 원문 근거와 명시적 실패 상태를 제공한다. 후속 행동을 자동 저장하거나 승인·결제하지 않는다.

서비스의 검색은 SQLite ID·키워드와 확인된 원문 링크다. Microsoft GraphRAG 시험은 별도이며 기존 교육 실습 저장소의 다른 데이터 인덱스를 사내 근거로 쓰지 않는다. `python manage.py evaluate_ai_retrieval park`는 원본이 등록된 로컬 DB에서 검색만 재검증하고 외부 호출·DB 수정을 하지 않는다. 금액·잔액은 모델 호출 없이 원본 값과 정수 대조 결과를 설명한다. 상세 제한·출처 구조·재현 절차와 실호출 결과는 [AI 구현 기록](docs/15-AI-에이전트.md)을 따른다.

## 행사·운영 자료 추가 등록

0006 마이그레이션 후 별도로 전달받은 `docs/data/operations-confirmed.json`을 `python manage.py import_event_materials --dry-run`으로 검증하고 같은 명령에서 `--dry-run`을 빼서 등록한다. 자동 계정 배정은 하지 않는다. 이 PC에서 원문 담당자와 일치하는 계정 배정은 `--operations-assignee park --education-assignee kim`으로 확인했다. 기존 검토·사용자·회계 자료를 보존하며 충돌 시 전체 중단한다. 스냅샷 형식·원본 근거·커버리지와 안전한 실행 순서는 [재무 화면·행사 원본 연결](docs/16-재무-화면과-행사-원본-연결.md)을 따른다.
