# 헤이트슬롭 통합 업무 관리 MVP

부서별 행사·문서·정산과 확인 사항을 연결해 역할별로 조회하는 로컬 웹 서비스다. 이 작업 사본은 `EVT-015`의 운영·교육 자료와 확인 사항 검토를 시연한다. AI 핵심 기능은 추후 결정한다.

## 시작 전 읽을 문서

- [MVP 범위와 권한](docs/05-MVP-방향과-기술.md)
- [팀 역할과 브랜치](docs/06-팀-협업과-작업분담.md)
- [API 규칙](docs/07-API-규칙.md)
- [Codex 작업 지침](AGENTS.md)

Conda 환경 `hs`, Python 3.13, Django 5.2 LTS, SQLite와 Django 템플릿을 사용한다. 로컬 환경 준비와 실행:

```powershell
conda env create -f environment.yml
conda activate hs
Copy-Item .env.example .env
python manage.py migrate
python manage.py runserver
```

이미 `hs` 환경이 있다면 새로 만들지 말고 환경을 확인한 뒤 `conda env update -f environment.yml`로 갱신한다. `conda` 명령이 인식되지 않으면 Miniconda Prompt를 사용하거나 Conda를 셸에 초기화한다. `.env`의 실제 환경 변수는 실행 시 읽으며, 셸에 이미 설정된 값이 우선한다. AI 키 이름은 제공사가 정해진 뒤 추가한다.

브라우저에서 `http://127.0.0.1:8000/`을 연다. [시연 안내](docs/08-보현-업무자료-시연.md)에서 로컬 로그인과 자료 초기화 방법을 확인할 수 있다. 기본 설정은 로컬 개발용이다. 외부 공개 전에 별도 비밀키, 운영 설정과 보안 검토가 필요하다.

`docs/data/`의 원본 자료는 Git에서 제외된다. 자료 공유와 재배포 조건은 별도로 확인한다. 비밀번호·API 키·로컬 DB는 저장소에 올리지 않는다.

최종 제출 전 실제 구현을 기준으로 해결한 문제, 핵심 기능, 실행 방법, AI와 5기 세션 주제 적용, 시연 순서를 갱신한다.
