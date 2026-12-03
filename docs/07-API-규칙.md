# MVP 인터페이스 계약

이 문서는 두 브랜치의 공통 계약이다. 2026-12-01 공통 기반에서 아래 6개 경로를 구현했다. Django 서버 렌더링 화면이 기본이다. 아래 JSON API는 화면에서 비동기 요청이 필요할 때 사용하는 최소 공통 계약이며, 필요 없는 엔드포인트는 추가하지 않는다. AI API는 결정되지 않았다.

팀원 화면 통합: 행사 상세의 확인 사항은 기존 공통 모델·권한 필터와 PATCH를 사용한다. JavaScript를 사용할 수 없을 때는 CSRF를 적용한 `POST /events/{event_id}/actions/{action_id}/` 폼으로 같은 검토 상태를 변경한다. 담당 사용자와 승인된 역할이 모두 일치해야 하며, 다른 행사나 권한 밖 확인 사항은 404다. 검토 상태 확인은 업무 완료를 뜻하지 않는다.

## 공통 규칙

- 경로는 `/api/v1/`, URL 끝에 `/`를 사용한다. JSON은 UTF-8, `application/json`이다. 날짜는 `YYYY-MM-DD`, 시각은 시간대가 포함된 ISO 8601을 사용한다.
- 브라우저는 Django 세션 쿠키로 인증한다. API는 인증되지 않으면 리다이렉트나 HTML 로그인 페이지 대신 JSON `401`을 반환한다. 로그인·로그아웃 화면은 Django의 표준 세션 인증을 이용한다.
- POST 등 상태 변경 요청은 Django CSRF 보호를 적용한다. 권한은 서버에서 매 요청 검증하며, 관련 객체를 불러올 때부터 허용 범위로 제한한다.
- 식별자는 원본 ID를 그대로 사용한다. 금액은 원 단위 정수다. 미기록은 `null`이며 `0`, `false`, 빈 문자열이나 완료로 바꾸지 않는다. 날짜·상태에는 원본 기준일을 포함한다.
- 성공은 아래 형태를 사용한다. 목록은 객체를 `data` 배열에 넣으며 MVP에서는 페이지네이션을 강제하지 않는다.

```json
{"data": {"id": "EVT-015"}}
```

- 오류는 `{"error":{"code":"forbidden","message":"접근 권한이 없습니다."}}` 형태로 제공한다. `400` 입력 오류, `401` 미인증, `403` 금지, `404` 없는 대상, `405` 메서드 불가, `500` 서버 오류를 사용한다. 민감한 객체의 존재 자체를 숨길 필요가 있으면 해당 조회는 `404`를 사용하고 테스트에 명시한다. 내부 예외·비밀·제한된 필드를 응답에 포함하지 않는다.
- 응답 필드가 없는 것과 값이 미기록인 것을 구분한다. 금지된 자료는 빈 값으로 위장해 반환하지 않고 아예 포함하지 않는다.

## 자원과 접근

| 메서드·경로 | 목적 | 접근 |
| --- | --- | --- |
| `GET /api/v1/me/` | 현재 사용자 ID, 표시명, 역할 조회 | 승인 사용자 |
| `GET /api/v1/events/` | 접근 가능한 행사 목록 | 승인 사용자 |
| `GET /api/v1/events/{event_id}/` | 행사 기본 정보와 접근 가능한 관련 문서·확인 사항 | 승인 사용자 |
| `GET /api/v1/events/{event_id}/finance/` | 해당 행사와 연결된, 권한 범위 내 재무 기록 | 모든 승인 사용자 · 전체 부서 |
| `GET /api/v1/events/{event_id}/actions/` | 접근 가능한 행사 확인 사항 목록 | 승인 사용자 |
| `PATCH /api/v1/actions/{action_id}/` | 확인 사항 검토 상태 변경 | 해당 항목에 명시된 담당 사용자만 |

채용을 포함한 전체 자료는 승인된 모든 사용자가 조회한다. 세션의 유효한 Profile.role로 승인 여부를 판단하며 요청 인수로 역할을 바꾸지 않는다. 확인 사항 변경은 담당자 ID와 assigned_role이 모두 일치해야 한다. 채용 JSON·문서 쓰기·담당자 변경·회계 승인/지급 API는 추가하지 않는다.

## 공통 필드

