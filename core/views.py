
from datetime import datetime
from io import BytesIO

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from openpyxl import load_workbook, Workbook

from .models import (
    User,
    SchoolClass,
    AcademicYear,
    Student,
    Enrollment,
    TeacherAssignment,
    AcademicReport,
    EmailBatch,
    EmailLog,
    AuditEvent,
)

from .forms import (
    StudentForm,
    EnrollmentForm,
    AcademicYearForm,
    UserCreateForm,
    TeacherAssignmentForm,
    ReportUploadForm,
    ReportReviewForm,
)

from .decorators import admin_required
from .utils import extract_pdf_text, find_student_match


# =========================================================
# HELPER FUNCTIONS
# =========================================================

def is_admin(user):
    return user.is_superuser or user.role == "ADMIN"


def teacher_class_ids(user, year):
    return TeacherAssignment.objects.filter(
        teacher=user,
        academic_year=year
    ).values_list("school_class_id", flat=True)


def teacher_has_access(user, school_class, year):
    if is_admin(user):
        return True

    return TeacherAssignment.objects.filter(
        teacher=user,
        school_class=school_class,
        academic_year=year
    ).exists()


def get_selected_year(request):
    year_id = request.GET.get("year") or request.POST.get("year")

    if year_id:
        return get_object_or_404(AcademicYear, pk=year_id)

    return AcademicYear.objects.filter(current=True).first()


def create_audit(request, action, details=""):
    AuditEvent.objects.create(
        actor=request.user,
        action=action,
        details=str(details)
    )


def get_accessible_reports(user):
    reports = AcademicReport.objects.select_related(
        "enrollment__student",
        "enrollment__school_class",
        "enrollment__academic_year",
        "uploaded_by"
    )

    if is_admin(user):
        return reports

    assignments = TeacherAssignment.objects.filter(
        teacher=user
    ).values_list("school_class_id", "academic_year_id")

    permission_filter = Q(pk__in=[])

    for class_id, year_id in assignments:
        permission_filter |= Q(
            enrollment__school_class_id=class_id,
            enrollment__academic_year_id=year_id
        )

    return reports.filter(permission_filter)


def valid_pdf(uploaded_file, max_size=20 * 1024 * 1024):
    """
    Check PDF extension, file size and PDF signature.
    Maximum file size: 20 MB.
    """

    if not uploaded_file:
        return False

    if not uploaded_file.name.lower().endswith(".pdf"):
        return False

    if uploaded_file.size > max_size:
        return False

    try:
        uploaded_file.seek(0)
        signature = uploaded_file.read(5)
        uploaded_file.seek(0)

        return signature == b"%PDF-"

    except Exception:
        return False


def clean_email_addresses(*addresses):
    """
    Remove blank and duplicate addresses and validate the remaining ones.
    """

    recipients = []
    seen = set()

    for address in addresses:
        address = (address or "").strip()

        if not address:
            continue

        key = address.casefold()

        if key in seen:
            continue

        validate_email(address)

        seen.add(key)
        recipients.append(address)

    return recipients


# =========================================================
# PROFILE
# =========================================================

@login_required
def profile(request):
    return render(request, "core/profile.html")


# =========================================================
# DASHBOARD
# =========================================================

