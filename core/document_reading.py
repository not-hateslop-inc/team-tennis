"""원본을 바꾸지 않는 읽기 전용 표현. 파일/네트워크 접근 없이 허용된 DB 출처만 연결한다."""
import re
from html import escape, unescape
from pathlib import PurePosixPath
from posixpath import dirname, join, normpath
from urllib.parse import unquote, urlsplit

import nh3
from django.urls import reverse
from django.utils.safestring import mark_safe
from markdown_it import MarkdownIt

TECHNICAL_ID = re.compile(r'(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})', re.I)
EXPORT_REF = re.compile(r'([^,\n]+?) \(((?:\.\.?/[^:\n]*?|[^():\n]+?)\.(?:md|csv)(?:#[^\s)]*)?)\)')
EXPORT_KEYS = {'주제 계열', '담당 부서', '작성일', '기준일', '반기', '담당자', '관련 세션', '문서 유형', '난이도',
               '과제', '관련 문서', 'EDU-ID', '문서 ID', 'DOC-ID', '교육일', '상태', '실습 저장소', '다음 버전', '이전 버전', '선수 세션', '후속 세션'}
DUPLICATE_KEYS = {'작성일', '기준일', '담당 부서', '상태', 'EDU-ID', '문서 ID', 'DOC-ID'}
ASSETS = {'.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.pdf', '.zip', '.xlsx', '.csv', '.mp4', '.mp3', '.docx'}
CLEANER = nh3.Cleaner(tags={'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'a', 'span', 'strong', 'em', 's',
    'ul', 'ol', 'li', 'blockquote', 'pre', 'code', 'hr', 'br', 'table', 'thead', 'tbody', 'tr', 'th', 'td'},
    attributes={'a': {'href'}}, allowed_classes={'span': {'link-note', 'missing-asset'}}, url_schemes={'https', 'http'})


def split_export(document):
    lines = (document.body or '').splitlines()
    # 일반 Markdown의 첫 문단을 속성으로 오인하지 않는다.
    if not lines or lines[0] != '# ' + document.title:
        return {}, document.body or ''
    content = lines[1:]
    while content and not content[0].strip():
        content = content[1:]
    metadata = {}
    index = 0
    for line in content:
        if not line.strip():
            break
        key, separator, value = line.partition(': ')
        if not separator or key not in EXPORT_KEYS or key in metadata:
            return {}, '\n'.join(content)
        metadata[key] = value
        index += 1
    if not metadata:
        return {}, '\n'.join(content)
    return metadata, '\n'.join(content[index:]).lstrip('\n')


def human_id(document):
    if not TECHNICAL_ID.fullmatch(str(document.pk)):
        return str(document.pk)
    metadata, _ = split_export(document)
    for key in ('EDU-ID', '문서 ID', 'DOC-ID'):
        value = metadata.get(key, '')
        if re.fullmatch(r'(?:EDU|DOC|OPS)-[A-Za-z0-9-]+', value):
            return value
    return ''


def safe_external(url):
    value = unescape(url).strip()
    decoded = unquote(value)
    if any(ord(char) <= 32 or ord(char) == 127 for char in decoded) or '\\' in decoded:
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme.lower() in {'http', 'https'} and parts.hostname and not parts.username and not parts.password:
            return value
    except ValueError:
        pass
    return None


def readable_label(value):
    if value.startswith(('../', './')) or ('%' in value and re.search(r'\.(md|csv)(?:$|#)', value)):
        name = PurePosixPath(unquote(value).split('#')[0]).name
        value = re.sub(r' [0-9a-f]{32}(?=\.(?:md|csv)$)', '', name, flags=re.I)
        value = re.sub(r'\.(?:md|csv)$', '', value)
    return '관련 문서' if TECHNICAL_ID.fullmatch(value) else value