- 현재 사용자: `id`(정수), `display_name`(문자열), `role`(`ceo`, `education`, `finance`, `operations`).
- 행사: `id`(예: `EVT-015`), `title`, `event_date`(날짜 또는 null), `status`(원본 상태 또는 null), `source_url`(URL 또는 null).
- 문서: `id`(원본 문서 ID), `title`, `department`(`education`, `finance`, `operations`), `document_date`(날짜 또는 null), `status`(원본 상태 또는 null), `source_url`(URL 또는 null). 확인된 관련 문서만 연결한다.
- 확인 사항: `id`(서비스 내 정수), `event_id`, `description`, `assignee_id`(사용자 ID 또는 null), `source_document_id`(원본 ID 또는 null), `source_excerpt`(문자열 또는 null), `review_status`(`unreviewed`, `confirmed`, `dismissed`). `confirmed`는 사람이 검토했다는 뜻이지 업무가 완료됐다는 뜻이 아니다.
- 재무: `id`(원본 정산·지급·거래 ID), `event_id`, `department`, `amount_krw`(정수 또는 null), `status`(원본 상태 또는 null), `as_of`(날짜 또는 null), `budget_id`(원본 ID 또는 null), `source_type`(예: `claim`), `source_reference`(출처 또는 null). 각 필드의 원천과 기준일을 보존한다.

행사 상세 `data`는 행사 필드와 `documents` 배열, `actions` 배열을 포함한다. 재무는 별도 경로에서만 반환한다. 목록 및 상세에서 같은 객체는 동일한 필드와 의미를 사용한다.

## 상태 변경 예시

`PATCH /api/v1/actions/42/` 요청 본문:

```json
{"review_status":"confirmed"}
```

허용 값 외의 필드·상태는 `400`이다. 성공 시 갱신된 확인 사항을 `data`로 반환한다. 읽기와 상태 변경은 분리하며 원본 문서는 수정하지 않는다. 동일 상태의 재요청은 같은 상태를 반환한다.

## 검증 사례

- 미인증 GET API는 401, 미승인 계정은 403이다. 승인된 네 역할은 모든 부서의 같은 자료를 조회한다.
- 운영 사용자도 다른 부서 재무·문서·채용을 목록/상세/검색/API/연결 근거에서 조회한다.
- 교육·재무 사용자도 채용을 조회하지만 다른 담당자의 검토 상태를 변경하지 못한다.
- CSRF 없는 변경 요청, 유효하지 않은 상태, 존재하지 않는 ID에 대한 응답을 확인한다.
- 원본의 지급 전과 미기록을 각각 유지하고 2026-11-26 기준임을 표시한다.


## 공통 기반 구현과 계약 보완 (2026-12-01)

- 표의 6개 경로를 구현했다. 행사·문서·확인 사항 조회는 팀원 화면에서 사용할 공통 인터페이스이며, 확인 사항 화면은 후속 작업이다. 재무 조회는 행사 재무 GET으로 분리하며 행사 기본 응답에는 포함하지 않는다.
- 원본 미기록 규칙에 맞게 재무 `amount_krw`, `status`, `as_of`의 nullable 표현을 명시했다. 기존 상단의 null 규칙을 구체화한 것으로, 클라이언트는 0·완료로 기본값을 넣지 않는다. 실제 등록 시 확인된 기준일은 반드시 보존한다.
- 행사·문서·재무 응답에 출처 보존용 `source_reference`, `as_of`, `source_url`을 일관되게 포함한다(각각 문자열/날짜/URL 또는 null). 기존 필드를 삭제하지 않는 추가다. 관련 원본 상태도 미기록이면 null이다.
- 승인된 네 역할만 업무 자원에 접근한다. 프로필이 없는 계정은 `/me/`를 포함해 403이다. 현재 사용자 역할은 계정의 Profile에서 결정한다. 관리자 플래그만으로 허용하지 않는다.
- 상태 변경은 담당자 ID뿐 아니라 서버에 저장된 `assigned_role`과 현재 역할이 일치해야 한다. 이 필드는 내부 권한 정보로 PATCH나 사용자 입력에서 변경할 수 없다. CEO 예외는 없다. 담당자/역할 미지정이면 변경 불가다.
- 재무부 문서와 이를 근거로 한 확인 사항도 모든 승인 사용자가 조회한다. 부서별 열람 차등은 폐지했으며 쓰기는 담당자 ID·역할 일치를 계속 검증한다.
- 재무·채용 HTML 상세도 모든 승인 사용자에게 동일하게 제공한다. 없는 ID는 404다. 채용 JSON API는 추가하지 않았다.
- 구현된 API의 오류는 JSON이다. CSRF 오류도 JSON 403이며 표준 미들웨어가 뷰보다 먼저 검사하므로 CSRF 토큰 없는 PATCH는 미인증이어도 403일 수 있다. 미인증 GET과 CSRF 검증을 통과한 미인증 변경은 401이다. 정의되지 않은 URL 전체를 위한 JSON 오류 처리기는 추가하지 않았다.
- 양쪽 작업 영향: 소유자는 공통 QuerySet·역할 검사와 nullable 원본 필드를 유지한다. 팀원은 공통 조회/PATCH를 재사용하고 오류 처리·CSRF·null 표시를 화면에 반영한다. 원본 자료 등록 시 `assigned_role`을 명시하고 `full_clean()`으로 관계를 검증한다. 모델과 사용 예는 [공통 기반 사용법](08-공통-기반-사용법.md)을 참고한다.