@login_required
def dashboard(request):

    years = AcademicYear.objects.all()
    year = get_selected_year(request)

    classes = SchoolClass.objects.filter(active=True)

    if year and not is_admin(request.user):
        classes = classes.filter(
            id__in=teacher_class_ids(request.user, year)
        )

    rows = []

    if year:

        class_ids = list(classes.values_list("id", flat=True))

        enrollment_counts = dict(
            Enrollment.objects.filter(
                academic_year=year,
                school_class_id__in=class_ids
            ).values_list("school_class_id").annotate(
                total=Count("id")
            )
        )

        report_counts = dict(
            AcademicReport.objects.filter(
                enrollment__academic_year=year,
                enrollment__school_class_id__in=class_ids
            ).values_list(
                "enrollment__school_class_id"
            ).annotate(total=Count("id"))
        )

        sent_counts = dict(
            EmailLog.objects.filter(
                batch__academic_year=year,
                batch__school_class_id__in=class_ids,
                status=EmailLog.Status.SENT
            ).values_list(
                "batch__school_class_id"
            ).annotate(total=Count("id"))
        )

        for school_class in classes:

            rows.append({
                "class": school_class,
                "students": enrollment_counts.get(
                    school_class.id, 0
                ),
                "reports": report_counts.get(
                    school_class.id, 0
                ),
                "sent": sent_counts.get(
                    school_class.id, 0
                )
            })

        students = Enrollment.objects.filter(
            academic_year=year,
            school_class_id__in=class_ids
        ).count()

        reports = AcademicReport.objects.filter(
            enrollment__academic_year=year,
            enrollment__school_class_id__in=class_ids
        ).count()

        sent = EmailLog.objects.filter(
            batch__academic_year=year,
            batch__school_class_id__in=class_ids,
            status=EmailLog.Status.SENT
        ).count()

    else:
        students = reports = sent = 0

    context = {
        "years": years,
        "year": year,
        "rows": rows,
        "students": students,
        "reports": reports,
        "sent": sent,
        "is_admin": is_admin(request.user),
    }

    return render(request, "core/dashboard.html", context)


# =========================================================
# CLASS DETAILS
# =========================================================

@login_required
def class_detail(request, pk):

    school_class = get_object_or_404(
        SchoolClass,
        pk=pk
    )

    year = get_selected_year(request)

    if not year:
        messages.warning(
            request,
            "Create an academic year first."
        )
        return redirect("dashboard")

    if not teacher_has_access(request.user, school_class, year):
        messages.error(
            request,
            "You are not assigned to this class for the selected academic year."
        )
        return redirect("dashboard")

    enrollments = Enrollment.objects.filter(
        school_class=school_class,
        academic_year=year
    ).select_related("student", "school_class", "academic_year")

    query = request.GET.get("q", "").strip()

    if query:
        enrollments = enrollments.filter(
            student__full_name__icontains=query
        )

    context = {
        "school_class": school_class,
        "year": year,
        "enrollments": enrollments,
        "q": query,
        "is_admin": is_admin(request.user),
    }

    return render(request, "core/class_detail.html", context)


# =========================================================
# STUDENT MANAGEMENT
# =========================================================

@login_required
@admin_required
def student_create(request):

    if request.method == "POST":
        form = StudentForm(request.POST)

        if form.is_valid():

            student = form.save()

            create_audit(
                request,
                "STUDENT_CREATED",
                student.full_name
            )

            messages.success(
                request,
                "Student record created successfully."
            )

            return redirect("student_enrol")

    else:
        form = StudentForm()

    return render(request, "core/form.html", {
        "form": form,
        "title": "Add student",
        "subtitle": "Create a student identity record."
    })


@login_required
@admin_required
def student_enrol(request):

    if request.method == "POST":
        form = EnrollmentForm(request.POST)

        if form.is_valid():

            enrollment = form.save()

            create_audit(
                request,
                "ENROLLMENT_CREATED",
                enrollment
            )

            messages.success(
                request,
                "Student enrolled successfully."
            )

            return redirect(
                "class_detail",
                pk=enrollment.school_class_id
            )

    else:
        form = EnrollmentForm()

    return render(request, "core/form.html", {
        "form": form,
        "title": "Enrol student",
        "subtitle": "Add class and parent contact details for an academic year."
    })


# =========================================================
# ACADEMIC YEARS
# =========================================================

@login_required
@admin_required
def academic_years(request):

    years = AcademicYear.objects.all()

    return render(request, "core/years.html", {
        "years": years
    })


