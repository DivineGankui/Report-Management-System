
from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import (
    User,
    Student,
    Enrollment,
    SchoolClass,
    AcademicYear,
    AcademicReport,
    TeacherAssignment,
)


# =====================================================
# MULTIPLE FILE UPLOAD WIDGET
# =====================================================

class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        single_file_clean = super().clean

        if isinstance(data, (list, tuple)):
            return [
                single_file_clean(file, initial)
                for file in data
            ]

        return single_file_clean(data, initial)


# =====================================================
# USER CREATION FORM
# =====================================================

class UserCreateForm(UserCreationForm):

    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "role",
        )


# =====================================================
# STUDENT FORM
# =====================================================

class StudentForm(forms.ModelForm):

    class Meta:
        model = Student
        fields = ("full_name",)

        widgets = {
            "full_name": forms.TextInput(
                attrs={
                    "placeholder": "Student full name"
                }
            )
        }


# =====================================================
# ENROLLMENT FORM
# =====================================================

class EnrollmentForm(forms.ModelForm):

    class Meta:
        model = Enrollment

        fields = (
            "student",
            "school_class",
            "academic_year",
            "parent_email",
            "second_parent_email",
            "active",
        )

        widgets = {
            "parent_email": forms.EmailInput(),
            "second_parent_email": forms.EmailInput(),
        }


# =====================================================
# REPORT UPLOAD FORM
# =====================================================

class ReportUploadForm(forms.Form):

    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.all()
    )

    school_class = forms.ModelChoiceField(
        queryset=SchoolClass.objects.filter(active=True)
    )

    pdfs = MultipleFileField(
        required=True,
        help_text=(
            "Select one or more PDF files. "
            "Files are matched using student names "
            "in filenames and PDF text."
        ),
    )


# =====================================================
# REPORT REVIEW FORM
# =====================================================

class ReportReviewForm(forms.ModelForm):

    class Meta:
        model = AcademicReport

        fields = (
            "enrollment",
            "extracted_name",
            "status",
            "notes",
        )


# =====================================================
# ACADEMIC YEAR FORM
# =====================================================

class AcademicYearForm(forms.ModelForm):

    class Meta:
        model = AcademicYear

        fields = (
            "name",
            "start_date",
            "end_date",
            "current",
            "archived",
        )

        widgets = {
            "start_date": forms.DateInput(
                attrs={"type": "date"}
            ),
            "end_date": forms.DateInput(
                attrs={"type": "date"}
            ),
        }


# =====================================================
# TEACHER ASSIGNMENT FORM
# =====================================================

class TeacherAssignmentForm(forms.ModelForm):

    class Meta:
        model = TeacherAssignment

        fields = (
            "teacher",
            "school_class",
            "academic_year",
        )
