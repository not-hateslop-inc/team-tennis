"""Microsoft GraphRAG 3.2.0의 작은 별도 실험. 서비스/DB를 변경하지 않는다.

먼저 graphrag init --root <새 폴더> --model gpt-6-luna --embedding text-embedding-3-small.
검토·외부 전송 허용된 JSON [{id,title,text}, ...] 두 건만 입력한다.
"""
import argparse
import asyncio
import contextlib
import hashlib
import importlib.metadata
import io
import json
import logging
import os
from pathlib import Path
import re
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', required=True, type=Path)
parser.add_argument('--reviewed-input', required=True, type=Path)
parser.add_argument('--resume-embeddings', action='store_true', help='같은 지문의 기존 추출 결과에서 임베딩만 재개')
parser.add_argument('--query-only', action='store_true', help='같은 지문의 완성된 인덱스에서 조회만 실행')
args = parser.parse_args()
resume = args.resume_embeddings or args.query_only
root = args.root.resolve()
records = json.loads(args.reviewed_input.read_text(encoding='utf-8'))
assert len(records) == 2 and sum(len(row['text']) for row in records) <= 5000
assert all(re.fullmatch('[a-f0-9]{32}', row['id']) for row in records)
assert (root / 'settings.yaml').is_file(), '새 실험 폴더에서 graphrag init을 먼저 실행하세요.'
assert resume or not (root / 'output' / 'entities.parquet').exists(), '기존 인덱스를 덮어쓰지 않습니다.'
assert importlib.metadata.version('graphrag') == '3.2.0', '시험한 버전을 사용하세요.'

from dotenv import load_dotenv
import yaml

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
assert os.environ.get('OPENAI_API_KEY') and os.environ.get('AI_EXTERNAL_DATA_APPROVED') == '1'
os.environ['GRAPHRAG_API_KEY'] = os.environ['OPENAI_API_KEY']
config_file = root / 'settings.yaml'
data = yaml.safe_load(config_file.read_text(encoding='utf-8'))
data['concurrent_requests'] = 1
data['async_mode'] = 'asyncio'
completion = data['completion_models']['default_completion_model']
completion.update(retry=None, call_args={'reasoning_effort': 'none', 'max_completion_tokens': 4000,
                                        'drop_params': False,
                                        'allowed_openai_params': ['reasoning_effort', 'max_completion_tokens'],
                                        'timeout': 30, 'num_retries': 0})
data['embedding_models']['default_embedding_model'].update(retry=None, call_args={'timeout': 30, 'num_retries': 0})
data['chunking'].update(size=1500, overlap=100)
data['extract_graph'].update(max_gleanings=0, entity_types=['person', 'organization', 'event', 'action', 'document'])
data['summarize_descriptions']['max_length'] = 200
data['community_reports'].update(max_length=800, max_input_length=4000)
data['local_search'].update(max_context_tokens=5000, top_k_entities=5, top_k_relationships=8)
data['vector_store']['db_uri'] = str(root / 'output' / 'lancedb')
data['vector_store']['vector_size'] = 1536  # text-embedding-3-small의 실제 기본 차원
if resume:
    (root / 'settings-before-resume.yaml').write_text(config_file.read_text(encoding='utf-8'), encoding='utf-8')
    data['vector_store']['db_uri'] = str(root / 'output' / 'lancedb-1536')
    data['workflows'] = ['generate_text_embeddings']
prompt_file = root / 'prompts' / 'extract_graph.txt'
if not resume:
    prompt_file.write_text(prompt_file.read_text(encoding='utf-8') + '\nFor this small trial, extract at most 10 entities and 12 relationships. Include EVT-011. Preserve source IDs and dates. Do not infer missing relationships.\n', encoding='utf-8')
config_file.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')
input_dir = root / 'input'
input_dir.mkdir(exist_ok=True)
assert resume or not list(input_dir.glob('*')), '기존 입력을 덮어쓰지 않습니다. 새 실험 폴더를 사용하세요.'
manifest = []
for row in records:
    input_file = input_dir / (row['id'] + '.txt')
    if resume:
        assert input_file.read_text(encoding='utf-8') == row['text'], '기존 입력 지문이 달라 재개를 중단합니다.'
    else:
        input_file.write_text(row['text'], encoding='utf-8')
    manifest.append({'source_id': row['id'], 'title': row['title'],
                     'sha256': hashlib.sha256(row['text'].encode()).hexdigest()})
(root / 'source-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')

# 실험 라이브러리의 진단 로그도 원문·키를 기록하지 않게 끈다.
logging.disable(logging.CRITICAL)
metrics, attempts = [], []
started = time.monotonic()
request_started = None
report = {'version': '3.2.0', 'sources': manifest, 'metrics': metrics, 'attempts': attempts}


def guard(kind):
    if len(attempts) >= 30 or (request_started is not None and time.monotonic() - request_started > 240):
        raise RuntimeError('trial_budget_exceeded')
    attempts.append({'kind': kind})


def count(result, kind):
    usage = getattr(result, 'usage', None)
    if usage:
        values = usage.model_dump() if hasattr(usage, 'model_dump') else dict(usage)
        metrics.append({'kind': kind, 'finish_reasons': [choice.finish_reason for choice in getattr(result, 'choices', [])],
                        **{k: v for k, v in values.items()
                        if k in {'prompt_tokens', 'completion_tokens', 'total_tokens'} and type(v) is int}})