class DocumentReader:
    def __init__(self, document, visible_documents):
        self.document = document
        self.paths = {}
        self.original_urls = {}
        for target in visible_documents:
            if target.source_url:
                self.original_urls[target.source_url] = None if target.source_url in self.original_urls else target
            reference = target.source_reference
            if reference and not urlsplit(reference).scheme:
                key = normpath(unquote(reference))
                self.paths[key] = None if key in self.paths else target
        self.parser = MarkdownIt('js-default', {'html': False, 'linkify': False}).enable('table')
        self.parser.add_render_rule('text', self.text_rule())
        self.parser.add_render_rule('image', self.image_rule)
        self.parser.add_render_rule('link_close', self.close_rule)

    def destination(self, url):
        value = unescape(url).strip()
        decoded = unquote(value)
        if any(ord(c) < 32 or ord(c) == 127 for c in decoded) or '\\' in decoded or value.startswith('//'):
            return None, '연결 미확인'
        try:
            parts = urlsplit(value)
        except ValueError:
            return None, '연결 미확인'
        extension = PurePosixPath(unquote(parts.path)).suffix.lower()
        if parts.scheme or parts.netloc:
            external = safe_external(value)
            if not external:
                return None, '안전하지 않은 연결'
            host = (parts.hostname or '').lower()
            if host == 'notion.so' or host.endswith('.notion.so') or host == 'notion.site' or host.endswith('.notion.site'):
                target = self.original_urls.get(external)
                return (reverse('document-detail', args=[target.pk]), '') if target else (None, '내부 연결 미확인')
            if extension in ASSETS:
                return None, '첨부파일 미확보'
            return external, ''
        if parts.path.startswith('/') or not parts.path or parts.query:
            return None, '내부 연결 미확인'
        if extension not in {'.md', '.csv'}:
            return None, '첨부파일 미확보'
        # 디코딩은 식별을 위한 것일 뿐, 제목/UUID 유사도로 관계를 확정하지 않는다.
        base = self.document.source_reference or ''
        target = self.paths.get(normpath(join(dirname(unquote(base)), unquote(parts.path))))
        if target is None:
            return None, '내부 연결 미확인'
        return reverse('document-detail', args=[target.pk]), ''

    def named_reference(self, label, url):
        href, note = self.destination(url)
        label = escape(readable_label(label))
        if href:
            return f'<a href="{escape(href, quote=True)}">{label}</a>'
        return f'{label} <span class="link-note">({note})</span>'

    def text_rule(self):
        reader = self
        def text(renderer, tokens, index, options, env):
            value = tokens[index].content
            if tokens[index].meta.get('inside_link'):
                return escape(readable_label(value))
            if value in {'<aside>', '</aside>'}:
                return ''
            result, start = [], 0
            for match in EXPORT_REF.finditer(value):
                result.append(escape(value[start:match.start()]))
                result.append(reader.named_reference(match.group(1), match.group(2)))
                start = match.end()
            result.append(escape(value[start:]))
            return ''.join(result)
        return text

    @staticmethod
    def image_rule(renderer, tokens, index, options, env):
        label = readable_label(tokens[index].content) or '이미지'
        return f'<span class="missing-asset">이미지 미확보: {escape(label)}</span>'

    @staticmethod
    def close_rule(renderer, tokens, index, options, env):
        token = tokens[index]
        note = token.meta.get('note', '')
        suffix = f' <span class="link-note">({escape(note)})</span>' if note else ''
        return f'</{token.tag}>' + suffix

    def prepare(self, tokens):
        opened = []
        for token in tokens:
            if token.type == 'text' and opened:
                token.meta['inside_link'] = True
            if token.children:
                self.prepare(token.children)
            if token.type == 'link_open':
                href, note = self.destination(token.attrGet('href') or '')
                token.tag = 'a' if href else 'span'
                token.attrs = {'href': href} if href else {}
                opened.append((token.tag, note))
            elif token.type == 'link_close':
                token.tag, token.meta['note'] = opened.pop()

    def render(self, text, inline=False):
        tokens = self.parser.parseInline(text) if inline else self.parser.parse(text)
        self.prepare(tokens)
        html = self.parser.renderer.render(tokens, self.parser.options, {})
        # 원문이 아닌 허용 목록으로 정제한 결과만 safe로 지정한다.
        return mark_safe(CLEANER.clean(html))

    def duplicate_attribute(self, key, value):
        if key not in DUPLICATE_KEYS:
            return False
        if key in {'EDU-ID', '문서 ID', 'DOC-ID'}:
            return value == human_id(self.document)
        if key in {'작성일', '기준일'}:
            original = self.document.document_date if key == '작성일' else self.document.as_of
            return bool(original and value in {str(original), f'{original.year}년 {original.month}월 {original.day}일'})
        if key == '상태':
            return value == self.document.status
        names = {'education': '교육·지식관리부', 'operations': '운영·기획부', 'finance': '재무·회계부'}
        return value in {names.get(self.document.department), self.document.get_department_display()}

    def presentation(self):
        metadata, body = split_export(self.document)
        # 본문 미확보 문서도 실제 목록에서 읽은 속성은 표시한다. 본문으로 꾸미지는 않는다.
        stored = self.document.source_metadata
        metadata = {**{key:stored[key] for key in ('문서 유형','담당자','반기','관련 문서 ID')
                       if isinstance(stored.get(key),str)}, **metadata}
        # 포장 aside만 text 토큰에서 생략한다. 코드 블록의 같은 문자열은 보존한다.
        attributes = []
        for label, value in metadata.items():
            if label == '실습 저장소' or self.duplicate_attribute(label, value):
                continue
            attributes.append((label, self.render(value, inline=True)))
        return {'body': self.render(body), 'repositories': practice_repositories(self.document),
                'related_repositories': self.related_practice_repositories(metadata),
                'attributes': attributes, 'source_url': safe_external(self.document.source_url or '')}

    def related_practice_repositories(self, metadata):
        """명시된 관련 세션의 정확한 출처만 따라간다. 버전/제목 유사성으로 상속하지 않는다."""
        found = {}
        for match in EXPORT_REF.finditer(metadata.get('관련 세션','')):
            reference = unquote(match.group(2))
            try:
                parts = urlsplit(reference)
            except ValueError:
                continue
            if any(ord(char)<32 or ord(char)==127 for char in reference):
                continue
            if parts.scheme or parts.netloc or parts.query or reference.startswith('/') or '\\' in reference:
                continue
            base = self.document.source_reference or ''
            target = self.paths.get(normpath(join(dirname(unquote(base)),parts.path)))
            if target is None or not str(target.pk).startswith('EDU-') or target.pk == self.document.pk:
                continue
            for repository in practice_repositories(target):
                item = found.setdefault(repository['url'],dict(repository,sessions=[]))
                if not any(session['id']==target.pk for session in item['sessions']):
                    item['sessions'].append({'id':target.pk,'title':target.title,
                        'href':reverse('document-detail',args=[target.pk]),'evidence':repository['evidence']})
        return list(found.values())


