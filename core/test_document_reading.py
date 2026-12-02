from datetime import date
from html.parser import HTMLParser
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from .document_reading import DocumentReader, practice_repositories, github_repository
from .models import Document, Event, Profile
from .permissions import documents_for


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []
        self.hidden = 0
    def handle_starttag(self, tag, attrs):
        if tag == 'details' or self.hidden:
            self.hidden += 1
    def handle_endtag(self, tag):
        if self.hidden:
            self.hidden -= 1
    def handle_data(self, data):
        if not self.hidden:
            self.values.append(data)


class DocumentReadingTests(TestCase):
    def test_related_session_repositories_are_explicit_scoped_and_separate_from_direct_links(self):
        self.target.body='# 같은 제목\n\n실습 저장소: https://github.com/example/related-lab\n\n내용'
        self.target.save(update_fields=['body'])
        result=self.read()
        self.assertEqual(result['repositories'],[])
        related=result['related_repositories']
        self.assertEqual([repo['url'] for repo in related],['https://github.com/example/related-lab'])
        self.assertEqual([s['id'] for s in related[0]['sessions']],[self.target.pk])
        self.doc.body='# 본문 제목\n\n관련 세션: 같은 제목 (개정판) (../sessions/세션 '+ 'b'*32 +'.md)\n\n본문'
        revised=DocumentReader(self.doc,documents_for(self.user)).presentation()
        self.assertEqual(revised['related_repositories'][0]['url'],'https://github.com/example/related-lab')
        # 같은 제목/다음 버전으로는 연결하지 않는다.
        self.doc.body='# 본문 제목\n\n다음 버전: 같은 제목 (../sessions/세션 '+ 'b'*32 +'.md)\n\n본문'
        self.assertEqual(DocumentReader(self.doc,documents_for(self.user)).presentation()['related_repositories'],[])
        self.doc.body='# 본문 제목\n\n관련 세션: 잘못된 주소 (//[.md)\n\n본문'
        self.assertEqual(DocumentReader(self.doc,documents_for(self.user)).presentation()['related_repositories'],[])
        Document.objects.create(id='EDU-SYNTH-FINANCE',title='비공개 세션',department='finance',
            source_reference='exports/sessions/비공개 '+ 'e'*32 +'.md',
            body='# 비공개 세션\n\n실습 저장소: https://github.com/private/secret-lab\n\n비공개')
        self.doc.body='# 본문 제목\n\n관련 세션: 비공개 (../sessions/비공개 '+ 'e'*32 +'.md)\n\n본문'
        self.assertEqual(DocumentReader(self.doc,documents_for(self.user)).presentation()['related_repositories'],[])
        manager=DocumentReader(self.doc,documents_for(self.finance)).presentation()
        self.assertEqual(manager['related_repositories'][0]['url'],'https://github.com/private/secret-lab')
        self.doc.body='# 본문 제목\n\n관련 세션: 같은 제목 (../sessions/없는경로 '+ 'b'*32 +'.md)\n\n본문'
        self.assertEqual(DocumentReader(self.doc,documents_for(self.user)).presentation()['related_repositories'],[])

    def test_practice_repository_property_takes_precedence_and_does_not_mutate_source(self):
        body='# 본문 제목\n\n실습 저장소: https://github.com/example/current-lab\n\n지난 실습 저장소: https://github.com/example/old-lab\n'
        self.doc.body=body
        repos=practice_repositories(self.doc)
        self.assertEqual([r['url'] for r in repos],['https://github.com/example/current-lab'])
        self.assertEqual(self.doc.body,body)
        self.doc.save(update_fields=['body'])
        response=self.client.get(f'/documents/{self.doc.pk}/')
        self.assertContains(response,'GitHub 실습 저장소')
        self.assertNotContains(response,'원본을 읽기 좋게 표시했습니다')
        self.assertContains(response,'href="https://github.com/example/current-lab"')

    def test_only_explicit_repo_context_is_used_not_reference_organization_or_guesses(self):
        self.doc.body='참고: https://github.com/reference/library\n실습 저장소: https://github.com/example\n실습 저장소: https://github.com/example/<저장소>.git\n```sh\ngit clone https://github.com/example/practice.git\n```\n**실습 저장소**: [지난 회차](https://github.com/example/practice/tree/main)\n'
        repos=practice_repositories(self.doc)
        self.assertEqual([r['url'] for r in repos],['https://github.com/example/practice'])
        self.assertIn('본문',repos[0]['evidence'])
        for value in ('javascript:alert(1)','https://github.com.evil/x/y','https://user@github.com/x/y','https://github.com:bad/x/y','https://github.com/x/..','https://github.com/x/%0ay','//github.com/x/y','http://github.com/x/y','https://github.com/orgs/example/repositories'):
            self.assertIsNone(github_repository(value),value)
        self.doc.body='관련 세션: 같은 제목 (../sessions/세션.md)\n[참고](https://github.com/example/library)'
        self.assertEqual(practice_repositories(self.doc),[])
        self.doc.save(update_fields=['body'])
        response=self.client.get(f'/documents/{self.doc.pk}/')
        self.assertContains(response,'연결된 저장소 없음 / 미확인')

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('education-reader')
        Profile.objects.create(user=cls.user, role='education')
        cls.finance = get_user_model().objects.create_user('finance-reader')
        Profile.objects.create(user=cls.finance, role='finance')
        cls.doc = Document.objects.create(id='a' * 32, title='본문 제목', department='education',
            document_date=date(2026,11,20), source_reference='exports/docs/본문 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.md',
            body='# 본문 제목\n\n담당 부서: 교육·지식관리부\n작성일: 2026년 11월 20일\n관련 세션: 같은 제목 (../sessions/%EC%84%B8%EC%85%98 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.md)\n문서 유형: 가이드\n\n## 작은 제목\n\n- 항목 **강조**\n\n| 열 | 값 |\n| --- | --- |\n| 원본 | 0 |\n\n```python\nprint("hello")\n```\n\n[외부 문서](https://example.com/guide)')
        cls.target = Document.objects.create(id='EDU-2026-H2-01', title='같은 제목', department='education', source_reference='exports/sessions/세션 ' + 'b'*32 + '.md', body='첫 번째 세션')
        cls.other = Document.objects.create(id='EDU-2026-H1-01', title='같은 제목', department='education', source_reference='exports/sessions/세션 ' + 'c'*32 + '.md', body='다른 세션')
        cls.secret = Document.objects.create(id='DOC-FINANCE', title='SECRET-TITLE', department='finance', source_reference='exports/sessions/비공개 ' + 'd'*32 + '.md', source_url='https://example.notion.site/'+'d'*32, body='SECRET-BODY')

    def setUp(self):
        self.client.force_login(self.user)

    def read(self, body=None, user=None):
        self.doc.refresh_from_db()
        if body is not None:
            self.doc.body = body
        return DocumentReader(self.doc, documents_for(user or self.user)).presentation()

    def test_headings_tables_code_and_external_links_are_formatted(self):
        result = self.read()
        html = str(result['body'])
        for value in ('<h2>작은 제목</h2>', '<ul>', '<strong>강조</strong>', '<table>', '<td>0</td>', '<pre><code>', 'href="https://example.com/guide"', 'rel="noopener noreferrer"'):
            self.assertIn(value, html)
        self.assertNotIn('# 본문 제목', html)
        self.assertNotIn('담당 부서:', html)
        self.assertNotIn('관련 세션:', html)
        attributes = dict(result['attributes'])
        self.assertNotIn('작성일', attributes)
        self.assertNotIn('담당 부서', attributes)
        self.assertIn('관련 세션', attributes)
        self.assertIn('/documents/EDU-2026-H2-01/', attributes['관련 세션'])
        self.assertNotIn('%EC', attributes['관련 세션'])
        self.assertNotIn('bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', attributes['관련 세션'])

    def test_technical_id_is_not_primary_display_but_original_links_and_api_ids_survive(self):
        listing = self.client.get('/documents/')
        text = VisibleText(); text.feed(listing.content.decode())
        self.assertNotIn(self.doc.pk, ''.join(text.values))
        self.assertIn('EDU-2026-H2-01', ''.join(text.values))
        self.assertContains(listing, f'/documents/{self.doc.pk}/')
        page = self.client.get(f'/documents/{self.doc.pk}/')
        text = VisibleText(); text.feed(page.content.decode())
        self.assertNotIn(self.doc.pk, ''.join(text.values))
        self.assertContains(page, '출처 추적 정보')
        event = Event.objects.create(id='EVT-READ', title='행사')
        self.doc.events.add(event)
        response = self.client.get('/api/v1/events/EVT-READ/').json()
        self.assertEqual(response['data']['documents'][0]['id'], self.doc.pk)
        self.assertEqual(response['data']['documents'][0]['source_reference'], self.doc.source_reference)

    def test_same_titles_remain_distinct_and_are_not_resolved_by_title(self):
        html = self.client.get('/documents/?q=같은 제목').content.decode()
        self.assertIn('/documents/EDU-2026-H2-01/', html)
        self.assertIn('/documents/EDU-2026-H1-01/', html)
        self.assertIn('첫 번째 세션', self.client.get('/documents/EDU-2026-H2-01/').content.decode())
        self.assertIn('다른 세션', self.client.get('/documents/EDU-2026-H1-01/').content.decode())
        result = self.read('같은 제목 (../missing/같은 제목.md)')
        self.assertNotIn('href=', str(result['body']))
        self.assertIn('내부 연결 미확인', result['body'])

    def test_forbidden_reference_is_not_resolved_or_enriched(self):
        body = '[원문에 있는 이름](../sessions/비공개%20'+'d'*32+'.md)'
        result = self.read(body)
        self.assertNotIn('href=', result['body'])
        self.assertNotIn('SECRET', result['body'])
        self.assertIn('내부 연결 미확인', result['body'])
        self.assertIn('/documents/DOC-FINANCE/', self.read(body, user=self.finance)['body'])
        self.assertEqual(self.client.get('/documents/DOC-FINANCE/').status_code,404)
        external = self.read('[노션 원문](https://example.notion.site/'+'d'*32+')')
        self.assertNotIn('href=', external['body'])

    def test_unknown_encoded_links_assets_and_traversal_are_text_without_file_access(self):
        body = '관련 이름 (../%EC%97%86%EC%9D%8C/미확보.md)\n\n![사진](../../secret.png)\n\n[첨부](../../secret.pdf)\n\n[로컬](file:///etc/passwd)\n\n[외부 이미지](https://example.com/photo.svg)'
        with patch('builtins.open', side_effect=AssertionError('reader must not open files')):
            result = self.read(body)
        html = str(result['body'])
        self.assertNotIn('<img', html)
        self.assertNotIn('href=', html)
        self.assertNotIn('%EC', html)
        self.assertIn('이미지 미확보', html)
        self.assertIn('첨부파일 미확보', html)

    def test_raw_html_scripts_and_dangerous_urls_cannot_execute(self):
        body = '<script>alert(1)</script>\n<img src=x onerror=alert(1)>\n<iframe src="https://example.com"></iframe>\n\n[bad](javascript:alert(1))\n[bad](data:text/html,evil)\n[bad](//evil.example)\n[bad](https://example.com/%0aevil)\n[bad](https://user:password@example.com/)'
        html = str(self.read(body)['body'])
        self.assertNotIn('<script',html)
        self.assertNotIn('<img',html)
        self.assertNotIn('<iframe',html)
        self.assertNotIn('href=',html)
        self.assertNotIn(' onerror=',html.replace('&lt;img src=x onerror=alert(1)&gt;',''))

    def test_code_is_escaped_and_not_rewritten_as_navigation(self):
        html = str(self.read('```html\n<script>alert(1)</script>\n명령 (../%EC/파일.md)\n```')['body'])
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('../%EC/파일.md', html)
        self.assertNotIn('href=', html)

    def test_only_known_aside_wrappers_are_omitted_and_contents_remain(self):
        html = str(self.read('<aside>\n\n중요한 **내용**\n\n</aside>\n\n<article>원문 HTML</article>')['body'])
        self.assertIn('<strong>내용</strong>', html)
        self.assertNotIn('&lt;aside',html)
        self.assertIn('&lt;article&gt;',html)

    def test_missing_body_and_meaningful_document_ids(self):
        doc = Document.objects.create(id='DOC-OPS-01', title='운영 문서', department='operations')
        page = self.client.get('/documents/DOC-OPS-01/')
        self.assertContains(page,'본문을 확보하지 못했습니다')
        self.assertContains(page,'DOC-OPS-01')
        self.assertEqual(doc.human_id,'DOC-OPS-01')
        self.doc.body = '# 본문 제목\n\n문서 ID: DOC-2026-01\n\n내용'
        self.assertEqual(self.doc.human_id,'DOC-2026-01')

    def test_nonduplicate_metadata_and_unknown_first_paragraph_are_not_discarded(self):
        self.doc.document_date = None
        self.doc.save(update_fields=['document_date'])
        self.assertIn('작성일',dict(self.read()['attributes']))
        self.assertIn('중요한 서문',self.read('# 본문 제목\n\n중요한 서문\n\n## 본문')['body'])
        self.assertIn('<h1>다른 제목</h1>',self.read('# 다른 제목\n\n내용')['body'])

    def test_reading_does_not_mutate_source_or_create_relationships(self):
        before = (self.doc.body,self.doc.source_reference,self.doc.pk)
        self.client.get(f'/documents/{self.doc.pk}/')
        self.doc.refresh_from_db()
        self.assertEqual((self.doc.body,self.doc.source_reference,self.doc.pk),before)
        self.assertFalse(Document.events.through.objects.exists())
        self.assertEqual(self.client.post(f'/documents/{self.doc.pk}/', {'body':'overwrite'}).status_code,405)
        self.client.logout()
        self.assertEqual(self.client.get(f'/documents/{self.doc.pk}/').status_code,302)

    def test_fenced_aside_markup_is_preserved_as_code(self):
        html = str(self.read('```html\n<aside>\n원문 예시\n</aside>\n```')['body'])
        self.assertIn('&lt;aside&gt;', html)
        self.assertIn('&lt;/aside&gt;', html)

    def test_ambiguous_registered_source_and_unknown_original_url_stay_unlinked(self):
        Document.objects.create(id='DOC-DUPLICATE', title='출처 중복', department='education', source_reference=self.target.source_reference)
        html = str(self.read('[이름](../sessions/%EC%84%B8%EC%85%98%20'+'b'*32+'.md)')['body'])
        self.assertNotIn('href=', html)
        self.assertIn('내부 연결 미확인',html)
        self.doc.source_url = 'javascript:alert(1)'
        self.doc.save(update_fields=['source_url'])
        self.assertIsNone(self.read()['source_url'])
        self.doc.source_url = 'https://example.com/original'
        self.doc.save(update_fields=['source_url'])
        self.assertEqual(self.read()['source_url'], 'https://example.com/original')
        self.assertContains(self.client.get(f'/documents/{self.doc.pk}/'), '확인된 원본 열기')

    def test_same_folder_export_reference_and_existing_markdown_labels(self):
        self.doc.source_reference = 'exports/sessions/source.md'
        self.doc.save(update_fields=['source_reference'])
        html = str(self.read('같은 제목 (%EC%84%B8%EC%85%98%20'+'b'*32+'.md)')['body'])
        self.assertIn('/documents/EDU-2026-H2-01/',html)
        self.assertNotIn('%EC',html)
        html = str(self.read('[../%EC%84%B8%EC%85%98.md](https://example.com/guide)')['body'])
        self.assertIn('세션',html)
        self.assertNotIn('%EC',html)
