# 헤이트슬롭 통합 업무 관리 MVP

행사·관련 문서·재무 기록을 역할에 맞게 조회하는 로컬 Django 서비스다. 공통 기반을 구현했으며, 운영·교육 자료의 실제 출처 연결과 확인 사항 화면은 후속 작업이다. AI 핵심 기능은 미결정이다.

## 로컬 실행

Conda `hs`, Python 3.13, Django 5.2 LTS, SQLite, Django 템플릿을 사용한다. 아래는 원본 없이 자체 작성한 가상 예시를 실행하는 흐름이다. **원본 재무 시연은 다음 절의 별도 DB 흐름을 사용한다.**

```powershell
conda env create -f environment.yml
conda activate hs
Copy-Item .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py create_demo_user noh --role ceo --display-name 노헤슬
python manage.py create_demo_user kim --role education --display-name 김헤슬
python manage.py create_demo_user lee --role finance --display-name 이헤슬
python manage.py create_demo_user park --role operations --display-name 박헤슬
python manage.py runserver
```

환경이 있으면 새로 만들지 말고 `conda env update -f environment.yml`로 갱신한다. `.env`가 이미 있으면 복사로 덮어쓰지 않는다. 셸 환경 변수가 `.env`보다 우선한다. Conda가 인식되지 않으면 Miniconda Prompt를 이용한다. 이 PC에서는 `C:/Users/samsung/miniconda3/envs/hs/python.exe`로도 실행을 확인했다.

계정 생성 명령은 비밀번호를 숨김 입력으로 두 번 묻고 Django 비밀번호 검증을 적용한다. 명령행 인수·코드·공유 파일에 비밀번호를 넣지 않는다. 이미 있는 계정은 변경하지 않는다. 비밀번호 재설정은 로컬에서 `python manage.py changepassword park`를 사용한다. 실명별 계정과 역할은 서버에서 지정한다. 로그인 화면에서 회원가입할 수 있으며 가입 계정은 역할 승인 전까지 업무 데이터를 조회할 수 없다. 역할 변경 화면은 없다. 관리자 플래그만으로 업무 권한이 생기지 않는다.