@login_required
@admin_required
def year_create(request):

    form = AcademicYearForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        year = form.save()

        create_audit(
            request,
            "ACADEMIC_YEAR_CREATED",
            year.name
        )

        messages.success(
            request,
            "Academic year saved successfully."
        )

        return redirect("years")

    return render(request, "core/form.html", {
        "form": form,
        "title": "Add academic year",
        "subtitle": "Historical records remain attached to their original year."
    })


# =========================================================
# USER MANAGEMENT
# =========================================================

@login_required
@admin_required
def users(request):

    if request.method == "POST":

        form = UserCreateForm(request.POST)

        if form.is_valid():

            user = form.save()

            create_audit(
                request,
                "USER_CREATED",
                f"{user.username} ({user.role})"
            )

            messages.success(
                request,
                "Account created successfully."
            )

            return redirect("users")

    else:
        form = UserCreateForm()

    all_users = User.objects.all().order_by("username")

    return render(request, "core/users.html", {
        "users": all_users,
        "form": form
    })


@login_required
@admin_required
def assign_teacher(request):

    form = TeacherAssignmentForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        assignment = form.save()

        create_audit(
            request,
            "TEACHER_ASSIGNED",
            assignment
        )

        messages.success(
            request,
            "Teacher assignment saved successfully."
        )

        return redirect("users")

    return render(request, "core/form.html", {
        "form": form,
        "title": "Assign class teacher",
        "subtitle": "Teacher access is limited to assigned class and academic year."
    })


# =========================================================
# EXCEL STUDENT IMPORT
# =========================================================

@login_required
@admin_required
def import_students(request):

    result = None

    if request.method == "POST":

        workbook_file = request.FILES.get("workbook")

        if not workbook_file:
            messages.error(request, "Please select an Excel workbook.")

        elif not workbook_file.name.lower().endswith((".xlsx", ".xlsm")):
            messages.error(request, "Please upload an Excel .xlsx or .xlsm file.")

        else:

            try:
                workbook = load_workbook(
                    workbook_file,
                    data_only=True,
                    read_only=True
                )

                worksheet = workbook.active

                if worksheet.max_row < 2:
                    raise ValueError("The workbook contains no student records.")

                headers = {
                    str(cell.value).strip().lower(): index
                    for index, cell in enumerate(worksheet[1])
                    if cell.value
                }

                required = [
                    "full name",
                    "class",
                    "parent/ guardian email",
                    "academic year"
                ]

                missing = [
                    header for header in required
                    if header not in headers
                ]

                if missing:
                    raise ValueError(
                        "Missing columns: " + ", ".join(missing)
                    )

                created = 0
                updated = 0
                skipped = 0
                errors = []

                second_email_header = "second parent/guardian email"

                for row_number, row in enumerate(
                    worksheet.iter_rows(min_row=2, values_only=True),
                    start=2
                ):

                    try:

                        name = row[headers["full name"]]
                        class_name = row[headers["class"]]
                        parent = row[headers["parent/ guardian email"]]
                        year_name = row[headers["academic year"]]

                        if not all([name, class_name, parent, year_name]):
                            skipped += 1
                            continue

                        name = str(name).strip()
                        class_name = str(class_name).strip()
                        parent = str(parent).strip()
                        year_name = str(year_name).strip()

                        validate_email(parent)

                        second_parent = ""

                        if second_email_header in headers:
                            second_parent = str(
                                row[headers[second_email_header]] or ""
                            ).strip()

                            if second_parent:
                                validate_email(second_parent)

                        school_class = SchoolClass.objects.get(
                            name__iexact=class_name
                        )

                        year = AcademicYear.objects.get(
                            name=year_name
                        )

                        with transaction.atomic():

                            student, student_created = (
                                Student.objects.get_or_create(
                                    full_name=name
                                )
                            )

                            enrollment, enrollment_created = (
                                Enrollment.objects.update_or_create(
                                    student=student,
                                    academic_year=year,
                                    defaults={
                                        "school_class": school_class,
                                        "parent_email": parent,
                                        "second_parent_email": second_parent,
                                    }
                                )
                            )

                        if enrollment_created:
                            created += 1
                        else:
                            updated += 1

                    except (
                        SchoolClass.DoesNotExist,
                        AcademicYear.DoesNotExist,
                        ValidationError,
                        IndexError,
                        TypeError,
                        ValueError
                    ) as exc:

                        skipped += 1
                        errors.append(
                            f"Row {row_number}: {str(exc)}"
                        )

                workbook.close()

                create_audit(
                    request,
                    "EXCEL_IMPORT",
                    f"Created {created}; updated {updated}; skipped {skipped}"
                )

                result = {
                    "created": created,
                    "updated": updated,
                    "skipped": skipped,
                    "errors": errors[:20],
                }

                messages.success(
                    request,
                    "Excel import processing completed."
                )

            except Exception as exc:

                messages.error(
                    request,
                    f"Import failed: {exc}"
                )

    return render(request, "core/import.html", {
        "result": result
    })