async def main():
    global request_started
    import litellm
    litellm.suppress_debug_info = True
    litellm.set_verbose = False
    for name in ('acompletion', 'aembedding'):
        original = getattr(litellm, name)
        def make_async(fn, kind):
            async def wrapped(*a, **kw):
                guard(kind)
                if kw.get('stream'):
                    kw['stream_options'] = {'include_usage': True}
                response = await fn(*a, **kw)
                if hasattr(response, '__aiter__'):
                    async def stream():
                        async for part in response:
                            count(part, kind)
                            yield part
                    return stream()
                count(response, kind)
                return response
            return wrapped
        setattr(litellm, name, make_async(original, name))
    # 동기 호출도 같은 상한에 포함한다.
    for name in ('completion', 'embedding'):
        original = getattr(litellm, name)
        def make_sync(fn, kind):
            def wrapped(*a, **kw):
                guard(kind)
                response = fn(*a, **kw)
                count(response, kind)
                return response
            return wrapped
        setattr(litellm, name, make_sync(original, name))

    import pandas as pd
    import graphrag.api.index as index_api
    import graphrag.api.query as query_api
    from graphrag.config.load_config import load_config
    # API 기본 로거는 설정/질문/본문을 기록할 수 있어 실험에서는 설치하지 않는다.
    index_api.init_loggers = lambda **kwargs: None
    query_api.init_loggers = lambda **kwargs: None
    config = load_config(root)
    request_started = time.monotonic()
    begin = time.monotonic()
    outputs = [] if args.query_only else await asyncio.wait_for(index_api.build_index(config), timeout=240)
    report['index_seconds'] = round(time.monotonic() - begin, 2)
    report['workflows'] = [{'name': output.workflow, 'failed': output.error is not None,
                           'error_type': type(output.error).__name__ if output.error else None,
                           'error_category': next((name for name in ['LengthFinishReasonError', 'RateLimitError', 'BadRequestError', 'Timeout', 'KeyError', 'ValueError'] if name in str(output.error)), None)} for output in outputs]
    if any(output.error is not None for output in outputs):
        report['status'] = 'index_failed'
        return
    output_dir = root / 'output'
    tables = {name: pd.read_parquet(output_dir / (name + '.parquet')) for name in
              ('documents', 'text_units', 'entities', 'relationships', 'communities', 'community_reports')}
    report['table_counts'] = {name: len(table) for name, table in tables.items()}
    document_map = {row['id']: str(row['title']).removesuffix('.txt') for row in tables['documents'].to_dict(orient='records')}
    assert set(document_map.values()) == {row['id'] for row in records}
    text_source_map = {row['id']: document_map[row['document_id']] for row in tables['text_units'].to_dict(orient='records')}
    report['text_unit_sources'] = text_source_map
    assert all(set(ids) <= set(text_source_map) for ids in tables['relationships']['text_unit_ids'])
    report['relationship_provenance'] = 'model_extracted_unverified'
    report['source_lineage_verified'] = True
    begin = time.monotonic()
    answer, context = await asyncio.wait_for(query_api.local_search(config=config,
        **{name: tables[name] for name in ('entities', 'communities', 'community_reports', 'text_units', 'relationships')},
        covariates=None, community_level=0, response_type='한국어로 짧게, 원문 근거와 명시된 조치만',
        query='EVT-011 워크숍 사고의 원인과 운영·교육 후속 조치는 무엇인가?'), timeout=60)
    source_rows = context['sources'].to_dict(orient='records')
    citation_sources = {}
    for item in source_rows:
        matched = [row['id'] for row in records if row['text'].strip() == str(item['text']).strip()]
        assert len(matched) == 1, '조회 문단이 검토된 원문과 일치하지 않습니다.'
        citation_sources[str(item['id'])] = matched[0]
    cited = [number for group in re.findall(r'Sources \(([\d,\s]+)\)', str(answer)) for number in re.findall(r'\d+', group)]
    assert cited and all(number in citation_sources for number in cited), '출처 인용 번호를 확인하지 못했습니다.'
    report.update(query_citation_sources=citation_sources, query_citations_verified=True)
    report.update(status='completed', query_seconds=round(time.monotonic() - begin, 2), answer=answer,
                  context={key: value.to_dict(orient='records') if hasattr(value, 'to_dict') else value
                           for key, value in context.items()})


try:
    # 의존성의 콘솔 진단도 파일에 남기지 않는다. 상세 결과는 명시적 실험 산출물에만 저장한다.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        asyncio.run(main())
except Exception as exc:
    report.update(status='failed', error_type=type(exc).__name__)
finally:
    report['elapsed_seconds'] = round(time.monotonic() - started, 2)
    result_name = 'trial-query-result.json' if args.query_only else ('trial-resume-result.json' if args.resume_embeddings else 'trial-result.json')
    (root / result_name).write_text(json.dumps(report, ensure_ascii=False, default=str, indent=2), encoding='utf-8')
print(json.dumps({key: value for key, value in report.items() if key not in {'sources', 'context', 'answer'}}, ensure_ascii=True))
sys.exit(0 if report.get('status') == 'completed' else 1)