[로컬 서비스](http://127.0.0.1:8000/)에 로그인해 행사 목록 → `EVT-015` → 재무 상세 순서로 확인한다. CEO·재무는 전체, 교육·운영은 자기 부서 재무만 조회한다. 로그아웃은 CSRF가 적용된 POST다.

`seed_demo`는 **자체 작성한 가상 예시**다. `EVT-015`라는 기획상의 ID를 쓰지만, 실제 행사 원문이나 교육 자료의 관계를 검증한 결과가 아니다. 재무 ID도 실제 정산 ID 대신 `DEMO-CLM-*`를 쓴다. 48,000원·2026-11-26 승인·미지급은 기획 시나리오를 재현한 가상 행이다. 교육 행의 금액·상태는 미기록, 재무 행은 0원·지급 완료 예시다. 실제 지급 여부를 뜻하지 않는다. 출처 표시는 각 행에 저장한다.

`seed_demo`는 재실행해도 기존 검토 상태·사용자를 덮어쓰지 않는다. 같은 ID에 다른 출처가 있으면 중단한다. 가상 데이터와 실제 데이터는 별도 로컬 DB로 관리하는 것을 권장한다. `docs/data/`가 없어도 실행 가능하며, 원본 자동 수집은 없다. 전달받은 회계 XLSX의 대표 행사만 검증·등록하는 `import_accounting`을 제공한다.

## 원본 재무 시연

[재무 원본 등록 방법](docs/09-재무-원본-등록.md)에 따라 원본을 별도로 받고 `conda env update -f environment.yml`로 XLSX 읽기 의존성을 설치한다. 가상 DB를 보존하려면 다음을 같은 PowerShell에서 실행한다.

```powershell
$env:DJANGO_DB_PATH='docs/data/finance.sqlite3'
python manage.py migrate
python manage.py import_accounting --dry-run
python manage.py import_accounting
# 위 개인별 계정 생성 명령을 이 DB에서 실행하고 비밀번호를 직접 설정한다.
python manage.py runserver
```

기본 원본 경로는 `docs/data/original/회계_데이터_해커톤_참가자용.xlsx`다. `EVT-015`를 참조하는 정산·지급·독립 거래를 등록하고 예산·연결 거래는 근거로 보존한다. `CLM-2026-H2-002`의 원본 `승인` 상태와 2026-11-26 기준 미지급을 구분해 제공한다. UI 변경 없이 기존 재무 API에 `source_details`를 추가했다. 원본에는 행사명·행사일·행사 상태가 없어 추정하지 않는다. 충돌·누락 시 덮어쓰지 않고 전체 취소하며 가상 seed와 같은 행사에 섞지 않는다.

## 회원가입으로 수동 테스트

`python manage.py migrate` 후 로그인 화면의 **회원가입** 또는 `/accounts/signup/`에서 아이디·이름·부서·비밀번호(확인 포함)를 입력한다. 가입한 부서는 신청 정보이며 권한이 아니다. 로그인은 가능하지만 역할 승인 전에는 업무 요청이 403으로 차단된다.

신뢰된 로컬 운영자가 서버와 같은 DB를 선택하고 `python manage.py approve_user alice --role education`으로 실제 가입한 아이디의 역할을 명시적으로 승인한다. 기존 시연 계정은 그대로 사용한다. 상세 절차와 테스트 방법은 [회원가입·로컬 승인](docs/10-회원가입과-로컬-승인.md)을 따른다.

## 검증

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

2026-12-01 확인: Python 3.13.15 / Django 5.2.19, 마이그레이션 적용, 가상 데이터 생성, 전체 테스트 54개 통과(공통 기반 21개 + 재무 원본 등록 18개 + 가입·승인 15개). 실제 로컬 HTTP 서버에서도 CSRF 포함 로그인·행사 목록/상세·부서별 재무 필터·다른 부서 직접 요청 404·POST 로그아웃을 확인했다. 검증용 임시 계정은 삭제했다. 테스트 비밀번호는 실행 중 무작위 생성하며 테스트 DB는 종료 후 제거된다.

## 팀원 인계

- [회원가입과 로컬 역할 승인](docs/10-회원가입과-로컬-승인.md)
- [공통 데이터 구조·사용 예·작업 경계](docs/08-공통-기반-사용법.md)
- [원본 재무 등록·한계와 검증](docs/09-재무-원본-등록.md)
- [실제 구현과 API 계약](docs/07-API-규칙.md)
- [기획과 권한](docs/05-MVP-방향과-기술.md), [협업 규칙](docs/06-팀-협업과-작업분담.md), [작업 지침](AGENTS.md)

전체 화면 UI·디자인, 확인 사항 목록·편집 화면, 실제 운영·교육 자료 정리와 출처 검증은 팀원이 이어서 맡는다. 기존 화면은 기능 확인을 위한 기반이다. 공통 모델·권한 함수·조회 및 검토 상태 PATCH는 준비되어 있다. 원본 재무의 대표 행사 연결은 확인했으며, 운영·교육 자료 연결과 자료 재배포 조건, AI 기능·모델·제공사·평가, 최종 행사 시연은 아직 확정·검증되지 않았다.

기본 설정은 로컬 개발용이며 외부 공개용이 아니다. `.env`, API 키, 비밀번호, `db.sqlite3`, 원본 `docs/data/`는 Git에서 제외한다. 공통 기반의 출발점은 `suyoung` 브랜치다. 팀원 브랜치에는 자동 반영되지 않으며, 소유자의 PR 검토와 공통 기준 반영 후 같은 기반에서 후속 작업을 시작한다.
