from datetime import datetime
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import load_workbook, Workbook
from .models import *
from .forms import *
from .decorators import admin_required
from .utils import extract_pdf_text, find_student_match
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

@login_required
def profile(request):
    return render(request, 'core/profile.html')

def is_admin(user):
    return user.is_superuser or user.role=="ADMIN"

def teacher_class_ids(user, year):
    return TeacherAssignment.objects.filter(teacher=user,academic_year=year).values_list("school_class_id",flat=True)

@login_required
def dashboard(request):
    years=AcademicYear.objects.all()
    year=get_object_or_404(AcademicYear,pk=request.GET.get("year")) if request.GET.get("year") else AcademicYear.objects.filter(current=True).first()
    classes=SchoolClass.objects.filter(active=True)
    if year and not is_admin(request.user):
        classes=classes.filter(id__in=teacher_class_ids(request.user,year))
    rows=[]
    for c in classes:
        enrollments=Enrollment.objects.filter(academic_year=year,school_class=c) if year else Enrollment.objects.none()
        rows.append({"class":c,"students":enrollments.count(),"reports":AcademicReport.objects.filter(enrollment__in=enrollments).count(),"sent":EmailLog.objects.filter(batch__school_class=c,batch__academic_year=year,status="SENT").count()})
    context={"years":years,"year":year,"rows":rows,
      "students":Enrollment.objects.filter(academic_year=year,school_class__in=classes).count() if year else 0,
      "reports":AcademicReport.objects.filter(enrollment__academic_year=year,enrollment__school_class__in=classes).count() if year else 0,
      "sent":EmailLog.objects.filter(batch__academic_year=year,batch__school_class__in=classes,status="SENT").count() if year else 0,
      "is_admin":is_admin(request.user)}
    return render(request,"core/dashboard.html",context)

@login_required
def class_detail(request,pk):
    school_class=get_object_or_404(SchoolClass,pk=pk)
    year=get_object_or_404(AcademicYear,pk=request.GET.get("year")) if request.GET.get("year") else AcademicYear.objects.filter(current=True).first()
    if not year: messages.warning(request,"Create an academic year first."); return redirect("dashboard")
    if not is_admin(request.user) and not TeacherAssignment.objects.filter(teacher=request.user,school_class=school_class,academic_year=year).exists():
        messages.error(request,"You are not assigned to this class for the selected academic year."); return redirect("dashboard")
    enrollments=Enrollment.objects.filter(school_class=school_class,academic_year=year).select_related("student")
    q=request.GET.get("q","").strip()
    if q: enrollments=enrollments.filter(student__full_name__icontains=q)
    return render(request,"core/class_detail.html",{"school_class":school_class,"year":year,"enrollments":enrollments,"q":q,"is_admin":is_admin(request.user)})

@login_required
@admin_required
def student_create(request):
    if request.method=="POST":
        form=StudentForm(request.POST)
        if form.is_valid():
            student=form.save()
            AuditEvent.objects.create(actor=request.user,action="STUDENT_CREATED",details=student.full_name)
            messages.success(request,"Student record created.")
            return redirect("student_enrol")
    else: form=StudentForm()
    return render(request,"core/form.html",{"form":form,"title":"Add student","subtitle":"Create a student identity record."})

@login_required
@admin_required
def student_enrol(request):
    if request.method=="POST":
        form=EnrollmentForm(request.POST)
        if form.is_valid():
            enrollment=form.save()
            AuditEvent.objects.create(actor=request.user,action="ENROLLMENT_CREATED",details=str(enrollment))
            messages.success(request,"Student enrolled for the selected academic year.")
            return redirect("class_detail",pk=enrollment.school_class_id)
    else: form=EnrollmentForm()
    return render(request,"core/form.html",{"form":form,"title":"Enrol student","subtitle":"Add class and parent contact details for an academic year."})

@login_required
@admin_required
def academic_years(request):
    years=AcademicYear.objects.all()
    return render(request,"core/years.html",{"years":years})

@login_required
@admin_required
def year_create(request):
    form=AcademicYearForm(request.POST or None)
    if request.method=="POST" and form.is_valid():
        form.save(); messages.success(request,"Academic year saved."); return redirect("years")
    return render(request,"core/form.html",{"form":form,"title":"Add academic year","subtitle":"Historical records remain attached to their original year."})

@login_required
@admin_required
def users(request):
    if request.method=="POST":
        form=UserCreateForm(request.POST)
        if form.is_valid():
            user=form.save()
            AuditEvent.objects.create(actor=request.user,action="USER_CREATED",details=f"{user.username} ({user.role})")
            messages.success(request,"Account created. Share credentials securely and require a password change.")
            return redirect("users")
    else: form=UserCreateForm()
    return render(request,"core/users.html",{"users":User.objects.all().order_by("username"),"form":form})

