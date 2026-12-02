from django.contrib.auth import get_user_model
from django.test import TestCase
from .models import Document, Profile


class DocumentTypeTests(TestCase):
    def setUp(self):
        user=get_user_model().objects.create_user('approved')
        Profile.objects.create(user=user,role='operations')
        self.client.force_login(user)

    def test_document_types_come_from_attributes_or_original_session_collection_and_include_all_departments(self):
        docs=[('MEETING','operations','회의록'),('NEW','finance','새 유형'),('ASSIGNMENT','education','과제 안내문')]
        for key,dept,kind in docs:
            Document.objects.create(id=key,title=key,department=dept,body=f'# {key}\n\n문서 유형: {kind}\n\n본문')
        Document.objects.create(id='MISSING',title='MISSING',department='finance')
        Document.objects.create(id='EDU-SOURCE',title='세션',department='education',source_reference='export/정기 교육 세션/세션.md')
        Document.objects.create(id='EDU-ID-ONLY',title='이름만 EDU',department='operations')
        response=self.client.get('/documents/')
        self.assertEqual(set(response.context['types']),{'회의록','새 유형','과제 안내문','미기록','정기 교육 세션'})
        self.assertEqual(response.context['page_obj'].paginator.count,6)
        self.assertNotContains(response,'<th>부서</th>')
        self.assertNotContains(response,'<th>본문</th>')
        for kind,key in [('회의록','MEETING'),('새 유형','NEW'),('정기 교육 세션','EDU-SOURCE')]:
            result=self.client.get('/documents/',{'type':kind,'q':key if kind!='정기 교육 세션' else ''})
            self.assertEqual([r.pk for r in result.context['page_obj']],[key])
        self.assertEqual(self.client.get('/documents/?type=미기록').context['page_obj'].paginator.count,2)
        self.assertEqual(self.client.get('/documents/?type=unknown').context['page_obj'].paginator.count,0)
        for index in range(26):
            title=f'TYPE-{index:02}'
            Document.objects.create(id=title,title=title,department='operations',body=f'# {title}\n\n문서 유형: 새 유형\n\n본문')
        page=self.client.get('/documents/',{'type':'새 유형','q':'TYPE-'})
        self.assertEqual(page.context['page_obj'].paginator.count,26)
        self.assertContains(page,'type=')
        self.assertContains(page,'page=2')
        next_page=self.client.get('/documents/',{'type':'새 유형','q':'TYPE-','page':2})
        self.assertEqual(len(next_page.context['page_obj']),1)
