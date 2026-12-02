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
| `GET /api/v1/me/` | 현재 사용자 ID, 표시명, 역할 조회 | 로그인 사용자 |
| `GET /api/v1/events/` | 접근 가능한 행사 목록 | 로그인 사용자 |
| `GET /api/v1/events/{event_id}/` | 행사 기본 정보와 접근 가능한 관련 문서·확인 사항 | 로그인 사용자 |
| `GET /api/v1/events/{event_id}/finance/` | 해당 행사와 연결된, 권한 범위 내 재무 기록 | CEO·재무 전체, 교육·운영 본인 부서 |
| `GET /api/v1/events/{event_id}/actions/` | 접근 가능한 행사 확인 사항 목록 | 로그인 사용자 |
| `PATCH /api/v1/actions/{action_id}/` | 확인 사항 검토 상태 변경 | 해당 항목에 명시된 담당 사용자만 |

채용 상세는 CEO와 운영만 접근하는 것이 MVP 가정이다. 채용 상세 API는 MVP에서 필요해질 때 별도 정의한다. 서버는 역할을 클라이언트가 보낸 값으로 결정하지 않고 세션 사용자에서 확인한다. 원본의 미확정 담당자는 수정 권한을 자동으로 부여하지 않는다. 조치 생성·담당자 변경·원본 변경·회계 승인과 지급 API는 현재 범위 밖이다.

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

- 미인증 API 요청은 `401`, 인증된 다른 부서 사용자의 재무 직접 조회는 허용 범위에 제한된다.
- 운영 사용자는 `EVT-015`의 운영부 정산을 볼 수 있지만 교육부 재무 행은 검색·상세 응답 어디에도 포함되지 않는다.
- 교육·재무 사용자는 채용 상세에 접근할 수 없다. 조치 상태는 담당자만 변경한다.
- CSRF 없는 변경 요청, 유효하지 않은 상태, 존재하지 않는 ID에 대한 응답을 확인한다.
- 원본의 지급 전과 미기록을 각각 유지하고 2026-11-26 기준임을 표시한다.


## 공통 기반 구현과 계약 보완 (2026-12-01)

- 표의 6개 경로를 구현했다. 행사·문서·확인 사항 조회는 팀원 화면에서 사용할 공통 인터페이스이며, 확인 사항 화면은 후속 작업이다. 재무 조회는 행사 재무 GET으로 분리하며 행사 기본 응답에는 포함하지 않는다.
- 원본 미기록 규칙에 맞게 재무 `amount_krw`, `status`, `as_of`의 nullable 표현을 명시했다. 기존 상단의 null 규칙을 구체화한 것으로, 클라이언트는 0·완료로 기본값을 넣지 않는다. 실제 등록 시 확인된 기준일은 반드시 보존한다.
- 행사·문서·재무 응답에 출처 보존용 `source_reference`, `as_of`, `source_url`을 일관되게 포함한다(각각 문자열/날짜/URL 또는 null). 기존 필드를 삭제하지 않는 추가다. 관련 원본 상태도 미기록이면 null이다.
- 승인된 네 역할만 업무 자원에 접근한다. 프로필이 없는 계정은 `/me/`를 포함해 403이다. 현재 사용자 역할은 계정의 Profile에서 결정한다. 관리자 플래그만으로 허용하지 않는다.
- 상태 변경은 담당자 ID뿐 아니라 서버에 저장된 `assigned_role`과 현재 역할이 일치해야 한다. 이 필드는 내부 권한 정보로 PATCH나 사용자 입력에서 변경할 수 없다. CEO 예외는 없다. 담당자/역할 미지정이면 변경 불가다.
- 재무부 문서와 이를 근거로 한 확인 사항은 CEO·재무만 조회한다. 교육·운영 문서 및 공통 확인 사항은 기존 MVP의 공통 조회 범위를 따른다. 재무·채용 제한 내용을 공통 설명·발췌에 복사하지 않는다. 추가 민감 확인 사항이 필요하면 별도 접근 계약을 먼저 정한다.
- `/finance/{record_id}/`는 HTML 상세이며 공통 `finance_for`에서 객체를 조회한다. 다른 부서나 없는 ID는 모두 404다. `/recruitment/{record_id}/` HTML 상세는 CEO·운영만 허용하고 다른 역할에는 404다. 채용 JSON API는 추가하지 않았다.
- 구현된 API의 오류는 JSON이다. CSRF 오류도 JSON 403이며 표준 미들웨어가 뷰보다 먼저 검사하므로 CSRF 토큰 없는 PATCH는 미인증이어도 403일 수 있다. 미인증 GET과 CSRF 검증을 통과한 미인증 변경은 401이다. 정의되지 않은 URL 전체를 위한 JSON 오류 처리기는 추가하지 않았다.
- 양쪽 작업 영향: 소유자는 공통 QuerySet·역할 검사와 nullable 원본 필드를 유지한다. 팀원은 공통 조회/PATCH를 재사용하고 오류 처리·CSRF·null 표시를 화면에 반영한다. 원본 자료 등록 시 `assigned_role`을 명시하고 `full_clean()`으로 관계를 검증한다. 모델과 사용 예는 [공통 기반 사용법](08-공통-기반-사용법.md)을 참고한다.


## 원본 재무 등록에 따른 추가 필드 (2026-12-01)

경로·세션 인증·역할 범위와 기존 필드는 유지한다. 재무 응답에만 `source_details` 객체를 추가하며 기존 가상/수동 행의 기본값은 `{}`다. 공통 행사 응답에는 넣지 않는다. 마이그레이션 `0002`를 양쪽에서 적용한다. 실제 UI·디자인은 팀원 담당이며 이번 변경에 템플릿 수정은 없다.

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