@login_required
@admin_required
def assign_teacher(request):
    form=TeacherAssignmentForm(request.POST or None)
    if request.method=="POST" and form.is_valid():
        form.save(); messages.success(request,"Teacher assignment saved."); return redirect("users")
    return render(request,"core/form.html",{"form":form,"title":"Assign class teacher","subtitle":"Teacher access is limited to assigned class and academic year."})

@login_required
@admin_required
def import_students(request):
    result=None
    if request.method=="POST" and request.FILES.get("workbook"):
        try:
            wb=load_workbook(request.FILES["workbook"],data_only=True)
            ws=wb.active
            headers={str(c.value).strip().lower():i for i,c in enumerate(ws[1]) if c.value}
            required=["full name","class","parent/ guardian email","academic year"]
            missing=[h for h in required if h not in headers]
            if missing: raise ValueError("Missing columns: "+", ".join(missing))
            created=updated=skipped=0
            for row in ws.iter_rows(min_row=2,values_only=True):
                name=row[headers["full name"]]
                class_name=row[headers["class"]]
                parent=row[headers["parent/ guardian email"]]
                year_name=row[headers["academic year"]]
                if not name or not class_name or not parent or not year_name: skipped+=1; continue
                try:
                    school_class=SchoolClass.objects.get(name__iexact=str(class_name).strip())
                    year=AcademicYear.objects.get(name=str(year_name).strip())
                except (SchoolClass.DoesNotExist,AcademicYear.DoesNotExist):
                    skipped+=1; continue
                second=row[headers["second parent/guardian email"]] if "second parent/guardian email" in headers else ""
                student,was_created=Student.objects.get_or_create(full_name=str(name).strip())
                if was_created: created+=1
                enrollment,was_updated=Enrollment.objects.update_or_create(student=student,academic_year=year,defaults={"school_class":school_class,"parent_email":str(parent).strip(),"second_parent_email":str(second or "").strip()})
                if was_updated: updated+=1
            AuditEvent.objects.create(actor=request.user,action="EXCEL_IMPORT",details=f"Created {created}; updated {updated}; skipped {skipped}")
            result={"created":created,"updated":updated,"skipped":skipped}
        except Exception as exc: messages.error(request,f"Import failed: {exc}")
    return render(request,"core/import.html",{"result":result})

@login_required
def upload_reports(request):
    form=ReportUploadForm(request.POST or None,request.FILES or None)
    summary=[]
    if request.method=="POST" and form.is_valid():
        year=form.cleaned_data["academic_year"]; school_class=form.cleaned_data["school_class"]
        if not is_admin(request.user) and not TeacherAssignment.objects.filter(teacher=request.user,school_class=school_class,academic_year=year).exists():
            messages.error(request,"You are not assigned to this class and academic year."); return redirect("dashboard")
        enrollments=list(Enrollment.objects.filter(academic_year=year,school_class=school_class).select_related("student"))
        files=request.FILES.getlist("pdfs")
        for f in files:
            if not f.name.lower().endswith(".pdf"):
                summary.append((f.name,"Skipped: not a PDF")); continue
            text=extract_pdf_text(f)
            matches=find_student_match(f.name,text,enrollments)
            if len(matches)==1:
                report=AcademicReport.objects.create(enrollment=matches[0],pdf=f,original_filename=f.name,extracted_name=matches[0].student.full_name,status="REVIEW",uploaded_by=request.user)
                summary.append((f.name,f"Matched to {matches[0].student.full_name} — pending verification"))
            elif len(matches)>1:
                summary.append((f.name,"Ambiguous student name — match manually in reports"))
            else:
                summary.append((f.name,"No confident match — check filename/PDF text and match manually"))
        AuditEvent.objects.create(actor=request.user,action="REPORT_UPLOAD",details=f"{len(files)} files processed for {school_class} {year}")
        messages.success(request,"PDF processing completed. Verify every match before sending.")
    return render(request,"core/upload.html",{"form":form,"summary":summary})

@login_required
def reports_list(request):
    reports=AcademicReport.objects.select_related("enrollment__student","enrollment__school_class","enrollment__academic_year")
    if not is_admin(request.user):
        assigned=TeacherAssignment.objects.filter(teacher=request.user).values_list("school_class_id","academic_year_id")
        allowed=Q()
        for class_id,year_id in assigned: allowed |= Q(enrollment__school_class_id=class_id,enrollment__academic_year_id=year_id)
        reports=reports.filter(allowed)
    if request.GET.get("status"): reports=reports.filter(status=request.GET["status"])
    if request.GET.get("q"): reports=reports.filter(enrollment__student__full_name__icontains=request.GET["q"])
    return render(request,"core/reports.html",{"reports":reports,"statuses":AcademicReport.Status.choices})