## 원본 재무 등록에 따른 추가 필드 (2026-12-01)

경로·세션 인증과 기존 필드는 유지하며 열람은 모든 승인 사용자에게 확대했다. 재무 응답에만 `source_details` 객체를 추가하며 기존 가상/수동 행의 기본값은 `{}`다. 공통 행사 응답에는 넣지 않는다. 마이그레이션 `0002`를 양쪽에서 적용한다. 실제 UI·디자인은 팀원 담당이며 이번 변경에 템플릿 수정은 없다.

원본 등록의 `source_type`은 `claim`(정산), `payment`(지급 요청), `transaction`(독립 거래)다. 각각 amount_krw는 요청액·예정액·거래 금액이며 미기록은 null이다. status는 원본 문자열 그대로이며 승인과 지급 완료를 합치지 않는다. 거래에는 원본 상태 열이 없으므로 status=null이다.

`source_details`의 등록 필드는 다음과 같다. 날짜는 YYYY-MM-DD 또는 null, 금액은 원 단위 정수 또는 null이다.

| 필드 | 의미 |
| --- | --- |
| source_department | 원본 부서 명칭. 권한용 department는 고정 매핑한 기존 코드 |
| approved_amount_krw | 원본 승인액. 요청액으로 대신 채우지 않음 |
| scheduled_payment_date / payment_date | 원본 지급 예정일 / 원본 지급일(거래내역과 대조) |
| linked_transaction_id | 원본의 연결 거래 ID 또는 null |
| payment_status | paid / unpaid / null. 원본 상태와 거래 근거로 확인한 기준일 현재의 보조 표시. status를 대체하지 않음 |
| evidence_reference | 원본 증빙 참조 번호 또는 null. 증빙 본문을 확보했다는 뜻이 아님 |
| budget | 예산 근거 객체 또는 null: id, department, source_department, amount_krw(편성액), source_reference |
| transaction | 거래 근거 객체 또는 null: id, department, amount_krw, transaction_date, direction(원본 입금/출금), budget_id, origin_type, origin_id, evidence_reference, source_reference |
| workbook_sha256 / as_of_reference | 읽은 원본 바이트의 SHA-256 / 기준일을 확인한 원본 행 위치 |

payment_status는 요청의 원본 상태가 `지급 완료`이고 연결 출금 거래를 대조한 경우 paid, `승인`이며 연결 거래·지급일이 없고 거래내역에도 연결 거래가 없는 경우 unpaid, 그 외에는 null이다. 기준일 이후 지급을 추정하지 않는다. 독립 거래는 이 요청 지급 상태를 만들지 않고 transaction.direction과 거래일로 표시한다. 원본 셀 오류·연결 모순·수식 캐시 불일치는 등록 중단 사유다.

양쪽 작업 영향: 소유자는 근거 객체도 허용된 재무 행에서만 반환하고, 팀원은 필요할 때 원본 status와 지급 보조 표시·기준일·승인액을 구분해 화면에 반영한다. `{}`/null을 처리하며 거래·예산 근거를 별도 지출로 더하지 않는다. 정산·지급에 연결된 거래는 별도 재무 행으로 중복 생성하지 않는다. 입금과 요청액·예산을 합산하는 총액은 제공하지 않는다. 등록 방식과 한계는 [재무 원본 등록](09-재무-원본-등록.md)을 따른다.


## 로컬 회원가입과 승인 (2026-12-01)

회원가입은 HTML `GET/POST /accounts/signup/`에서만 제공하며 JSON API는 추가하지 않는다. POST 필드는 username, first_name, department(education/finance/operations), password1, password2와 CSRF 토큰이다. 성공은 로그인 화면으로 302, 입력 오류는 폼 오류가 있는 HTML 200이다. 비밀번호는 Django 검증 후 해시 저장한다.