# =========================================================
# PDF REPORT UPLOAD
# =========================================================

@login_required
def upload_reports(request):

    form = ReportUploadForm(
        request.POST or None,
        request.FILES or None
    )

    summary = []

    if request.method == "POST" and form.is_valid():

        year = form.cleaned_data["academic_year"]
        school_class = form.cleaned_data["school_class"]

        if not teacher_has_access(request.user, school_class, year):

            messages.error(
                request,
                "You are not assigned to this class and academic year."
            )

            return redirect("dashboard")

        enrollments = list(
            Enrollment.objects.filter(
                academic_year=year,
                school_class=school_class,
                active=True
            ).select_related("student")
        )

        files = request.FILES.getlist("pdfs")

        if not files:
            messages.warning(request, "Please select at least one PDF file.")

        else:

            for uploaded_file in files:

                try:

                    if not valid_pdf(uploaded_file):
                        summary.append((
                            uploaded_file.name,
                            "Skipped: invalid PDF or file exceeds 20 MB."
                        ))
                        continue

                    uploaded_file.seek(0)

                    extracted_text = extract_pdf_text(uploaded_file)

                    uploaded_file.seek(0)

                    matches = find_student_match(
                        uploaded_file.name,
                        extracted_text,
                        enrollments
                    )

                    if len(matches) == 1:

                        enrollment = matches[0]

                        report = AcademicReport.objects.create(
                            enrollment=enrollment,
                            pdf=uploaded_file,
                            original_filename=uploaded_file.name[:255],
                            extracted_name=enrollment.student.full_name,
                            status=AcademicReport.Status.REVIEW,
                            uploaded_by=request.user
                        )

                        summary.append((
                            uploaded_file.name,
                            f"Matched to {enrollment.student.full_name} — pending verification."
                        ))

                    elif len(matches) > 1:

                        summary.append((
                            uploaded_file.name,
                            "Ambiguous student name — match manually in reports."
                        ))

                    else:

                        summary.append((
                            uploaded_file.name,
                            "No confident match — check filename/PDF text and match manually."
                        ))

                except Exception as exc:

                    summary.append((
                        uploaded_file.name,
                        f"Processing failed: {str(exc)}"
                    ))

            create_audit(
                request,
                "REPORT_UPLOAD",
                f"{len(files)} files processed for {school_class} {year}"
            )

            messages.success(
                request,
                "PDF processing completed. Verify every match before sending."
            )

    return render(request, "core/upload.html", {
        "form": form,
        "summary": summary
    })


# =========================================================
# REPORT LIST
# =========================================================

@login_required
def reports_list(request):

    reports = get_accessible_reports(request.user)

    status = request.GET.get("status", "").strip()
    query = request.GET.get("q", "").strip()

    if status:
        valid_statuses = [
            choice[0] for choice in AcademicReport.Status.choices
        ]

        if status in valid_statuses:
            reports = reports.filter(status=status)

    if query:
        reports = reports.filter(
            enrollment__student__full_name__icontains=query
        )

    return render(request, "core/reports.html", {
        "reports": reports,
        "statuses": AcademicReport.Status.choices,
        "q": query,
        "selected_status": status
    })