@login_required
def report_review(request,pk):
    report=get_object_or_404(AcademicReport.objects.select_related("enrollment__school_class","enrollment__academic_year"),pk=pk)
    if not is_admin(request.user) and not TeacherAssignment.objects.filter(teacher=request.user,school_class=report.enrollment.school_class,academic_year=report.enrollment.academic_year).exists():
        messages.error(request,"You do not have access to this report."); return redirect("reports")
    form=ReportReviewForm(request.POST or None,instance=report)
    if request.method=="POST" and form.is_valid():
        form.save()
        AuditEvent.objects.create(actor=request.user,action="REPORT_REVIEWED",details=f"{report.enrollment.student}: {report.status}")
        messages.success(request,"Report review saved.")
        return redirect("reports")
    return render(request,"core/form.html",{"form":form,"title":"Review report","subtitle":f"{report.enrollment.student} · {report.enrollment.academic_year}","report":report})

@login_required
def send_class_reports(request,pk):
    school_class=get_object_or_404(SchoolClass,pk=pk)
    year=get_object_or_404(AcademicYear,pk=request.GET.get("year") or request.POST.get("year"))
    if not is_admin(request.user) and not TeacherAssignment.objects.filter(teacher=request.user,school_class=school_class,academic_year=year).exists():
        messages.error(request,"You are not assigned to this class."); return redirect("dashboard")
    enrollments=Enrollment.objects.filter(school_class=school_class,academic_year=year).select_related("student")
    ready=[]
    for enrollment in enrollments:
        report=enrollment.reports.filter(status="VERIFIED").first()
        if report and (enrollment.parent_email or enrollment.second_parent_email):
            ready.append((enrollment,report))
    if request.method=="POST":
        subject=request.POST.get("subject","Academic Assessment Report").strip()
        message=request.POST.get("message","Please find attached your child's academic assessment report.").strip()
        if not request.POST.get("confirm_send"):
            messages.error(request,"Tick the confirmation box before sending."); return redirect(f"{request.path}?year={year.pk}")
        if not ready:
            messages.error(request,"There are no verified reports with parent email addresses ready to send."); return redirect("class_detail",pk=school_class.pk)
        batch=EmailBatch.objects.create(academic_year=year,school_class=school_class,initiated_by=request.user,subject=subject,message=message,status="SENDING")
        success=fail=0
        for enrollment,report in ready:
            recipients=list(dict.fromkeys([x for x in [enrollment.parent_email,enrollment.second_parent_email] if x]))
            for recipient in recipients:
                log=EmailLog.objects.create(batch=batch,report=report,student_name=enrollment.student.full_name,recipient=recipient)
                try:
                    email=EmailMessage(subject,message, None,[recipient])
                    email.attach_file(report.pdf.path, mimetype="application/pdf")
                    email.send(fail_silently=False)
                    log.status="SENT"; log.sent_at=timezone.now(); log.save(update_fields=["status","sent_at"])
                    success+=1
                except Exception as exc:
                    log.status="FAILED"; log.error=str(exc); log.save(update_fields=["status","error"])
                    fail+=1
        batch.status="COMPLETE" if fail==0 else ("PARTIAL" if success else "FAILED")
        batch.completed_at=timezone.now(); batch.save(update_fields=["status","completed_at"])
        AuditEvent.objects.create(actor=request.user,action="EMAIL_BATCH_SENT",details=f"{school_class} {year}: {success} sent, {fail} failed")
        messages.success(request,f"Email run finished: {success} sent, {fail} failed. Check email history for details.")
        return redirect("email_history")
    return render(request,"core/send.html",{"school_class":school_class,"year":year,"ready":ready,"subject":"Academic Assessment Report","message":"Please find attached your child's academic assessment report."})

@login_required
def email_history(request):
    batches=EmailBatch.objects.select_related("school_class","academic_year","initiated_by").annotate(total=Count("logs"),sent=Count("logs",filter=Q(logs__status="SENT")),failed=Count("logs",filter=Q(logs__status="FAILED")))
    if not is_admin(request.user):
        allowed=Q()
        for a in TeacherAssignment.objects.filter(teacher=request.user):
            allowed |= Q(school_class=a.school_class,academic_year=a.academic_year)
        batches=batches.filter(allowed)
    return render(request,"core/history.html",{"batches":batches})

@login_required
@admin_required
def download_template(request):
    wb=Workbook(); ws=wb.active; ws.title="Students"
    ws.append(["Full Name","Class","Parent/ Guardian Email","Second Parent/Guardian Email","Academic Year"])
    ws.append(["Example Student","Y1","parent@example.com","second@example.com","2026/2027"])
    response=HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"]='attachment; filename="Datus_Student_Import_Template.xlsx"'
    wb.save(response); return response

@login_required
@admin_required
def class_create(request):
    from django import forms
    class ClassForm(forms.ModelForm):
        class Meta: model=SchoolClass; fields=("name","sort_order","active")
    form=ClassForm(request.POST or None)
    if request.method=="POST" and form.is_valid():
        form.save(); messages.success(request,"Class saved."); return redirect("dashboard")
    return render(request,"core/form.html",{"form":form,"title":"Add class","subtitle":"Add a school class to the class list."})