가입 시 Profile.requested_department에 자기 신고 부서를 저장하고 Profile.role은 null로 둔다. 역할·관리자 플래그는 가입 요청에서 받지 않는다. 미승인 사용자는 로그인 가능하지만 기존 `/api/v1/me/`와 모든 업무 조회/상태 변경은 403이며 기존 JSON 오류 형식을 유지한다. HTML 업무 요청은 데이터 없는 승인 대기 403 화면을 표시하고 로그아웃을 제공한다. 기존 승인 사용자의 성공 응답은 바뀌지 않는다.

신뢰된 로컬 운영자의 `approve_user <username> --role <role>` 명령으로만 미승인 역할을 부여한다. 웹 승인·역할 변경 API는 없다. 양쪽은 `0003` 마이그레이션을 적용하며 소유자는 승인된 role 기준 권한을 유지하고, 팀원은 신청 부서를 승인 역할로 해석하지 않는다. 전체 UI 디자인은 팀원 담당이며 최소 기능 폼/승인 대기 화면을 제공했다. 필드·경로와 승인 절차는 [회원가입과 로컬 승인](10-회원가입과-로컬-승인.md)을 따른다.


## 전체 자료 게시판과 등록 범위 확장 (2026-12-01)

기존 JSON 경로·인증·기존 필드는 유지한다. 새 HTML GET 경로는 `/documents/`, `/documents/{document_id}/`, `/finance/`, `/recruitment/`다. 기존 행사/재무/채용 상세 경로도 유지한다. 목록의 q 검색과 page 이동은 권한 필터를 먼저 적용한 QuerySet에서만 수행한다. 목록은 25건씩, 건수도 허용 범위 내 결과만 표시한다. 모든 승인 사용자는 재무·채용·문서 전체를 조회한다. 미존재 상세는 404이며 미승인 계정은 403이다.

Document.body(nullable TextField)를 추가했지만 기존 행사 JSON의 documents 객체에 본문을 무조건 추가하지 않는다. HTML 문서 상세가 허용된 객체를 조회한 후 이스케이프된 본문을 반환한다. 0004 마이그레이션 적용 시 기존 문서는 body=null이며 미확보로 표시한다. 원본에 기준일이 없으면 as_of=null을 유지한다.

재무 등록의 `--all` 모드는 원본의 여러 반기를 지원하며 각 행의 as_of는 해당 반기 요약의 원본 기준일이다. 기본 EVT-015 모드는 유지한다. 관련 일정 ID가 EVT-ID가 아니면 event_id=null로 두고, 값이 있는 경우 source_details.schedule_id(문자열)로 원본 일정 ID를 추가 보존한다. 기존 EVT-015 행의 JSON/원본 스냅샷은 변경하지 않는다. 예산·연결 거래를 별도 금액 행으로 중복 생성하지 않는다.

이번 사용자 요청으로 기본 UI를 개선했으며 추후 디자인 담당은 팀원으로 유지한다. 새 서버 경로·권한·필드 사용과 실제 자료 범위는 [MVP 화면과 자료 범위](11-MVP-화면과-자료범위.md)를 따른다. 원본 등록 명령이나 로컬 계정 준비 명령은 웹 API로 노출하지 않는다.

## 문서 읽기 표시 개선 (2026-12-02)

HTML의 표시만 변경한다. Document.id/body/source_reference/source_url과 JSON 필드·기존 URL은 보존하고, 원본 ID를 짧은 ID나 제목 기반 ID로 바꾸지 않는다. human_id는 표시 전용 속성이며 API 식별자가 아니다. 권한 검사 후 허용된 출처의 정확한 일치만 읽기 링크로 제공한다. 관계를 저장하거나 제목 유사도로 연결하지 않는다.

문서 상세의 reading 컨텍스트는 정제한 HTML과 표시 속성으로 템플릿 내부에서만 사용하며 새 API 계약이 아니다. 원문에 safe를 적용하지 않는다. 양쪽은 environment.yml의 Markdown/정제 의존성을 갱신하며 마이그레이션은 없다. 렌더링 규칙·테스트·쓰기 권한 미결정 사항은 [문서 읽기 표시](12-문서-읽기-표시.md)를 따른다. 생성/수정/게시 경로는 추가하지 않았다.

## 원본 재무 시트와 자료별 저장소 (2026-12-02 추가)

