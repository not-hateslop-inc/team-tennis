from django.contrib import admin

from .models import Document, EventDocument, ReviewAction, ReviewEvent


admin.site.register(ReviewEvent)
admin.site.register(Document)
admin.site.register(EventDocument)


@admin.register(ReviewAction)
class ReviewActionAdmin(admin.ModelAdmin):
    exclude = ('demo_key',)
    readonly_fields = ('review_status',)