기존 JSON 경로·인증·기존 필드는 유지한다. 새 HTML GET 경로는 `/documents/`, `/documents/{document_id}/`, `/finance/`, `/recruitment/`다. 기존 행사/재무/채용 상세 경로도 유지한다. 목록의 q 검색과 page 이동은 권한 필터를 먼저 적용한 QuerySet에서만 수행한다. 목록은 25건씩, 건수도 허용 범위 내 결과만 표시한다. CEO·재무의 전체 재무, 교육·운영의 자기 부서, 재무 문서 제한과 채용 CEO·운영 제한은 동일하다. 금지된 문서/재무/채용 상세는 404, 금지된 채용 목록은 403이다.

Document.body(nullable TextField)를 추가했지만 기존 행사 JSON의 documents 객체에 본문을 무조건 추가하지 않는다. HTML 문서 상세가 허용된 객체를 조회한 후 이스케이프된 본문을 반환한다. 0004 마이그레이션 적용 시 기존 문서는 body=null이며 미확보로 표시한다. 원본에 기준일이 없으면 as_of=null을 유지한다.

재무 등록의 `--all` 모드는 원본의 여러 반기를 지원하며 각 행의 as_of는 해당 반기 요약의 원본 기준일이다. 기본 EVT-015 모드는 유지한다. 관련 일정 ID가 EVT-ID가 아니면 event_id=null로 두고, 값이 있는 경우 source_details.schedule_id(문자열)로 원본 일정 ID를 추가 보존한다. 기존 EVT-015 행의 JSON/원본 스냅샷은 변경하지 않는다. 예산·연결 거래를 별도 금액 행으로 중복 생성하지 않는다.

이번 사용자 요청으로 기본 UI를 개선했으며 추후 디자인 담당은 팀원으로 유지한다. 새 서버 경로·권한·필드 사용과 실제 자료 범위는 [MVP 화면과 자료 범위](11-MVP-화면과-자료범위.md)를 따른다. 원본 등록 명령이나 로컬 계정 준비 명령은 웹 API로 노출하지 않는다.

## 문서 읽기 표시 개선 (2026-12-02)

HTML의 표시만 변경한다. Document.id/body/source_reference/source_url과 JSON 필드·기존 URL은 보존하고, 원본 ID를 짧은 ID나 제목 기반 ID로 바꾸지 않는다. human_id는 표시 전용 속성이며 API 식별자가 아니다. 권한 검사 후 허용된 출처의 정확한 일치만 읽기 링크로 제공한다. 관계를 저장하거나 제목 유사도로 연결하지 않는다.

문서 상세의 reading 컨텍스트는 정제한 HTML과 표시 속성으로 템플릿 내부에서만 사용하며 새 API 계약이 아니다. 원문에 safe를 적용하지 않는다. 양쪽은 environment.yml의 Markdown/정제 의존성을 갱신하며 마이그레이션은 없다. 렌더링 규칙·테스트·쓰기 권한 미결정 사항은 [문서 읽기 표시](12-문서-읽기-표시.md)를 따른다. 생성/수정/게시 경로는 추가하지 않았다.

## 원본 재무 시트와 자료별 저장소 (2026-12-02 추가)

기존 JSON API의 ID·필드·인증·권한·응답 구조는 유지한다. AccountingRow는 마이그레이션 0005로 추가하는 별도 읽기 스냅샷이며 기존 FinanceRecord를 대체하지 않는다. 재무 통합 HTML은 원본 시트에서 허용된 사용 목적/거래 내용을 표시 제목으로 읽되 원본 ID/URL을 유지한다.

새 HTML GET 경로는 `/finance/sheets/{sheet}/`, `/finance/sheets/{sheet}/{source_key}/`다. sheet는 budget/transaction/claim/payment/policy이며 원본 시트+키로 식별한다. q/category/department/status/sort/page/section의 필터와 페이지 이동은 `accounting_rows_for(user)` 적용 후 수행한다. 허용 정렬은 date_desc/date_asc/title/amount_desc뿐이다. 양쪽 화면은 원본 시트 212행을 기존 통합 95건이나 실제 지출 합계로 해석하지 않는다.

CEO·재무 전체, 교육·운영 자기 부서라는 기존 기준을 유지한다. **권한기준 전체 시트와 전사 예산 반기 요약은 CEO·재무만 조회한다는 MVP 가정**을 추가했다. 금지된 목록은 403, 금지/미존재 상세는 404다. 연결 예산·거래·원천 요청, 선택지·검색·정렬·건수도 같은 조회 범위로 제한한다. 승인 전 업무 접근 금지와 익명 처리도 동일하다. 읽기 외 메서드는 405이며 원본 수정/승인/지급 API는 없다. 기존 API 응답에 시트 스냅샷이나 권한기준을 추가하지 않았다.

팀원은 0005 migrate와 별도 `import_accounting_sheets`를 실행해야 새 시트 화면에 자료가 나타난다. 새 모델 필드·템플릿 컨텍스트·GET 인수·원본 등록/충돌 정책은 [재무 시트 탐색](13-재무-시트-탐색.md)을 따른다. 추후 디자인은 이 읽기 인터페이스와 권한 함수를 재사용할 수 있다.

문서의 reading 컨텍스트에 repositories(직접 명시), related_repositories(명시된 관련 세션의 저장소)를 추가했다. 후자는 세션 제목/EDU-ID/기존 상세 href/근거를 함께 제공하며 해당 자료의 전용 저장소라는 뜻이 아니다. 원본 body나 ID·JSON 계약은 바꾸지 않고 허용된 문서의 정확한 출처 관계만 표시한다. 상세 규칙과 미확인 목록은 [문서 읽기 표시](12-문서-읽기-표시.md)를 따른다.