기존 JSON API의 ID·필드·인증·권한·응답 구조는 유지한다. AccountingRow는 마이그레이션 0005로 추가하는 별도 읽기 스냅샷이며 기존 FinanceRecord를 대체하지 않는다. 재무 통합 HTML은 원본 시트에서 허용된 사용 목적/거래 내용을 표시 제목으로 읽되 원본 ID/URL을 유지한다.

새 HTML GET 경로는 `/finance/sheets/{sheet}/`, `/finance/sheets/{sheet}/{source_key}/`다. sheet는 budget/transaction/claim/payment/policy이며 원본 시트+키로 식별한다. q/category/department/status/sort/page/section의 필터와 페이지 이동은 `accounting_rows_for(user)` 적용 후 수행한다. 허용 정렬은 date_desc/date_asc/title/amount_desc뿐이다. 양쪽 화면은 원본 시트 212행을 기존 통합 95건이나 실제 지출 합계로 해석하지 않는다.

모든 승인 사용자가 권한기준 전체 시트와 전사 예산 요약을 포함한 전체 자료를 조회한다. 기존 부서/역할별 제한을 2026-12-02 회의 정책으로 대체한다. 미승인 403, 익명 API 401/HTML 로그인 이동, 없는 상세 404, 읽기 외 메서드 405와 CSRF는 유지한다. 기존 API에 원본 권한기준·시트 스냅샷을 추가하지 않는다.

팀원은 0005 migrate와 별도 `import_accounting_sheets`를 실행해야 새 시트 화면에 자료가 나타난다. 새 모델 필드·템플릿 컨텍스트·GET 인수·원본 등록/충돌 정책은 [재무 시트 탐색](13-재무-시트-탐색.md)을 따른다. 추후 디자인은 이 읽기 인터페이스와 권한 함수를 재사용할 수 있다.

문서의 reading 컨텍스트에 repositories(직접 명시), related_repositories(명시된 관련 세션의 저장소)를 추가했다. 후자는 세션 제목/EDU-ID/기존 상세 href/근거를 함께 제공하며 해당 자료의 전용 저장소라는 뜻이 아니다. 원본 body나 ID·JSON 계약은 바꾸지 않고 허용된 문서의 정확한 출처 관계만 표시한다. 상세 규칙과 미확인 목록은 [문서 읽기 표시](12-문서-읽기-표시.md)를 따른다.

## 회의 확정 계약 (2026-12-02)

읽기는 모든 승인 사용자의 전체 조회, 쓰기는 기존 담당자 ID/assigned_role 일치 정책이다. 원본 권한기준은 원본 데이터로만 보존하며 자동 실행하지 않는다. 가입·역할 승인·비밀번호·CSRF 정책과 JSON 필드/URL은 유지한다. HTML 메뉴, 목록/상세, q 검색, 건수, 원본 시트/선택지와 연결 근거까지 같은 승인 검사를 적용한다. AI/GraphRAG는 구현하거나 제공사를 결정하지 않았다.

통합 재무 목록과 행사 재무 API의 기본 순서는 지출·거래일 최신순이며 미기록은 마지막이다. 정산은 사용일, 지급은 실제 지급일, 독립 거래는 거래일을 사용한다. 예정/등록/승인일을 지출일로 대입하지 않는다. 기존 시트의 날짜/항목/금액 정렬 선택은 유지하며 날짜 오름차순에서도 미기록은 마지막이다. 응답 필드를 추가하지 않은 정렬 계약 변경이므로 클라이언트가 ID 순서를 가정해서는 안 된다.

문서 목록의 type 인수는 원본 문서 유형 또는 원본 정기 교육 세션 컬렉션에서 얻는다. 없는 유형은 미기록이며 새로운 원본 유형을 그대로 선택지에 포함한다. q/type/page를 함께 유지하고 모든 부서 문서를 대상으로 한다. 분류는 HTML 표시 전용이며 기존 JSON 문서 스키마·원본 body/ID/출처를 바꾸지 않는다.

잔액은 원본 반기 요약과 등록 거래/지급 연결을 대조한 읽기용 컨텍스트다. 일치하지 않거나 값이 없으면 확인 필요로 표시한다. 최신 은행 잔액이나 결산상의 가용자산으로 확정하지 않는다. 팀원은 [회의 변경과 대조 근거](14-회의-정책과-재무-기준.md)의 날짜/잔액 컨텍스트를 이용하며 새 DB 마이그레이션은 없다.

## 통합 AI 질문 API (2026-12-02)

