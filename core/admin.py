from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import *
@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets=UserAdmin.fieldsets+(("Datus permissions",{"fields":("role",)}),)
    add_fieldsets=UserAdmin.add_fieldsets+(("Datus permissions",{"fields":("role",)}),)
    list_display=("username","email","first_name","last_name","role","is_active")
@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin): list_display=("name","sort_order","active")
@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin): list_display=("name","current","archived")
@admin.register(Student)
class StudentAdmin(admin.ModelAdmin): search_fields=("full_name",); list_display=("full_name","id")
@admin.register(Enrollment)
class EnrollmentAdmin(admin.ModelAdmin):
    list_display=("student","school_class","academic_year","parent_email","second_parent_email")
    list_filter=("school_class","academic_year")
    search_fields=("student__full_name","parent_email")
@admin.register(TeacherAssignment)
class TeacherAssignmentAdmin(admin.ModelAdmin): list_display=("teacher","school_class","academic_year")
@admin.register(AcademicReport)
class AcademicReportAdmin(admin.ModelAdmin):
    list_display=("enrollment","status","uploaded_by","uploaded_at")
    list_filter=("status","enrollment__school_class","enrollment__academic_year")
@admin.register(EmailBatch)
class EmailBatchAdmin(admin.ModelAdmin): list_display=("school_class","academic_year","status","initiated_by","created_at")
@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin): list_display=("student_name","recipient","status","sent_at"); list_filter=("status",)
@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin): list_display=("action","actor","created_at"); readonly_fields=("actor","action","details","created_at")