# =========================================================
# REPORT REVIEW
# =========================================================

@login_required
def report_review(request, pk):

    report = get_object_or_404(
        get_accessible_reports(request.user),
        pk=pk
    )

    form = ReportReviewForm(
        request.POST or None,
        instance=report
    )

    if request.method == "POST" and form.is_valid():

        reviewed_report = form.save()

        create_audit(
            request,
            "REPORT_REVIEWED",
            f"{reviewed_report.enrollment.student}: {reviewed_report.status}"
        )

        messages.success(
            request,
            "Report review saved successfully."
        )

        return redirect("reports")

    return render(request, "core/form.html", {
        "form": form,
        "title": "Review report",
        "subtitle": (
            f"{report.enrollment.student} · "
            f"{report.enrollment.academic_year}"
        ),
        "report": report
    })


# =========================================================
# SEND CLASS REPORTS
# =========================================================

@login_required
def send_class_reports(request, pk):

    school_class = get_object_or_404(
        SchoolClass,
        pk=pk
    )

    year = get_selected_year(request)

    if not year:
        messages.error(request, "Select an academic year first.")
        return redirect("dashboard")

    if not teacher_has_access(request.user, school_class, year):

        messages.error(
            request,
            "You are not assigned to this class."
        )

        return redirect("dashboard")

    enrollments = Enrollment.objects.filter(
        school_class=school_class,
        academic_year=year,
        active=True
    ).select_related("student").prefetch_related("reports")

    ready = []

    for enrollment in enrollments:

        report = enrollment.reports.filter(
            status=AcademicReport.Status.VERIFIED
        ).first()

        if report and (
            enrollment.parent_email or enrollment.second_parent_email
        ):
            ready.append((enrollment, report))

    if request.method == "POST":

        subject = request.POST.get(
            "subject",
            "Academic Assessment Report"
        ).strip()

        email_message = request.POST.get(
            "message",
            "Please find attached your child's academic assessment report."
        ).strip()

        if not request.POST.get("confirm_send"):

            messages.error(
                request,
                "Tick the confirmation box before sending."
            )

            return redirect(f"{request.path}?year={year.pk}")

        if not subject or len(subject) > 200 or not email_message:

            messages.error(
                request,
                "Enter a valid subject and email message."
            )

            return redirect(f"{request.path}?year={year.pk}")

        if not ready:

            messages.error(
                request,
                "There are no verified reports with parent email addresses ready to send."
            )

            return redirect(
                f"{request.path}?year={year.pk}"
            )

        batch = EmailBatch.objects.create(
            academic_year=year,
            school_class=school_class,
            initiated_by=request.user,
            subject=subject,
            message=email_message,
            status=EmailBatch.Status.SENDING
        )

        success = 0
        failed = 0

        for enrollment, report in ready:

            try:

                recipients = clean_email_addresses(
                    enrollment.parent_email,
                    enrollment.second_parent_email
                )

            except ValidationError:

                recipients = []

                EmailLog.objects.create(
                    batch=batch,
                    report=report,
                    student_name=enrollment.student.full_name,
                    recipient=(
                        enrollment.parent_email
                        or enrollment.second_parent_email
                    ),
                    status=EmailLog.Status.FAILED,
                    error="Invalid parent email address."
                )

                failed += 1
                continue

            for recipient in recipients:

                log = EmailLog.objects.create(
                    batch=batch,
                    report=report,
                    student_name=enrollment.student.full_name,
                    recipient=recipient,
                    status=EmailLog.Status.PENDING
                )

                try:

                    with report.pdf.open("rb") as pdf_file:
                        pdf_content = pdf_file.read()

                    email = EmailMessage(
                        subject=subject,
                        body=email_message,
                        from_email=getattr(
                            settings,
                            "DEFAULT_FROM_EMAIL",
                            None
                        ),
                        to=[recipient]
                    )

                    email.attach(
                        report.original_filename or "assessment_report.pdf",
                        pdf_content,
                        "application/pdf"
                    )

                    email.send(fail_silently=False)

                    log.status = EmailLog.Status.SENT
                    log.sent_at = timezone.now()
                    log.save(update_fields=["status", "sent_at"])

                    success += 1

                except Exception as exc:

                    log.status = EmailLog.Status.FAILED
                    log.error = str(exc)
                    log.save(update_fields=["status", "error"])

                    failed += 1

        if failed == 0:
            batch.status = EmailBatch.Status.COMPLETE

        elif success > 0:
            batch.status = EmailBatch.Status.PARTIAL

        else:
            batch.status = EmailBatch.Status.FAILED

        batch.completed_at = timezone.now()

        batch.save(update_fields=[
            "status",
            "completed_at"
        ])

        create_audit(
            request,
            "EMAIL_BATCH_SENT",
            f"{school_class} {year}: {success} sent, {failed} failed"
        )

        messages.success(
            request,
            f"Email run finished: {success} sent, {failed} failed. Check email history for details."
        )

        return redirect("email_history")

    return render(request, "core/send.html", {
        "school_class": school_class,
        "year": year,
        "ready": ready,
        "subject": "Academic Assessment Report",
        "message": "Please find attached your child's academic assessment report."
    })