사용자 요청으로 `POST /api/v1/ai/ask/`를 추가했다. 기존 경로·필드·로그인/가입 승인·담당자 쓰기 권한은 유지한다. 세션과 CSRF를 사용하며 입력은 JSON question(1~1000자), 선택 document_id(원본 ID)다. 사용자·역할·도구를 요청으로 지정할 수 없다. 읽기 전용이며 자동 저장/승인/원본 변경은 없다. 모든 승인 사용자의 전체 조회 정책을 적용한다.

HTTP 200의 data.status는 answered/no_evidence/unavailable이다. data.answer는 일반 텍스트이며 sections(main/questions/actions)의 인용과 sources의 원문/출처/상태/기준일/작성일·지문·내부 상세 링크로 근거를 확인한다. 실패해도 가능한 원문은 유지하며 미확보와 호출 실패를 구분한다. UI는 텍스트를 이스케이프하고 원문·질문을 자동 로그/저장하지 않는다. action_state는 원문 표기 인식 범위의 값이며 업무 완료가 아니다.

잘못된 입력 400, 익명 401, 미승인/CSRF 403, 다른 메서드 405, 분당 5회 상한 429는 기존 error:{code,message} 형식이다. 재무 경로의 facts/balances는 원본 값과 기존 정수 대조 결과이며 모델이 계산하지 않는다. 응답 전체는 Cache-Control:no-store다. 새 UI·DB 마이그레이션은 없고, 팀원 영향·전체 필드와 한계는 [AI UI 계약](15-AI-에이전트.md#ui-연동-계약)을 따른다. 기존의 AI 미구현 설명은 이 추가 범위에서 대체한다.

## 행사 원본 보강과 재무 조작부 간소화

0006은 Event/Document.source_metadata JSON 필드를 추가한다. 내부 출처·원본 속성 보존용이며 기존 JSON 응답에 필드를 추가하지 않는다. 확인된 원본으로 행사 title/event_date/status/source_url을 보강하며 event_date는 원본의 기준일이다. 행사 as_of는 원본에 없으므로 null이고 이전 회계 출처/기준일은 source_metadata.accounting_origin 및 재무 기록에 보존한다. 기존 ID·URL·응답 구조·읽기 승인·담당자 수정 정책은 유지한다.

재무 HTML의 분류 이동 링크와 반기별 계산 근거 토글만 제거하고 모든 기존 URL/자료/계산은 유지한다. GET sort는 별도 폼에서 즉시 적용하며 기존 q와 시트 필터를 유지하고 page는 초기화한다. 검색 폼은 현재 sort를 보존한다. JavaScript가 꺼지면 정렬 적용 버튼을 제공한다. 팀원은 0006 migrate 후 별도 운영 스냅샷을 등록하고 기존 인터페이스를 재사용한다. 등록/충돌/출처 규칙은 [행사 원본 연결](16-재무-화면과-행사-원본-연결.md)을 따른다.

## 추가 본문과 AI 질문 화면

추가 본문 등록은 기존 모델의 body와 내부 source_metadata.body_completion/event_evidence로 근거를 보존한다. 기존 ID·JSON 필드·URL·읽기/수정 권한·검토 상태는 유지한다. [추가 등록](17-운영-본문-추가-등록.md)을 따른다.

GET /ai/는 승인 사용자 전용 질문 화면이다. 기존 POST /api/v1/ai/ask/ 계약과 세션/CSRF·외부 전송 정책을 그대로 사용한다. 새 API/쓰기 기능은 없다. 메뉴 진입점 외 다른 자료 화면에 AI를 연결하지 않았으며 추후 연동은 팀원이 담당한다. [화면 계약](18-AI-질문-화면.md)을 따른다.

## 검색·한국어 요약·짧은 문맥 추가 (2026-12-03)

기존 POST /api/v1/ai/ask/와 question/document_id를 유지한다. 선택 context(서명된 문자열, 최대 4096자)를 추가한다. 응답 context는 최대 6개 자료 참조를 담으며 원문/질문/답변은 담지 않는다. 현재 사용자·승인 역할·원문 지문과 10분 만료를 검증한다. 새 주제/새 ID/명시 문서 선택은 이전 문맥을 쓰지 않고, 이어 묻기도 기존 참조 문서 밖으로 원문 링크를 자동 확장하지 않는다. 변조/만료/계정·역할·자료 변경은 400 error.code=invalid_context다. 기존 클라이언트는 context를 생략해 계속 독립 질문을 보낼 수 있다.

응답 answer는 한국어 요약과 근거 번호를 포함한 일반 텍스트다. sections 항목의 기존 source_id/quote/line을 보존하고 검증된 요약에만 summary와 claim_id를 추가한다. answer_mode=grounded_summary/verified_quotes, verification=independent_model_and_server_checks/exact_quotes_only로 구분한다. 생성 summary는 인용 대조·서버 검사·독립 모델 검증을 모두 통과해야 하며 개별 실패 문장은 제외하고 경고한다. 출처/인용/검증 출력 구조가 위조되거나 검증 요청이 실패하면 새 요약을 게시하지 않는다. 검증은 완전한 사실성 보증이 아니다.

자료 없는 질문은 no_evidence이며, 모호한 요청은 clarification_required=true와 되묻는 answer를 제공할 수 있다. 상태 enum은 기존 answered/no_evidence/unavailable을 유지한다. 복합 문서·재무 응답의 parts.documents/finance에 각 상태를 추가하며 한쪽 실패/근거 없음을 다른 쪽 성공으로 숨기지 않는다. facts/balances는 계속 서버의 원본 기반 정수 결과다. 재무 실패·성공 근거를 문서 모델 입력으로 새로 보내지 않는다. Event의 원본 메타데이터 source(kind=event)와 /events/{id}/ href를 추가할 수 있다. UI는 unknown kind를 텍스트로 안전하게 표시하고 내부 행사 링크를 허용한다.

생성 1100 + 독립 검증 500 출력 토큰, 두 요청 합계 25초 예산, 재시도 없음이다. usage는 알려진 두 응답 사용량의 합이며 실패 요청의 미반환 사용량까지 확정하지 않는다. 기존 입력/세션·승인/CSRF·분당/동시 호출 한도를 유지한다. 코드/원문 지시를 실행하지 않고 새 모델 도구·쓰기/SQL·외부 색인 기능은 없다.

팀원은 기존 질문 화면에서 근거 번호의 quote를 펼치고, answer/summary/text는 textContent로 표시한다. context는 현재 화면 변수로만 두며 브라우저 저장소/분석 로그에 넣지 않는다. 새 선택·새 주제는 초기화하고 invalid_context면 자료를 다시 고르게 한다. 이전 docs15의 단일 호출·인용만 조립하던 서비스 설명은 이 절에서 대체한다. 기존 필드/URL·ID·권한은 삭제하지 않는다. 재현·실측·한계는 [AI 검색과 요약 평가](19-AI-검색과-요약-평가.md)를 따른다.

## 준비 질문의 참고 근거와 제안 (2026-12-03)

준비·고려 사항 질문은 여러 과거 행사 자료를 사용할 수 있으며 ID/연도 확인을 먼저 강제하지 않는다. 단일 금액·승인 확인이 필요한 경우에는 실제 sources를 먼저 제시하고 clarification_required=true로 필요한 범위를 묻는다. 미등록 미래 계획을 과거 금액으로 답하지 않는다. ‘내년’은 질문 시점 Asia/Seoul 날짜 기준이다.

answer_mode=evidence_preparation은 원문 생성 요약과 독립 검증을 사용한다. 성공 시 verification=independent_model_and_server_checks, preparation.basis=verified_source_summaries다. question_date/target_year, considerations 배열(key/title/fact/proposal/evidence_id/source_id/quote/line), unknowns는 유지한다. fact는 검증된 구체적 과거 내용이며 proposal은 이를 이번 조건에 적용할지 검토하는 문구로 분리하고 자동 저장하지 않는다. 원문의 actions는 여전히 원문에 명시된 과거 조치다. AI/검증/전송 승인 불가면 unavailable과 실제 자료 목록, basis=reference_catalog_only 및 빈 considerations를 제공한다. 고정 여섯 주제 정답은 제거했다. model/usage는 실제 결과를 반영하며 null일 수도 있다.

sources의 선택 text_scope는 selected_evidence(인용 묶음) 또는 catalog_only(목록 정보)다. 기존 sha256는 제공 text의 지문이며 문서의 선택 original_sha256는 전체 저장 본문의 지문이다. 선택 body_available은 본문 확보 여부다. 클라이언트는 catalog_only를 빈 전체 원문으로 오인하지 말고 상세 링크를 제공하며, preparation의 P번호와 인용을 기존 근거 영역에서 일반 텍스트로 표시한다. 화면 전면 변경이나 새 원문 전송은 없다. 계약·상한·실제 커버리지와 제한은 [준비 질문 인계](20-AI-준비-질문과-근거.md)를 따른다.

### 모델 기반 질의 해석과 전송 경계

선택 AI_SEMANTIC_ENABLED=1이면 문서 선택/명시 ID/이전 문맥이 없는 질문만 최대 6개 한국어 검색 구절과 preparation/lookup 의도로 해석한다. 서버가 검증한 구절별 로컬 검색 순위를 합치며 출력으로 SQL/도구/새 관계를 실행하지 않는다. query_interpretation=model_question_only를 선택적으로 추가한다. 이 단계는 원문/목록/재무를 외부로 보내지 않는다. 모든 원문 생성 경로는 AI_APPROVED_SOURCES_FILE의 ID+전체 본문 SHA256 허용표와 기존 외부 전송 설정을 함께 검증한다. 의미 해석을 끄거나 허용표가 없다고 원문 전송 검사를 우회하지 않는다.

질의 해석 180 + 생성 1100 + 검증 500 출력 토큰, 전체 25초 공유·자동 재시도 없음이다. 준비 생성은 3개 main 사실, 인용 180자/요약 120자 상한을 서버에서도 검사한다. 기존 상태 enum/요청/세션·승인·CSRF·읽기/쓰기 계약은 유지한다. UI는 검증된 P번호 인용을 재사용하며 중복 근거 표시만 생략한다. 실제 원문 전송 범위·실호출/실패·평가는 [최신 인계](21-AI-의미-해석과-검증-요약.md)를 따른다.

### 행사 범위와 목표 반기 보완

원래 질문에 명시된 행사 주제는 모델 확장 검색어로 다른 주제까지 넓히지 않는다. 행사 참가자 모집은 직원 채용이 아니며 사용자가 두 주제를 실제로 묻거나 ID를 명시하면 해당 범위를 유지한다. 준비 대상의 반기로 과거 참고 자료를 배제하지 않는다. 선택적 preparation.target_half(상반기/하반기/null)를 추가한다. 성공 화면은 catalog_only 추가 출처를 접어 표시하되 기존 sources/링크·API/권한은 유지한다. 허용표 상대 경로는 프로젝트 루트 기준이다. [실제 해커톤 테스트·허용 범위·재시작 방법](22-AI-해커톤-실테스트와-검색-범위.md)을 따른다.

### 승인 역할에 맞춘 답변

개인화 역할은 Profile.role에서만 결정한다. requested_department나 클라이언트 role 입력은 권한/개인화 역할이 아니다. 모든 승인 사용자의 후보 근거와 열람 범위는 동일하며 문서 검색의 부서 동점 우대는 제거했다. 직접 문서/ID·질문 맥락을 우선한 뒤 같은 원문 단위에서 역할 관련 내용을 먼저 살피도록 모델 문맥을 제공하고, 검증된 인용 순서를 서버에서 정리한다. 사실/quote/line/claim_id·계산값을 역할 때문에 바꾸지 않는다.

성공 응답의 선택 personalization은 role/label/focus/mode/note/source_ids/claim_ids다. mode는 question_first/role_context/common_evidence/source_context이며 focus는 검토 관심사이고 사실 주장이 아니다. source_ids는 기존 sources, claim_ids는 검증된 sections의 ID를 참조한다. 없는 특화 근거를 만들지 않으며 공통 요약/재무 원본 안내에는 빈 claim_ids가 가능하다. answer에 짧은 관점 안내를 포함하므로 기존 UI가 그대로 표시할 수 있다. 기존 요청·출처·상태/권한/CSRF·검증·원문 전송 ID+SHA·재무 정수 계약은 유지한다. [역할별 동작·재생 평가와 한계](24-AI-역할별-답변.md)를 따른다.

역할 실호출 보완에서는 같은 허용 원문의 preferred source ID/행 번호와 제목·작성일을 모델 내부 입력에 명시한다. API 입력/출력 필드를 추가하는 것은 아니다. 원문 단위에 없는 예산·승인·지급/잔액 의미나 문서 모델의 통화 금액은 서버가 거부한다. 요약의 연도는 같은 원문의 제목 또는 명시적인 작성 연도 근거로만 보완하며 작성일을 행사일로 자동 해석하지 않는다. 기존 정확한 인용과 독립 검증을 유지하고 검증에서 제외된 문장을 경고한다. [네 역할 실제 호출·토큰·발견한 오류와 한계](25-AI-네-역할-실호출-비교.md)를 따른다.
