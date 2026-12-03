
from django.urls import path
from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),

    # Class management
    path("classes/add/", views.class_create, name="class_create"),
    path("classes/<int:pk>/", views.class_detail, name="class_detail"),

    # Student management
    path("students/add/", views.student_create, name="student_create"),
    path("students/enrol/", views.student_enrol, name="student_enrol"),
    path("students/import/", views.import_students, name="import_students"),
    path("students/template/", views.download_template, name="download_template"),

    # Academic years
    path("academic-years/", views.academic_years, name="years"),
    path("academic-years/add/", views.year_create, name="year_create"),

    # User management
    path("accounts/users/", views.users, name="users"),
    path("accounts/assign-teacher/", views.assign_teacher, name="assign_teacher"),

    # Reports
    path("reports/upload/", views.upload_reports, name="upload_reports"),
    path("reports/", views.reports_list, name="reports"),
    path("reports/<int:pk>/review/", views.report_review, name="report_review"),

    # Email distribution
    path("classes/<int:pk>/send/", views.send_class_reports, name="send_class_reports"),
    path("email-history/", views.email_history, name="email_history"),

    # Profile
    path("profile/", views.profile, name="profile"),
]
