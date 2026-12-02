"""원본 반기 요약을 거래/요청과 대조한다. 현시점 금액이나 결산 분개를 추정하지 않는다."""
from datetime import date

from .permissions import accounting_rows_for


def integer(value):
    if isinstance(value,bool) or not isinstance(value,int):
        raise ValueError('금액 미기록 또는 형식 확인 필요')
    return value


def balance_summaries(user):
    rows = list(accounting_rows_for(user))
    summaries = sorted((r for r in rows if r.section=='summary' and r.sheet=='budget'),key=lambda r:r.as_of or date.min)
    output=[]
    for summary in summaries:
        result={'source':summary,'verified':False,'reason':'','checks':[]}
        output.append(result)
        try:
            if not summary.as_of or sum(s.as_of==summary.as_of for s in summaries)!=1:
                raise ValueError('기준일 확인 필요')
            transactions=[r for r in rows if r.sheet=='transaction' and r.data.get('반기')==summary.source_key]
            requests=[r for r in rows if r.sheet in ('claim','payment') and r.as_of==summary.as_of]
            if not transactions or any(r.workbook_sha256!=summary.workbook_sha256 for r in transactions+requests):
                raise ValueError('거래 자료 또는 동일 원본 출처 확인 필요')
            incoming=outgoing=unpaid=unreviewed=0
            by_id={r.source_key:r for r in transactions}
            linked_ids=set()
            for row in transactions:
                amount=integer(row.amount_krw)
                if amount<0 or not row.record_date or row.record_date>summary.as_of or row.as_of!=summary.as_of:
                    raise ValueError('거래 금액 부호·거래일·기준일 확인 필요')
                direction=row.data.get('입출금 구분')
                if direction=='입금': incoming+=amount
                elif direction=='출금': outgoing+=amount
                else: raise ValueError('입출금 구분 확인 필요')
            for row in requests:
                key=row.data.get('연결 거래 ID')
                paid_on=row.data.get('지급일')
                if row.status=='지급 완료':
                    linked=by_id.get(key)
                    if (not linked or key in linked_ids or linked.department!=row.department
                            or linked.data.get('입출금 구분')!='출금'
                            or linked.data.get('원천 ID')!=row.source_key
                            or linked.data.get('원천 유형')!=('정산' if row.sheet=='claim' else '직접 지급')
                            or linked.amount_krw!=integer(row.data.get('승인액'))
                            or not linked.record_date or linked.record_date.isoformat()!=paid_on):
                        raise ValueError('지급 완료와 연결 출금의 일치 확인 필요')
                    linked_ids.add(key)
                elif key is not None or paid_on is not None:
                    raise ValueError('지급 상태와 연결 거래 확인 필요')
                elif row.status=='승인': unpaid+=integer(row.data.get('승인액'))
                elif row.status in ('요청','검토 중'): unreviewed+=integer(row.amount_krw)
            for row in transactions:
                if row.data.get('원천 유형') in ('정산','직접 지급') and row.source_key not in linked_ids:
                    raise ValueError('거래의 원천 요청 확인 필요')
            opening=integer(summary.data.get('기초 잔액'))
            balance=opening+incoming-outgoing
            after_unpaid=balance-unpaid
            values={'실제 수입':incoming,'실제 지출':outgoing,'잔액':balance,
                    '승인된 미지급액':unpaid,'지급 반영 잔액':after_unpaid,'검토 전 요청액':unreviewed}
            result['checks']=[{'label':label,'source':summary.data.get(label),'calculated':value}
                              for label,value in values.items()]
            if any(integer(summary.data.get(label))!=value for label,value in values.items()):
                raise ValueError('원본 요약과 거래·요청 대조 불일치')
            if len(output)>1 and opening!=integer(output[-2]['source'].data.get('잔액')):
                raise ValueError('전기 잔액과 기초 잔액 대조 불일치')
            result.update(verified=True,opening=opening,incoming=incoming,outgoing=outgoing,balance=balance,
                          unpaid=unpaid,after_unpaid=after_unpaid,unreviewed=unreviewed,
                          transaction_count=len(transactions),paid_count=len(linked_ids))
        except (ValueError,TypeError) as exc:
            result['reason']=str(exc)
    return list(reversed(output))
