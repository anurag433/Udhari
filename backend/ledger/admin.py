from django.contrib import admin

from .models import User


@admin.register(User)
class AccountDirectory(admin.ModelAdmin):
    list_display = ('username', 'full_name', 'is_active', 'is_staff', 'is_superuser')
    search_fields = ('username', 'full_name')
    fields = (*list_display, 'date_joined', 'last_login')
    readonly_fields = fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