# =========================================================
# EMAIL HISTORY
# =========================================================

@login_required
def email_history(request):

    batches = EmailBatch.objects.select_related(
        "school_class",
        "academic_year",
        "initiated_by"
    ).annotate(
        total=Count("logs"),
        sent=Count(
            "logs",
            filter=Q(logs__status=EmailLog.Status.SENT)
        ),
        failed=Count(
            "logs",
            filter=Q(logs__status=EmailLog.Status.FAILED)
        )
    )

    if not is_admin(request.user):

        assignments = TeacherAssignment.objects.filter(
            teacher=request.user
        ).values_list(
            "school_class_id",
            "academic_year_id"
        )

        permission_filter = Q(pk__in=[])

        for class_id, year_id in assignments:
            permission_filter |= Q(
                school_class_id=class_id,
                academic_year_id=year_id
            )

        batches = batches.filter(permission_filter)

    return render(request, "core/history.html", {
        "batches": batches
    })


# =========================================================
# EXCEL TEMPLATE DOWNLOAD
# =========================================================

@login_required
@admin_required
def download_template(request):

    workbook = Workbook()
    worksheet = workbook.active

    worksheet.title = "Students"

    worksheet.append([
        "Full Name",
        "Class",
        "Parent/ Guardian Email",
        "Second Parent/Guardian Email",
        "Academic Year"
    ])

    worksheet.append([
        "Example Student",
        "Y1",
        "parent@example.com",
        "second@example.com",
        "2026/2027"
    ])

    response = HttpResponse(
        content_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )

    response["Content-Disposition"] = (
        'attachment; filename="Datus_Student_Import_Template.xlsx"'
    )

    workbook.save(response)

    return response


# =========================================================
# CLASS MANAGEMENT
# =========================================================

@login_required
@admin_required
def class_create(request):

    class ClassForm(forms.ModelForm):

        class Meta:
            model = SchoolClass
            fields = (
                "name",
                "sort_order",
                "active"
            )

    form = ClassForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        school_class = form.save()

        create_audit(
            request,
            "CLASS_CREATED",
            school_class.name
        )

        messages.success(
            request,
            "Class saved successfully."
        )

        return redirect("dashboard")

    return render(request, "core/form.html", {
        "form": form,
        "title": "Add class",
        "subtitle": "Add a school class to the class list."
    })