def github_repository(url):
    safe = safe_external(url)
    if not safe:
        return None
    parts = urlsplit(safe)
    try:
        if parts.scheme != 'https' or parts.hostname != 'github.com' or parts.port not in (None,443):
            return None
    except ValueError:
        return None
    segments = parts.path.strip('/').split('/')
    if len(segments) < 2:
        return None
    owner, name = segments[:2]
    if owner.lower() in {'orgs','organizations','users','topics','collections','settings','login','signup',
                         'features','marketplace','search','sponsors','notifications','explore'}:
        return None
    name = name.removesuffix('.git')
    if not all(re.fullmatch(r'[A-Za-z0-9_.-]+', value) and value not in {'.','..'} for value in (owner,name)):
        return None
    return f'https://github.com/{owner}/{name}'


def practice_repositories(document):
    metadata, _ = split_export(document)
    explicit = github_repository(metadata.get('실습 저장소', ''))
    if explicit:
        return [{'url': explicit, 'name': explicit.removeprefix('https://github.com/'), 'evidence': '원본 실습 저장소 속성'}]
    found = {}
    for number,line in enumerate((document.body or '').splitlines(),1):
        if not re.search(r'실습\s*저장소|제출\s*저장소|^\s*git clone\s+', line):
            continue
        for url in re.findall(r'https://github\.com/[^\s)>"`]+',line):
            repository = github_repository(url.rstrip('.,'))
            if repository:
                found.setdefault(repository, {'url':repository,'name':repository.removeprefix('https://github.com/'),
                    'evidence':f'원본 본문 {number}행의 저장소/clone 안내'})
    return list(found.values())
